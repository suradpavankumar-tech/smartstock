from datetime import datetime, timezone
from decimal import Decimal
import math
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.dependencies import record_audit_log
from app.models.customer import Customer, CustomerPayment, CustomerPaymentAllocation
from app.models.invoice import Invoice, InvoiceStatusEnum, PaymentMethodEnum
from app.schemas.customer import CustomerPaymentAllocationOut, CustomerPaymentOut, KhataPayment
from app.services.inventory_service import sqlite_write_guard
from app.utils.money import ZERO_MONEY, as_float, money, to_decimal

_ROUND_EPS = Decimal("0.001")
_ALLOWED_KHATA_METHODS = {
    "CASH",
    "UPI",
    "CARD",
    "BANK_TRANSFER",
    "NEFT",
    "IMPS",
    "CHEQUE",
    "OTHER",
}


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _paise(value: Any) -> Decimal:
    return money(value)


def _validate_positive_finite(value: Any, field_name: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid positive number",
        )
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be a valid positive number",
        )
    if not math.isfinite(parsed) or _paise(parsed) <= ZERO_MONEY:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field_name} must be greater than zero",
        )
    return _paise(parsed)


def _normalize_payment_method(raw_method: Optional[str]) -> str:
    method = (raw_method or "CASH").strip().upper()
    if method == "CREDIT":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Khata settlement cannot use payment_method CREDIT",
        )
    if not method or method not in _ALLOWED_KHATA_METHODS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported Khata payment_method '{raw_method}'",
        )
    return method


def _invoice_open_due(inv: Invoice) -> Decimal:
    """Compute canonical remaining Khata balance due on a completed invoice."""
    if inv.status != InvoiceStatusEnum.COMPLETED:
        return ZERO_MONEY
    if inv.credit_amount is not None:
        amt = _paise(inv.credit_amount)
        if amt > _ROUND_EPS:
            return amt
        # Handle un-migrated historical CREDIT invoices marked DUE/PARTIAL with 0 credit_amount & 0 paid_amount
        if (
            inv.payment_method == PaymentMethodEnum.CREDIT
            and inv.payment_status in ("DUE", "PARTIAL")
            and _paise(inv.paid_amount) <= _ROUND_EPS
        ):
            return max(ZERO_MONEY, _paise(inv.total_amount))
        return ZERO_MONEY
    if inv.payment_method == PaymentMethodEnum.CREDIT and inv.payment_status in ("DUE", "PARTIAL"):
        return max(ZERO_MONEY, _paise(to_decimal(inv.total_amount) - to_decimal(inv.paid_amount)))
    return ZERO_MONEY


def _refresh_invoice_payment_status(inv: Invoice) -> None:
    credit_dec = max(ZERO_MONEY, _paise(inv.credit_amount))
    paid_dec = max(ZERO_MONEY, _paise(inv.paid_amount))
    if credit_dec <= _ROUND_EPS:
        inv.credit_amount = ZERO_MONEY
        inv.paid_amount = paid_dec
        inv.payment_status = "PAID"
    elif paid_dec > _ROUND_EPS:
        inv.credit_amount = credit_dec
        inv.paid_amount = paid_dec
        inv.payment_status = "PARTIAL"
    else:
        inv.credit_amount = credit_dec
        inv.paid_amount = paid_dec
        inv.payment_status = "DUE"


def _load_locked_customer_invoices(
    db: Session,
    business_id: int,
    customer_id: int,
    *,
    extra_invoice_ids: Optional[List[int]] = None,
) -> List[Invoice]:
    filters = [
        Invoice.business_id == business_id,
        Invoice.customer_id == customer_id,
        Invoice.status == InvoiceStatusEnum.COMPLETED,
        or_(
            Invoice.credit_amount > _ROUND_EPS,
            Invoice.payment_status.in_(("DUE", "PARTIAL")),
        ),
    ]
    base_q = db.query(Invoice).filter(*filters)
    if extra_invoice_ids:
        base_q = db.query(Invoice).filter(
            Invoice.business_id == business_id,
            Invoice.customer_id == customer_id,
            or_(
                Invoice.id.in_(sorted(set(extra_invoice_ids))),
                Invoice.credit_amount > _ROUND_EPS,
                Invoice.payment_status.in_(("DUE", "PARTIAL")),
            ),
        )
    # Lock in canonical ID order to prevent cross-transaction lock inversion deadlocks
    locked = base_q.order_by(Invoice.id.asc()).with_for_update().all()
    # Return sorted FIFO oldest-due-first
    locked.sort(key=lambda inv: (inv.created_at or datetime.min, inv.id))
    return locked


def _compute_due_breakdown(customer: Customer, invoices: List[Invoice]) -> Tuple[Decimal, Decimal, Decimal, List[Invoice]]:
    open_invoices: List[Invoice] = []
    open_invoice_due = ZERO_MONEY
    for inv in invoices:
        due = _invoice_open_due(inv)
        if due > _ROUND_EPS:
            # Normalize legacy NULL or unpopulated credit_amount in-session
            if inv.credit_amount is None or abs(_paise(inv.credit_amount) - due) > _ROUND_EPS:
                inv.credit_amount = due
                if inv.paid_amount is None:
                    inv.paid_amount = ZERO_MONEY
            open_invoices.append(inv)
            open_invoice_due = _paise(open_invoice_due + due)

    recorded_balance = max(ZERO_MONEY, _paise(customer.outstanding_balance))
    legacy_unallocated_due = max(ZERO_MONEY, _paise(recorded_balance - open_invoice_due))
    total_effective_due = _paise(open_invoice_due + legacy_unallocated_due)
    return open_invoice_due, legacy_unallocated_due, total_effective_due, open_invoices


def _check_payment_idempotency(
    db: Session,
    business_id: int,
    customer_id: int,
    clean_key: Optional[str],
) -> Optional[CustomerPayment]:
    if not clean_key:
        return None
    existing = (
        db.query(CustomerPayment)
        .filter(
            CustomerPayment.business_id == business_id,
            CustomerPayment.idempotency_key == clean_key,
        )
        .first()
    )
    if existing:
        if existing.customer_id != customer_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key already used for a different customer payment",
            )
        return existing
    return None


def serialize_customer_payment(payment: CustomerPayment) -> CustomerPaymentOut:
    alloc_outs = [
        CustomerPaymentAllocationOut(
            id=alloc.id,
            payment_id=alloc.payment_id,
            invoice_id=alloc.invoice_id,
            invoice_number=alloc.invoice.invoice_number if alloc.invoice else None,
            allocated_amount=as_float(alloc.allocated_amount),
            created_at=alloc.created_at,
        )
        for alloc in sorted(payment.allocations, key=lambda a: a.id)
    ]
    return CustomerPaymentOut(
        id=payment.id,
        business_id=payment.business_id,
        customer_id=payment.customer_id,
        amount=as_float(payment.amount),
        payment_method=payment.payment_method,
        reference_note=payment.reference_note,
        idempotency_key=payment.idempotency_key,
        unallocated_legacy_applied=as_float(payment.unallocated_legacy_applied),
        is_reversed=bool(payment.is_reversed),
        reversed_at=payment.reversed_at,
        reversed_reason=payment.reversed_reason,
        created_by_user_id=payment.created_by_user_id,
        created_at=payment.created_at,
        allocations=alloc_outs,
    )


def record_customer_payment(
    db: Session,
    business_id: int,
    customer_id: int,
    user_id: Optional[int],
    data: KhataPayment,
    *,
    commit: bool = True,
) -> CustomerPayment:
    """Record a Khata payment idempotently, allocating across invoices (FIFO or targeted) and legacy dues."""
    clean_key = (data.idempotency_key or "").strip() or None
    if clean_key and len(clean_key) > 120:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="idempotency_key exceeds maximum length of 120 characters",
        )
    if data.invoice_id is not None and data.allocations:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide either invoice_id or allocations, not both",
        )

    requested_amount = _validate_positive_finite(data.amount, "Payment amount")
    payment_method = _normalize_payment_method(data.payment_method)
    note_clean = data.note.strip() if data.note else None

    with sqlite_write_guard(db):
        try:
            replay = _check_payment_idempotency(db, business_id, customer_id, clean_key)
            if replay is not None:
                return replay

            customer = (
                db.query(Customer)
                .filter(Customer.id == customer_id, Customer.business_id == business_id)
                .with_for_update()
                .first()
            )
            if not customer:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

            replay = _check_payment_idempotency(db, business_id, customer_id, clean_key)
            if replay is not None:
                return replay

            extra_ids: List[int] = []
            if data.invoice_id is not None:
                extra_ids.append(int(data.invoice_id))
            if data.allocations:
                extra_ids.extend(int(a.invoice_id) for a in data.allocations)

            locked_invoices = _load_locked_customer_invoices(
                db=db,
                business_id=business_id,
                customer_id=customer_id,
                extra_invoice_ids=extra_ids or None,
            )
            by_id: Dict[int, Invoice] = {inv.id: inv for inv in locked_invoices}
            open_invoice_due, legacy_unallocated_due, total_effective_due, open_invoices = _compute_due_breakdown(
                customer, locked_invoices
            )

            alloc_plan: List[Tuple[Invoice, Decimal]] = []
            legacy_applied = ZERO_MONEY

            if data.invoice_id is not None:
                target_inv = by_id.get(int(data.invoice_id))
                if not target_inv:
                    # Check if invoice exists in another customer/tenant to distinguish 404 vs 400
                    exists_same_biz = (
                        db.query(Invoice.id, Invoice.customer_id)
                        .filter(Invoice.id == int(data.invoice_id), Invoice.business_id == business_id)
                        .first()
                    )
                    if exists_same_biz:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Invoice ID {data.invoice_id} does not belong to customer '{customer.name}'",
                        )
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Invoice ID {data.invoice_id} not found",
                    )
                if target_inv.status != InvoiceStatusEnum.COMPLETED:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Cannot allocate payment to {target_inv.status.value} invoice {target_inv.invoice_number}",
                    )
                inv_due = _invoice_open_due(target_inv)
                if inv_due <= _ROUND_EPS:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Invoice {target_inv.invoice_number} has no remaining Khata balance due",
                    )
                if requested_amount > inv_due + _ROUND_EPS:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Payment ₹{requested_amount:.2f} exceeds due balance ₹{inv_due:.2f} "
                            f"on invoice {target_inv.invoice_number}"
                        ),
                    )
                applied = _paise(min(requested_amount, inv_due))
                alloc_plan.append((target_inv, applied))

            elif data.allocations:
                seen_ids = set()
                alloc_sum = ZERO_MONEY
                for alloc_in in data.allocations:
                    inv_id = int(alloc_in.invoice_id)
                    if inv_id in seen_ids:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Duplicate invoice_id {inv_id} in allocations payload",
                        )
                    seen_ids.add(inv_id)
                    alloc_amt = _validate_positive_finite(alloc_in.amount, f"Allocation amount for invoice {inv_id}")

                    inv = by_id.get(inv_id)
                    if not inv:
                        exists_same_biz = (
                            db.query(Invoice.id)
                            .filter(Invoice.id == inv_id, Invoice.business_id == business_id)
                            .first()
                        )
                        if exists_same_biz:
                            raise HTTPException(
                                status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"Invoice ID {inv_id} does not belong to customer '{customer.name}'",
                            )
                        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Invoice ID {inv_id} not found")
                    if inv.status != InvoiceStatusEnum.COMPLETED:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Cannot allocate payment to {inv.status.value} invoice {inv.invoice_number}",
                        )
                    inv_due = _invoice_open_due(inv)
                    if inv_due <= _ROUND_EPS:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"Invoice {inv.invoice_number} has no remaining balance due",
                        )
                    if alloc_amt > inv_due + _ROUND_EPS:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"Allocated amount ₹{alloc_amt:.2f} exceeds due balance ₹{inv_due:.2f} "
                                f"on invoice {inv.invoice_number}"
                            ),
                        )
                    applied = _paise(min(alloc_amt, inv_due))
                    alloc_sum = _paise(alloc_sum + alloc_amt)
                    alloc_plan.append((inv, applied))

                if abs(alloc_sum - requested_amount) > _ROUND_EPS:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Explicit allocations sum (₹{alloc_sum:.2f}) must equal payment amount "
                            f"(₹{requested_amount:.2f})"
                        ),
                    )

            else:
                if requested_amount > total_effective_due + _ROUND_EPS:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Overpayment rejected: payment amount ₹{requested_amount:.2f} exceeds "
                            f"total customer Khata balance ₹{total_effective_due:.2f}"
                        ),
                    )
                remaining = _paise(min(requested_amount, total_effective_due))
                for inv in open_invoices:
                    if remaining <= _ROUND_EPS:
                        break
                    inv_due = _invoice_open_due(inv)
                    take = _paise(min(remaining, inv_due))
                    if take > _ROUND_EPS:
                        alloc_plan.append((inv, take))
                        remaining = _paise(remaining - take)
                if remaining > _ROUND_EPS:
                    legacy_applied = _paise(min(remaining, legacy_unallocated_due))
                    remaining = _paise(remaining - legacy_applied)

            actual_recorded_amount = _paise(sum((t for _, t in alloc_plan), ZERO_MONEY) + legacy_applied)
            if actual_recorded_amount <= ZERO_MONEY:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="No eligible due balance available for payment allocation",
                )

            now = _utc_now_naive()
            payment = CustomerPayment(
                business_id=business_id,
                customer_id=customer.id,
                amount=actual_recorded_amount,
                payment_method=payment_method,
                reference_note=note_clean,
                idempotency_key=clean_key,
                unallocated_legacy_applied=legacy_applied,
                is_reversed=False,
                created_by_user_id=user_id,
                created_at=now,
            )
            db.add(payment)
            db.flush()

            allocation_audit = []
            for inv, take in alloc_plan:
                db.add(
                    CustomerPaymentAllocation(
                        business_id=business_id,
                        payment_id=payment.id,
                        invoice_id=inv.id,
                        allocated_amount=take,
                        created_at=now,
                    )
                )
                current_due = _invoice_open_due(inv)
                inv.paid_amount = _paise(_paise(inv.paid_amount) + take)
                inv.credit_amount = max(ZERO_MONEY, _paise(current_due - take))
                _refresh_invoice_payment_status(inv)
                allocation_audit.append(
                    {
                        "invoice_id": inv.id,
                        "invoice_number": inv.invoice_number,
                        "allocated_amount": as_float(take),
                        "remaining_credit": as_float(inv.credit_amount),
                        "payment_status": inv.payment_status,
                    }
                )

            new_open_invoice_due = _paise(sum((_invoice_open_due(inv) for inv in open_invoices), ZERO_MONEY))
            new_legacy_due = max(ZERO_MONEY, _paise(legacy_unallocated_due - legacy_applied))
            customer.outstanding_balance = _paise(new_open_invoice_due + new_legacy_due)

            record_audit_log(
                db=db,
                business_id=business_id,
                user_id=user_id,
                action="RECORD_CUSTOMER_PAYMENT",
                entity_type="customer_payment",
                entity_id=str(payment.id),
                details={
                    "customer_id": customer.id,
                    "customer_name": customer.name,
                    "payment_id": payment.id,
                    "amount_paid": payment.amount,
                    "payment_method": payment.payment_method,
                    "legacy_applied": legacy_applied,
                    "allocations": allocation_audit,
                    "remaining_balance": customer.outstanding_balance,
                },
                commit=False,
            )

            if commit:
                db.commit()
                db.refresh(payment)
            else:
                db.flush()
            return payment

        except IntegrityError:
            if commit:
                db.rollback()
            if clean_key:
                replay = _check_payment_idempotency(db, business_id, customer_id, clean_key)
                if replay is not None:
                    return replay
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Customer payment conflict detected; please retry",
            )
        except Exception:
            if commit:
                db.rollback()
            raise


def reverse_customer_payment(
    db: Session,
    business_id: int,
    customer_id: int,
    payment_id: int,
    user_id: Optional[int],
    reason: Optional[str] = None,
    *,
    commit: bool = True,
) -> CustomerPayment:
    """Reverse a recorded Khata payment atomically, restoring invoice balances & customer due."""
    with sqlite_write_guard(db):
        try:
            customer = (
                db.query(Customer)
                .filter(Customer.id == customer_id, Customer.business_id == business_id)
                .with_for_update()
                .first()
            )
            if not customer:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

            payment = (
                db.query(CustomerPayment)
                .filter(
                    CustomerPayment.id == payment_id,
                    CustomerPayment.customer_id == customer_id,
                    CustomerPayment.business_id == business_id,
                )
                .with_for_update()
                .first()
            )
            if not payment:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer payment not found")

            if payment.is_reversed:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Payment has already been reversed",
                )

            alloc_inv_ids = [int(a.invoice_id) for a in payment.allocations]
            locked_invoices = _load_locked_customer_invoices(
                db=db,
                business_id=business_id,
                customer_id=customer_id,
                extra_invoice_ids=alloc_inv_ids or None,
            )
            by_id: Dict[int, Invoice] = {inv.id: inv for inv in locked_invoices}

            open_invoice_due_before, legacy_due_before, _tot, _open = _compute_due_breakdown(
                customer, locked_invoices
            )

            restored_details = []
            for alloc in sorted(payment.allocations, key=lambda a: a.id):
                inv = by_id.get(alloc.invoice_id)
                if not inv:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Linked invoice ID {alloc.invoice_id} not found",
                    )
                if inv.status in (InvoiceStatusEnum.CANCELLED, InvoiceStatusEnum.REFUNDED):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Cannot reverse allocation on {inv.status.value.lower()} invoice {inv.invoice_number}",
                    )
                alloc_amt = _paise(alloc.allocated_amount)
                inv.paid_amount = max(ZERO_MONEY, _paise(_paise(inv.paid_amount) - alloc_amt))
                inv.credit_amount = min(_paise(inv.total_amount), _paise(_paise(inv.credit_amount) + alloc_amt))
                _refresh_invoice_payment_status(inv)
                restored_details.append(
                    {
                        "invoice_id": inv.id,
                        "invoice_number": inv.invoice_number,
                        "restored_amount": as_float(alloc_amt),
                        "credit_amount": as_float(inv.credit_amount),
                        "payment_status": inv.payment_status,
                    }
                )

            open_invoice_due_after = _paise(sum((_invoice_open_due(inv) for inv in locked_invoices), ZERO_MONEY))
            restored_legacy_due = _paise(legacy_due_before + _paise(payment.unallocated_legacy_applied))
            customer.outstanding_balance = _paise(open_invoice_due_after + restored_legacy_due)

            clean_reason = (reason or "Payment reversed by user").strip()[:255]
            payment.is_reversed = True
            payment.reversed_at = _utc_now_naive()
            payment.reversed_reason = clean_reason
            payment.reversed_by_user_id = user_id

            record_audit_log(
                db=db,
                business_id=business_id,
                user_id=user_id,
                action="REVERSE_CUSTOMER_PAYMENT",
                entity_type="customer_payment",
                entity_id=str(payment.id),
                details={
                    "customer_id": customer.id,
                    "payment_id": payment.id,
                    "amount_reversed": payment.amount,
                    "payment_method": payment.payment_method,
                    "legacy_restored": _paise(payment.unallocated_legacy_applied or 0.0),
                    "invoices": restored_details,
                    "new_outstanding_balance": customer.outstanding_balance,
                    "reason": clean_reason,
                },
                commit=False,
            )

            if commit:
                db.commit()
                db.refresh(payment)
            else:
                db.flush()
            return payment
        except Exception:
            if commit:
                db.rollback()
            raise


def list_customer_payments(
    db: Session,
    business_id: int,
    customer_id: int,
) -> List[CustomerPayment]:
    customer = (
        db.query(Customer)
        .filter(Customer.id == customer_id, Customer.business_id == business_id)
        .first()
    )
    if not customer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    return (
        db.query(CustomerPayment)
        .filter(
            CustomerPayment.business_id == business_id,
            CustomerPayment.customer_id == customer_id,
        )
        .order_by(CustomerPayment.created_at.desc(), CustomerPayment.id.desc())
        .all()
    )


def reconcile_customer_khata(
    db: Session,
    business_id: int,
    customer_id: int,
) -> Dict[str, Any]:
    """Recompute & reconcile a customer's invoice dues and outstanding_balance cleanly."""
    with sqlite_write_guard(db):
        customer = (
            db.query(Customer)
            .filter(Customer.id == customer_id, Customer.business_id == business_id)
            .with_for_update()
            .first()
        )
        if not customer:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

        locked_invoices = _load_locked_customer_invoices(db, business_id, customer_id)
        open_invoice_due, legacy_due, total_due, open_invoices = _compute_due_breakdown(customer, locked_invoices)
        previous = _paise(customer.outstanding_balance)
        customer.outstanding_balance = total_due
        db.commit()
        discrepancy = _paise(total_due - previous)
        return {
            "customer_id": customer.id,
            "previous_balance": as_float(previous),
            "reconciled_balance": as_float(total_due),
            "discrepancy": as_float(discrepancy),
            "is_reconciled": abs(discrepancy) <= _ROUND_EPS,
            "open_invoice_due": as_float(open_invoice_due),
            "legacy_unallocated_due": as_float(legacy_due),
            "open_invoice_count": len(open_invoices),
        }
