from datetime import datetime, timezone
from app.utils_time import utc_now
from decimal import Decimal
from typing import Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.models.invoice import PromoCode
from app.utils.money import HUNDRED, ZERO_MONEY, money


def normalize_promo_code(code: str) -> str:
    """Normalize a promo code string by stripping whitespace and uppercasing."""
    return (code or "").strip().upper()


def _to_naive_utc(dt: datetime) -> datetime:
    if dt.tzinfo is not None:
        return dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt


def compute_promo_discount_amount(promo: PromoCode, order_amount: Decimal) -> Decimal:
    """Compute quantized Decimal promo discount for a given order amount."""
    order_amt = money(max(ZERO_MONEY, order_amount))
    if order_amt <= ZERO_MONEY:
        return ZERO_MONEY

    if (promo.discount_type or "").upper() == "PERCENT":
        raw_discount = money(order_amt * money(promo.discount_value) / HUNDRED)
        if promo.max_discount is not None:
            raw_discount = min(raw_discount, money(promo.max_discount))
    else:
        raw_discount = money(promo.discount_value)

    return money(min(order_amt, max(ZERO_MONEY, raw_discount)))


def validate_and_compute_promo_discount(
    db: Session,
    business_id: int,
    code: str,
    order_amount: Decimal,
    lock: bool = False,
    now: Optional[datetime] = None,
) -> Tuple[PromoCode, Decimal]:
    """
    Validate tenant-scoped promo code eligibility and return (PromoCode, discount_amount).
    Raises HTTP 404/400 on invalid, expired, inactive, exhausted, or under-minimum orders.
    """
    clean_code = normalize_promo_code(code)
    if not clean_code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Promo code is required")

    query = db.query(PromoCode).filter(
        PromoCode.business_id == business_id,
        PromoCode.code == clean_code,
    )
    if lock:
        query = query.with_for_update()

    promo = query.first()
    if not promo:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Promo code '{clean_code}' not found",
        )

    if not promo.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Promo code '{clean_code}' is inactive",
        )

    check_now = _to_naive_utc(now or utc_now())
    if promo.valid_from is not None and check_now < _to_naive_utc(promo.valid_from):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Promo code '{clean_code}' is not valid yet",
        )
    if promo.valid_until is not None and check_now > _to_naive_utc(promo.valid_until):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Promo code '{clean_code}' has expired",
        )

    if promo.usage_limit is not None and int(promo.times_used or 0) >= int(promo.usage_limit):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Promo code '{clean_code}' has reached its usage limit",
        )

    order_amt = money(max(ZERO_MONEY, order_amount))
    min_order = money(promo.min_order_amount or ZERO_MONEY)
    if order_amt < min_order:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Promo code '{clean_code}' requires a minimum order of ₹{min_order:.2f}",
        )

    discount = compute_promo_discount_amount(promo, order_amt)
    return promo, discount
