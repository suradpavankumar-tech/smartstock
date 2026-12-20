from fastapi import APIRouter, Depends, HTTPException, status, Query
from sqlalchemy.orm import Session
from sqlalchemy import desc
from typing import List, Optional
from datetime import datetime, date, time, timezone

from app.database import get_db
from app.models.invoice import Invoice, InvoiceItem, SalesReturn, SalesReturnItem, InvoiceStatusEnum
from app.models.business import RoleEnum
from app.schemas.invoice import InvoiceCreate, InvoiceOut, InvoiceCancelRequest, SalesReturnCreate, SalesReturnOut
from app.dependencies import get_tenant_context, TenantContext, require_roles, record_audit_log
from app.services.billing_service import create_sale_invoice, cancel_sale_invoice, create_sales_return

router = APIRouter(prefix="/invoices", tags=["Point of Sale & Invoices"])

@router.post("/", response_model=InvoiceOut)
def create_invoice(
    data: InvoiceCreate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    invoice = create_sale_invoice(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        data=data,
        tax_mode=ctx.business.tax_mode,
    )

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="CREATE_INVOICE",
        entity_type="invoice",
        entity_id=str(invoice.id),
        details={"invoice_number": invoice.invoice_number, "total_amount": invoice.total_amount}
    )

    out = InvoiceOut.model_validate(invoice)
    out.created_by_name = ctx.user.full_name
    return out

@router.get("/", response_model=List[InvoiceOut])
def list_invoices(
    search: Optional[str] = None,
    status_filter: Optional[InvoiceStatusEnum] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    query = db.query(Invoice).filter(Invoice.business_id == ctx.business.id)

    if search:
        search_fmt = f"%{search.strip()}%"
        query = query.filter(
            (Invoice.invoice_number.ilike(search_fmt)) |
            (Invoice.customer_name.ilike(search_fmt)) |
            (Invoice.customer_phone.ilike(search_fmt))
        )
    if status_filter:
        query = query.filter(Invoice.status == status_filter)
    if date_from:
        try:
            raw_from = date_from.strip()
            if len(raw_from) <= 10:
                dt_from = datetime.combine(date.fromisoformat(raw_from), time.min)
            else:
                parsed_from = datetime.fromisoformat(raw_from.replace("Z", "+00:00"))
                dt_from = (
                    parsed_from.astimezone(timezone.utc).replace(tzinfo=None)
                    if parsed_from.tzinfo
                    else parsed_from
                )
            query = query.filter(Invoice.created_at >= dt_from)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date_from format; expected YYYY-MM-DD or ISO-8601 datetime",
            )
    if date_to:
        try:
            raw_to = date_to.strip()
            if len(raw_to) <= 10:
                dt_to = datetime.combine(date.fromisoformat(raw_to), time.max)
            else:
                parsed_to = datetime.fromisoformat(raw_to.replace("Z", "+00:00"))
                dt_to = (
                    parsed_to.astimezone(timezone.utc).replace(tzinfo=None)
                    if parsed_to.tzinfo
                    else parsed_to
                )
            query = query.filter(Invoice.created_at <= dt_to)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid date_to format; expected YYYY-MM-DD or ISO-8601 datetime",
            )

    invoices = query.order_by(desc(Invoice.created_at)).offset(skip).limit(limit).all()

    results = []
    for inv in invoices:
        out = InvoiceOut.model_validate(inv)
        out.created_by_name = inv.created_by.full_name if inv.created_by else None
        results.append(out)
    return results

@router.get("/{invoice_id}", response_model=InvoiceOut)
def get_invoice_details(
    invoice_id: int,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.business_id == ctx.business.id
    ).first()

    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

    out = InvoiceOut.model_validate(invoice)
    out.created_by_name = invoice.created_by.full_name if invoice.created_by else None
    return out

@router.post("/{invoice_id}/cancel", response_model=InvoiceOut)
def cancel_invoice(
    invoice_id: int,
    req: InvoiceCancelRequest,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db)
):
    cancelled = cancel_sale_invoice(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        invoice_id=invoice_id,
        reason=req.reason
    )

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="CANCEL_INVOICE",
        entity_type="invoice",
        entity_id=str(cancelled.id),
        details={"invoice_number": cancelled.invoice_number, "reason": req.reason}
    )

    out = InvoiceOut.model_validate(cancelled)
    out.created_by_name = cancelled.created_by.full_name if cancelled.created_by else None
    return out


@router.post("/returns", response_model=SalesReturnOut)
def create_invoice_return(
    req: SalesReturnCreate,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db),
):
    sales_return = create_sales_return(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        data=req,
    )
    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="CREATE_SALES_RETURN",
        entity_type="sales_return",
        entity_id=str(sales_return.id),
        details={
            "return_number": sales_return.return_number,
            "invoice_id": sales_return.invoice_id,
            "refund_amount": sales_return.refund_amount,
            "reason": req.reason,
        },
    )
    return sales_return


@router.get("/{invoice_id}/returns", response_model=List[SalesReturnOut])
def list_invoice_returns(
    invoice_id: int,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    invoice = db.query(Invoice).filter(
        Invoice.id == invoice_id,
        Invoice.business_id == ctx.business.id,
    ).first()
    if not invoice:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
    return (
        db.query(SalesReturn)
        .filter(SalesReturn.invoice_id == invoice_id, SalesReturn.business_id == ctx.business.id)
        .order_by(desc(SalesReturn.created_at))
        .all()
    )
