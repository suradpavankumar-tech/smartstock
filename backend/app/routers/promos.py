from datetime import timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import TenantContext, get_tenant_context, record_audit_log, require_roles
from app.models.business import RoleEnum
from app.models.invoice import Invoice, PromoCode
from app.schemas.promo import (
    PromoCodeCreate,
    PromoCodeOut,
    PromoCodeUpdate,
    PromoValidateRequest,
    PromoValidateResponse,
)
from app.services.promo_service import validate_and_compute_promo_discount
from app.utils.money import ZERO_MONEY, as_float, money

router = APIRouter(prefix="/promos", tags=["Promotions & Loyalty"])


def _naive_utc_or_none(dt):
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


@router.get("/", response_model=List[PromoCodeOut])
def list_promos(
    active_only: Optional[bool] = None,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    query = db.query(PromoCode).filter(PromoCode.business_id == ctx.business.id)
    if active_only is True:
        query = query.filter(PromoCode.is_active == True)
    elif active_only is False:
        query = query.filter(PromoCode.is_active == False)
    return query.order_by(desc(PromoCode.created_at), desc(PromoCode.id)).all()


@router.post("/", response_model=PromoCodeOut, status_code=status.HTTP_201_CREATED)
def create_promo(
    data: PromoCodeCreate,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(PromoCode)
        .filter(PromoCode.business_id == ctx.business.id, PromoCode.code == data.code)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Promo code '{data.code}' already exists",
        )

    promo = PromoCode(
        business_id=ctx.business.id,
        code=data.code,
        description=data.description,
        discount_type=data.discount_type,
        discount_value=money(data.discount_value),
        min_order_amount=money(data.min_order_amount),
        max_discount=money(data.max_discount) if data.max_discount is not None else None,
        valid_from=_naive_utc_or_none(data.valid_from),
        valid_until=_naive_utc_or_none(data.valid_until),
        usage_limit=data.usage_limit,
        times_used=0,
        is_active=data.is_active,
    )
    db.add(promo)
    db.commit()
    db.refresh(promo)

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="CREATE_PROMO_CODE",
        entity_type="promo_code",
        entity_id=str(promo.id),
        details={
            "code": promo.code,
            "discount_type": promo.discount_type,
            "discount_value": as_float(promo.discount_value),
        },
    )
    return promo


@router.put("/{promo_id}", response_model=PromoCodeOut)
def update_promo(
    promo_id: int,
    data: PromoCodeUpdate,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db),
):
    promo = (
        db.query(PromoCode)
        .filter(PromoCode.id == promo_id, PromoCode.business_id == ctx.business.id)
        .first()
    )
    if not promo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Promo code not found")

    updates = data.model_dump(exclude_unset=True)
    if "code" in updates and updates["code"] is not None:
        conflict = (
            db.query(PromoCode)
            .filter(
                PromoCode.business_id == ctx.business.id,
                PromoCode.code == updates["code"],
                PromoCode.id != promo_id,
            )
            .first()
        )
        if conflict:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Promo code '{updates['code']}' already exists",
            )

    new_type = updates.get("discount_type", promo.discount_type)
    new_val = updates.get("discount_value", as_float(promo.discount_value))
    if new_type == "PERCENT" and float(new_val) > 100.0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Percentage discount cannot exceed 100%",
        )

    new_from = _naive_utc_or_none(updates.get("valid_from", promo.valid_from))
    new_until = _naive_utc_or_none(updates.get("valid_until", promo.valid_until))
    if new_from and new_until and new_until < new_from:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="valid_until must be on or after valid_from",
        )

    for field, value in updates.items():
        if field in ("discount_value", "min_order_amount"):
            setattr(promo, field, money(value))
        elif field == "max_discount":
            setattr(promo, field, money(value) if value is not None else None)
        elif field in ("valid_from", "valid_until"):
            setattr(promo, field, _naive_utc_or_none(value))
        else:
            setattr(promo, field, value)

    db.commit()
    db.refresh(promo)

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action="UPDATE_PROMO_CODE",
        entity_type="promo_code",
        entity_id=str(promo.id),
        details={"code": promo.code, "is_active": promo.is_active},
    )
    return promo


@router.delete("/{promo_id}")
def delete_promo(
    promo_id: int,
    ctx: TenantContext = Depends(require_roles([RoleEnum.OWNER, RoleEnum.MANAGER])),
    db: Session = Depends(get_db),
):
    promo = (
        db.query(PromoCode)
        .filter(PromoCode.id == promo_id, PromoCode.business_id == ctx.business.id)
        .first()
    )
    if not promo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Promo code not found")

    in_use = (
        int(promo.times_used or 0) > 0
        or db.query(Invoice.id).filter(Invoice.promo_code_id == promo.id).first() is not None
    )
    code_label = promo.code
    if in_use:
        promo.is_active = False
        db.commit()
        action = "DEACTIVATE_PROMO_CODE"
        message = f"Promo code '{code_label}' deactivated because historical invoices reference it."
        deleted = False
    else:
        db.delete(promo)
        db.commit()
        action = "DELETE_PROMO_CODE"
        message = f"Promo code '{code_label}' deleted."
        deleted = True

    record_audit_log(
        db=db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        action=action,
        entity_type="promo_code",
        entity_id=str(promo_id),
        details={"code": code_label, "deleted": deleted},
    )
    return {"message": message, "deleted": deleted, "promo_id": promo_id}


@router.post("/validate", response_model=PromoValidateResponse)
def validate_promo(
    data: PromoValidateRequest,
    ctx: TenantContext = Depends(get_tenant_context),
    db: Session = Depends(get_db),
):
    order_amt = money(data.order_amount)
    promo, discount = validate_and_compute_promo_discount(
        db=db,
        business_id=ctx.business.id,
        code=data.code,
        order_amount=order_amt,
        lock=False,
    )
    final_amt = money(max(ZERO_MONEY, order_amt - discount))
    return PromoValidateResponse(
        valid=True,
        code=promo.code,
        discount_type=promo.discount_type,
        discount_value=as_float(promo.discount_value),
        discount_amount=as_float(discount),
        final_amount=as_float(final_amt),
        message=f"Promo code '{promo.code}' applied (-₹{as_float(discount):.2f})",
    )
