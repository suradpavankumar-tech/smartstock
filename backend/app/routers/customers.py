from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.models.business import RoleEnum
from app.models.customer import Customer
from app.models.invoice import Invoice
from app.schemas.customer import (
    CustomerCreate,
    CustomerOut,
    CustomerPaymentOut,
    CustomerUpdate,
    KhataPayment,
    KhataPaymentReverseRequest,
)
from app.schemas.invoice import InvoiceOut
from app.dependencies import get_tenant_context, TenantContext, require_roles
from app.services.khata_service import (
    list_customer_payments,
    record_customer_payment as record_khata_payment_tx,
    reverse_customer_payment as reverse_khata_payment_tx,
    serialize_customer_payment,
)

router = APIRouter(prefix="/customers", tags=["Customers"])

@router.get("/", response_model=List[CustomerOut])
def list_customers(
    search: Optional[str] = None,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    query = db.query(Customer).filter(Customer.business_id == ctx.business.id)
    if search:
        s = f"%{search.strip()}%"
        query = query.filter((Customer.name.ilike(s)) | (Customer.phone.ilike(s)))
    return query.order_by(Customer.name).all()

@router.post("/", response_model=CustomerOut)
def create_customer(
    data: CustomerCreate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    cust = Customer(
        business_id=ctx.business.id,
        name=data.name.strip(),
        phone=data.phone.strip() if data.phone else None,
        email=data.email,
        address=data.address,
        gstin=data.gstin
    )
    db.add(cust)
    db.commit()
    db.refresh(cust)
    return cust

@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int,
    data: CustomerUpdate,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    cust = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.business_id == ctx.business.id
    ).first()
    if not cust:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    for k, v in data.dict(exclude_unset=True).items():
        setattr(cust, k, v)
    db.commit()
    db.refresh(cust)
    return cust

@router.post("/{customer_id}/payment", response_model=CustomerOut)
def record_customer_payment(
    customer_id: int,
    data: KhataPayment,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    record_khata_payment_tx(
        db=db,
        business_id=ctx.business.id,
        customer_id=customer_id,
        user_id=ctx.user.id,
        data=data,
        commit=True,
    )
    cust = (
        db.query(Customer)
        .filter(Customer.id == customer_id, Customer.business_id == ctx.business.id)
        .first()
    )
    db.refresh(cust)
    return cust

@router.get("/{customer_id}/payments", response_model=List[CustomerPaymentOut])
def get_customer_payment_history(
    customer_id: int,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    payments = list_customer_payments(
        db=db,
        business_id=ctx.business.id,
        customer_id=customer_id,
    )
    return [serialize_customer_payment(p) for p in payments]

@router.post("/{customer_id}/payments/{payment_id}/reverse", response_model=CustomerPaymentOut)
def reverse_customer_payment_endpoint(
    customer_id: int,
    payment_id: int,
    req: KhataPaymentReverseRequest = KhataPaymentReverseRequest(),
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db)
):
    reversed_payment = reverse_khata_payment_tx(
        db=db,
        business_id=ctx.business.id,
        customer_id=customer_id,
        payment_id=payment_id,
        user_id=ctx.user.id,
        reason=req.reason,
        commit=True,
    )
    return serialize_customer_payment(reversed_payment)

@router.get("/{customer_id}/invoices", response_model=List[InvoiceOut])
def get_customer_invoices(
    customer_id: int,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db)
):
    cust = db.query(Customer).filter(
        Customer.id == customer_id,
        Customer.business_id == ctx.business.id
    ).first()
    if not cust:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    invoices = db.query(Invoice).filter(
        Invoice.customer_id == customer_id,
        Invoice.business_id == ctx.business.id
    ).order_by(Invoice.created_at.desc()).all()
    return invoices
