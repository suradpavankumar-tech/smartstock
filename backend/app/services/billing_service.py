from collections import defaultdict
from datetime import datetime
from typing import Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.anomaly import AnomalyAlert, AnomalySeverityEnum, AnomalyStatusEnum
from app.models.audit import AuditLog
from app.models.business import TaxModeEnum
from app.models.customer import Customer, CustomerPayment, CustomerPaymentAllocation
from app.models.inventory import MovementTypeEnum
from app.models.invoice import (
    Invoice,
    InvoiceItem,
    InvoiceItemBatchAllocation,
    InvoiceStatusEnum,
    PaymentMethodEnum,
    SalesReturn,
    SalesReturnItem,
)
from app.models.product import Product
from app.schemas.invoice import InvoiceCreate, SalesReturnCreate
from app.services.inventory_service import (
    add_batch_stock,
    deduct_batches_fefo,
    ensure_opening_batch_consistency,
    get_stock_breakdown_map,
    sqlite_write_guard,
)


def _generate_yearly_doc_number(db: Session, model_cls, col_attr, prefix_code: str, business_id: int) -> str:
    current_year = datetime.utcnow().year
    prefix = f"{prefix_code}-{current_year}-"
    last_row = (
        db.query(model_cls)
        .filter(model_cls.business_id == business_id, col_attr.like(f"{prefix}%"))
        .order_by(model_cls.id.desc())
        .first()
    )
    if not last_row:
        return f"{prefix}00001"
    try:
        last_seq = int(getattr(last_row, col_attr.key).split("-")[-1])
        return f"{prefix}{last_seq + 1:05d}"
    except (ValueError, IndexError):
        count = db.query(model_cls).filter(model_cls.business_id == business_id).count() + 1
        return f"{prefix}{count:05d}"


def generate_invoice_number(db: Session, business_id: int) -> str:
    return _generate_yearly_doc_number(db, Invoice, Invoice.invoice_number, "INV", business_id)


def create_sale_invoice(
    db: Session,
    business_id: int,
    user_id: int,
    data: InvoiceCreate,
    tax_mode: TaxModeEnum = TaxModeEnum.REGULAR_GST,
) -> Invoice:
    with sqlite_write_guard(db):
        try:
            # 1. Idempotency check under lock so concurrent retries converge cleanly
            if data.idempotency_key:
                existing = (
                    db.query(Invoice)
                    .filter(
                        Invoice.business_id == business_id,
                        Invoice.idempotency_key == data.idempotency_key,
                    )
                    .first()
                )
                if existing:
                    return existing

            # 2. Aggregate requested qty per product and lock products in canonical ID order
            requested_by_product: Dict[int, float] = defaultdict(float)
            for item_in in data.items:
                requested_by_product[item_in.product_id] = round(
                    requested_by_product[item_in.product_id] + float(item_in.quantity),
                    4,
                )

            locked_products: Dict[int, Product] = {}
            for pid in sorted(requested_by_product.keys()):
                product = (
                    db.query(Product)
                    .filter(Product.id == pid, Product.business_id == business_id)
                    .with_for_update()
                    .first()
                )
                if not product:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Product ID {pid} not found",
                    )
                if product.is_archived:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Product '{product.name}' is archived and cannot be billed",
                    )
                ensure_opening_batch_consistency(db, business_id, product)
                locked_products[pid] = product

            # Check saleable (non-expired) stock before mutating inventory
            breakdown = get_stock_breakdown_map(db, business_id, list(locked_products.values()))
            for pid, total_req_qty in requested_by_product.items():
                product = locked_products[pid]
                saleable_qty, expired_qty = breakdown.get(pid, (float(product.current_stock or 0.0), 0.0))
                if saleable_qty + 1e-6 < total_req_qty:
                    if expired_qty > 0:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"Insufficient non-expired stock for '{product.name}'. "
                                f"Saleable: {saleable_qty}, Expired: {expired_qty}, Requested: {total_req_qty}"
                            ),
                        )
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Insufficient stock for '{product.name}'. "
                            f"Current: {product.current_stock}, Requested: {total_req_qty}"
                        ),
                    )

            # 3. Validate & compute invoice totals
            subtotal = 0.0
            total_tax = 0.0
            total_cost = 0.0
            line_discount_total = 0.0
            invoice_items_to_create = []

            for item_in in data.items:
                product = locked_products[item_in.product_id]
                line_subtotal = round(item_in.quantity * item_in.unit_price, 2)
                line_discount = round(min(line_subtotal, item_in.discount_amount), 2)
                taxable_amount = line_subtotal - line_discount
                tax_rate = product.tax_rate_percent if tax_mode == TaxModeEnum.REGULAR_GST else 0.0
                line_tax = round((taxable_amount * tax_rate) / 100.0, 2)
                line_total = taxable_amount + line_tax
                line_cost = round(item_in.quantity * product.purchase_cost, 2)

                subtotal += line_subtotal
                total_tax += line_tax
                total_cost += line_cost
                line_discount_total += line_discount

                invoice_items_to_create.append({
                    "product": product,
                    "quantity": item_in.quantity,
                    "unit_price": item_in.unit_price,
                    "unit_cost": product.purchase_cost,
                    "discount_amount": line_discount,
                    "tax_rate_percent": tax_rate,
                    "tax_amount": line_tax,
                    "total_amount": line_total,
                    "total_cost": line_cost,
                })

            # 4. Overall discount & tax split (50% CGST, 50% SGST intra-state for Karnataka)
            overall_discount = min(subtotal, data.discount_amount)
            total_discount = min(subtotal, overall_discount + line_discount_total)
            final_total = max(0.0, round(subtotal - total_discount + total_tax, 2))
            cgst = round(total_tax / 2.0, 2)
            sgst = round(total_tax - cgst, 2)

            if subtotal > 0 and (total_discount / subtotal) > 0.25:
                discount_percent = (total_discount / subtotal) * 100
                db.add(
                    AnomalyAlert(
                        business_id=business_id,
                        alert_type="EXCESSIVE_DISCOUNT",
                        severity=AnomalySeverityEnum.MEDIUM,
                        description=f"High discount rate of {discount_percent:.1f}% applied on invoice subtotal ₹{subtotal:.2f}",
                        entity_type="invoice",
                        status=AnomalyStatusEnum.PENDING_REVIEW,
                    )
                )

            # 5. Resolve or auto-register Customer & Khata balance
            customer_id = data.customer_id
            customer = None
            if customer_id is not None:
                if customer_id <= 0:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Invalid customer_id: must be a positive integer",
                    )
                customer = (
                    db.query(Customer)
                    .filter(Customer.id == customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )
                if not customer:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Customer not found in this business",
                    )
                customer_id = customer.id
            elif (data.customer_phone and data.customer_phone.strip()) or (data.customer_name and data.customer_name.strip()):
                clean_phone = data.customer_phone.strip() if data.customer_phone else None
                clean_name = data.customer_name.strip() if data.customer_name else None

                if clean_phone:
                    customer = (
                        db.query(Customer)
                        .filter(Customer.business_id == business_id, Customer.phone == clean_phone)
                        .with_for_update()
                        .first()
                    )
                if not customer and clean_name:
                    customer = (
                        db.query(Customer)
                        .filter(Customer.business_id == business_id, Customer.name == clean_name)
                        .with_for_update()
                        .first()
                    )

                if not customer:
                    display_name = clean_name or f"Customer {clean_phone}"
                    customer = Customer(
                        business_id=business_id,
                        name=display_name,
                        phone=clean_phone,
                        outstanding_balance=0.0,
                        created_at=datetime.utcnow(),
                    )
                    db.add(customer)
                    db.flush()

                customer_id = customer.id

            if data.payment_method == PaymentMethodEnum.CREDIT:
                raw_paid = float(data.paid_amount) if data.paid_amount is not None else 0.0
                actual_paid = round(max(0.0, min(final_total, raw_paid)), 2)
                credit_due = round(max(0.0, final_total - actual_paid), 2)
                if customer:
                    customer.outstanding_balance = round((customer.outstanding_balance or 0.0) + credit_due, 2)
                payment_status = "PAID" if credit_due == 0 else ("PARTIAL" if actual_paid > 0 else "DUE")
            else:
                actual_paid = final_total
                credit_due = 0.0
                payment_status = "PAID"

            # 6. Persist invoice & allocate batches via FEFO
            invoice_number = generate_invoice_number(db, business_id)
            invoice = Invoice(
                business_id=business_id,
                invoice_number=invoice_number,
                customer_id=customer.id if customer else None,
                customer_name=data.customer_name or (customer.name if customer else None),
                customer_phone=data.customer_phone or (customer.phone if customer else None),
                created_by_user_id=user_id,
                subtotal=round(subtotal, 2),
                discount_amount=round(total_discount, 2),
                tax_amount=round(total_tax, 2),
                cgst_amount=cgst,
                sgst_amount=sgst,
                igst_amount=0.0,
                total_amount=final_total,
                total_cost=round(total_cost, 2),
                paid_amount=actual_paid,
                credit_amount=credit_due,
                payment_method=data.payment_method,
                payment_status=payment_status,
                status=InvoiceStatusEnum.COMPLETED,
                idempotency_key=data.idempotency_key,
                notes=data.notes,
                created_at=datetime.utcnow(),
            )
            db.add(invoice)
            db.flush()

            for item_data in invoice_items_to_create:
                prod = item_data["product"]
                inv_item = InvoiceItem(
                    invoice_id=invoice.id,
                    product_id=prod.id,
                    product_name=prod.name,
                    unit=prod.unit,
                    quantity=item_data["quantity"],
                    unit_price=item_data["unit_price"],
                    unit_cost=item_data["unit_cost"],
                    discount_amount=item_data["discount_amount"],
                    tax_rate_percent=item_data["tax_rate_percent"],
                    tax_amount=item_data["tax_amount"],
                    total_amount=item_data["total_amount"],
                    total_cost=item_data["total_cost"],
                )
                db.add(inv_item)
                db.flush()

                batch_allocs = deduct_batches_fefo(
                    db=db,
                    business_id=business_id,
                    product=prod,
                    quantity_needed=item_data["quantity"],
                    movement_type=MovementTypeEnum.SALE,
                    unit_cost=item_data["unit_cost"],
                    reference_type="invoice",
                    reference_id=invoice_number,
                    reason="POS Retail Sale (FEFO)",
                    user_id=user_id,
                )
                for batch_obj, alloc_qty, _mv in batch_allocs:
                    db.add(
                        InvoiceItemBatchAllocation(
                            business_id=business_id,
                            invoice_id=invoice.id,
                            invoice_item_id=inv_item.id,
                            batch_id=batch_obj.id,
                            quantity_allocated=alloc_qty,
                            quantity_returned=0.0,
                            unit_cost=float(batch_obj.purchase_cost or item_data["unit_cost"]),
                            created_at=datetime.utcnow(),
                        )
                    )

            db.commit()
            db.refresh(invoice)
            return invoice
        except Exception:
            db.rollback()
            raise


def _settle_item_allocations_reverse(
    db: Session,
    business_id: int,
    user_id: int,
    ordered_lines: List[InvoiceItem],
    qty_to_settle: float,
    restock: bool,
    reason_text: str,
    ref_type: str,
    ref_id: str,
) -> Optional[int]:
    """Settle or restore sold quantities across original InvoiceItemBatchAllocation rows in LIFO order.

    When ``restock=True``, each settled allocation adds stock directly back to its original ``batch_id``.
    When ``restock=False`` (e.g., damaged return), allocations are marked returned without modifying
    inventory so a subsequent cancellation cannot re-credit damaged units. Synthetic ``RETURN-*``
    batches are minted ONLY for true pre-WP-01 legacy lines that have zero allocation records.
    """
    if not ordered_lines or qty_to_settle <= 1e-6:
        return None

    remaining = round(float(qty_to_settle), 4)
    last_batch_id: Optional[int] = None
    product_id = ordered_lines[0].product_id

    prod = (
        db.query(Product)
        .filter(Product.id == product_id, Product.business_id == business_id)
        .with_for_update()
        .first()
    )
    if not prod:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found for restoration")

    has_any_allocs = False
    for inv_item in ordered_lines:
        allocations = (
            db.query(InvoiceItemBatchAllocation)
            .filter(
                InvoiceItemBatchAllocation.invoice_item_id == inv_item.id,
                InvoiceItemBatchAllocation.business_id == business_id,
            )
            .order_by(InvoiceItemBatchAllocation.id.desc())
            .with_for_update()
            .all()
        )
        if allocations:
            has_any_allocs = True

        for alloc in allocations:
            if remaining <= 1e-6:
                break
            restorable = round(max(0.0, float(alloc.quantity_allocated) - float(alloc.quantity_returned)), 4)
            if restorable <= 1e-6:
                continue
            take = round(min(remaining, restorable), 4)
            if restock:
                batch_obj, _mv = add_batch_stock(
                    db=db,
                    business_id=business_id,
                    product=prod,
                    quantity=take,
                    unit_cost=float(inv_item.unit_cost),
                    movement_type=MovementTypeEnum.SALE_RETURN,
                    target_batch_id=alloc.batch_id,
                    reference_type=ref_type,
                    reference_id=ref_id,
                    reason=reason_text,
                    user_id=user_id,
                )
                last_batch_id = batch_obj.id
            alloc.quantity_returned = round(float(alloc.quantity_returned) + take, 4)
            remaining = round(max(0.0, remaining - take), 4)

        if remaining <= 1e-6:
            break

    db.flush()

    if remaining > 1e-4:
        if has_any_allocs:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Return quantity exceeds remaining unreturned batch allocations",
            )
        if restock:
            # True legacy pre-WP-01 invoice line with zero allocation history
            batch_obj, _mv = add_batch_stock(
                db=db,
                business_id=business_id,
                product=prod,
                quantity=remaining,
                unit_cost=float(ordered_lines[0].unit_cost),
                movement_type=MovementTypeEnum.SALE_RETURN,
                batch_number=f"RETURN-{ref_id}",
                reference_type=ref_type,
                reference_id=ref_id,
                reason=reason_text,
                user_id=user_id,
            )
            last_batch_id = batch_obj.id

    return last_batch_id


def cancel_sale_invoice(
    db: Session,
    business_id: int,
    user_id: int,
    invoice_id: int,
    reason: str,
) -> Invoice:
    with sqlite_write_guard(db):
        try:
            invoice = (
                db.query(Invoice)
                .filter(Invoice.id == invoice_id, Invoice.business_id == business_id)
                .with_for_update()
                .first()
            )

            if not invoice:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
            if invoice.status == InvoiceStatusEnum.CANCELLED:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invoice is already cancelled")
            if invoice.status == InvoiceStatusEnum.REFUNDED:
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invoice is already refunded")

            active_khata_allocs = (
                db.query(CustomerPaymentAllocation)
                .join(CustomerPayment, CustomerPayment.id == CustomerPaymentAllocation.payment_id)
                .filter(
                    CustomerPaymentAllocation.invoice_id == invoice.id,
                    CustomerPaymentAllocation.business_id == business_id,
                    CustomerPayment.is_reversed == False,
                )
                .all()
            )
            if active_khata_allocs:
                settled_total = round(sum(float(a.allocated_amount or 0.0) for a in active_khata_allocs), 2)
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        f"Cannot cancel invoice {invoice.invoice_number}: ₹{settled_total:.2f} in active "
                        "Khata payment allocations exist. Reverse the linked Khata payment(s) first."
                    ),
                )

            # Count ALL previously returned quantities (both YES and NO restock_inventory) for legacy fallback lines
            prior_returns_all: Dict[int, float] = defaultdict(float)
            for ret in invoice.returns:
                for r_item in ret.items:
                    prior_returns_all[r_item.product_id] = round(
                        prior_returns_all[r_item.product_id] + float(r_item.quantity),
                        4,
                    )

            for item in invoice.items:
                item_allocs = (
                    db.query(InvoiceItemBatchAllocation)
                    .filter(
                        InvoiceItemBatchAllocation.invoice_item_id == item.id,
                        InvoiceItemBatchAllocation.business_id == business_id,
                    )
                    .with_for_update()
                    .all()
                )
                if item_allocs:
                    # Allocation-tracked line: unsettled qty already excludes ALL YES + NO returns
                    unsettled = round(
                        sum(max(0.0, float(a.quantity_allocated) - float(a.quantity_returned)) for a in item_allocs),
                        4,
                    )
                    if unsettled > 1e-6:
                        _settle_item_allocations_reverse(
                            db=db,
                            business_id=business_id,
                            user_id=user_id,
                            ordered_lines=[item],
                            qty_to_settle=unsettled,
                            restock=True,
                            reason_text=f"Invoice cancellation: {reason}",
                            ref_type="invoice_cancel",
                            ref_id=invoice.invoice_number,
                        )
                else:
                    # Legacy pre-WP-01 line: exclude all prior returned items (restocked OR damaged)
                    already_returned = min(float(item.quantity), prior_returns_all.get(item.product_id, 0.0))
                    prior_returns_all[item.product_id] = round(
                        max(0.0, prior_returns_all.get(item.product_id, 0.0) - already_returned),
                        4,
                    )
                    qty_left = round(float(item.quantity) - already_returned, 4)
                    if qty_left > 1e-6:
                        _settle_item_allocations_reverse(
                            db=db,
                            business_id=business_id,
                            user_id=user_id,
                            ordered_lines=[item],
                            qty_to_settle=qty_left,
                            restock=True,
                            reason_text=f"Invoice cancellation: {reason}",
                            ref_type="invoice_cancel",
                            ref_id=invoice.invoice_number,
                        )

            invoice.status = InvoiceStatusEnum.CANCELLED
            invoice.cancelled_reason = reason
            if invoice.payment_method == PaymentMethodEnum.CREDIT or (invoice.credit_amount or 0.0) > 0:
                invoice.payment_status = "CANCELLED"

            # Reverse remaining open Khata credit due cleanly
            if invoice.payment_method == PaymentMethodEnum.CREDIT and invoice.customer_id:
                cust = (
                    db.query(Customer)
                    .filter(Customer.id == invoice.customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )
                if cust:
                    reversal = (
                        float(invoice.credit_amount)
                        if invoice.credit_amount is not None and invoice.credit_amount > 0
                        else 0.0
                    )
                    cust.outstanding_balance = max(0.0, round((cust.outstanding_balance or 0.0) - reversal, 2))
                    invoice.credit_amount = 0.0

            # Check repeated cancellations today via AuditLog timestamp (plus this cancellation = +1)
            today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
            prior_cancels_today = (
                db.query(AuditLog)
                .filter(
                    AuditLog.business_id == business_id,
                    AuditLog.action == "CANCEL_INVOICE",
                    AuditLog.created_at >= today_start,
                )
                .count()
            )
            total_cancels_today = prior_cancels_today + 1
            if total_cancels_today >= 3:
                db.add(
                    AnomalyAlert(
                        business_id=business_id,
                        alert_type="REPEATED_CANCELLATION",
                        severity=AnomalySeverityEnum.HIGH,
                        description=(
                            f"Multiple invoices ({total_cancels_today}) have been cancelled today. "
                            "Review cashier activity."
                        ),
                        entity_type="invoice",
                        entity_id=invoice.invoice_number,
                        status=AnomalyStatusEnum.PENDING_REVIEW,
                    )
                )

            db.commit()
            db.refresh(invoice)
            return invoice
        except Exception:
            db.rollback()
            raise


def _check_existing_return_idempotency(
    db: Session,
    business_id: int,
    invoice_id: int,
    clean_key: Optional[str],
) -> Optional[SalesReturn]:
    if not clean_key:
        return None
    existing = (
        db.query(SalesReturn)
        .filter(
            SalesReturn.business_id == business_id,
            SalesReturn.idempotency_key == clean_key,
        )
        .first()
    )
    if existing:
        if existing.invoice_id != invoice_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key already used for a different invoice return",
            )
        return existing
    return None


def create_sales_return(
    db: Session,
    business_id: int,
    user_id: int,
    data: SalesReturnCreate,
) -> SalesReturn:
    """Process a partial or full sales return idempotently and restock original FEFO batches cleanly."""
    clean_key = (data.idempotency_key or "").strip() or None

    with sqlite_write_guard(db):
        try:
            # 1. Pre-check idempotency before status validation so full-return retries still replay 200
            replay = _check_existing_return_idempotency(db, business_id, data.invoice_id, clean_key)
            if replay is not None:
                return replay

            # 2. Lock invoice so concurrent return attempts serialize per invoice
            invoice = (
                db.query(Invoice)
                .filter(Invoice.id == data.invoice_id, Invoice.business_id == business_id)
                .with_for_update()
                .first()
            )
            if not invoice:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")

            # Re-check idempotency after acquiring Invoice lock
            replay = _check_existing_return_idempotency(db, business_id, data.invoice_id, clean_key)
            if replay is not None:
                return replay

            if invoice.status != InvoiceStatusEnum.COMPLETED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot process return on a {invoice.status.value} invoice",
                )

            invoiced_by_pid: Dict[int, float] = defaultdict(float)
            items_by_pid: Dict[int, List[InvoiceItem]] = defaultdict(list)
            for ii in invoice.items:
                invoiced_by_pid[ii.product_id] = round(invoiced_by_pid[ii.product_id] + float(ii.quantity), 4)
                items_by_pid[ii.product_id].append(ii)

            prior_returned_by_pid: Dict[int, float] = defaultdict(float)
            prior_refunded = 0.0
            for ret in invoice.returns:
                prior_refunded = round(prior_refunded + float(ret.refund_amount or 0.0), 2)
                for r_item in ret.items:
                    prior_returned_by_pid[r_item.product_id] = round(
                        prior_returned_by_pid[r_item.product_id] + float(r_item.quantity),
                        4,
                    )

            requested_by_pid: Dict[int, float] = defaultdict(float)
            for req_item in data.items:
                if req_item.product_id not in invoiced_by_pid:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Product ID {req_item.product_id} was not part of invoice {invoice.invoice_number}",
                    )
                requested_by_pid[req_item.product_id] = round(
                    requested_by_pid[req_item.product_id] + float(req_item.quantity),
                    4,
                )

            for pid, req_qty in requested_by_pid.items():
                already = prior_returned_by_pid.get(pid, 0.0)
                max_returnable = round(invoiced_by_pid[pid] - already, 4)
                if req_qty > max_returnable + 1e-6:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Return quantity {req_qty} exceeds remaining returnable quantity "
                            f"{max_returnable} for product ID {pid}"
                        ),
                    )

            return_number = _generate_yearly_doc_number(db, SalesReturn, SalesReturn.return_number, "RET", business_id)
            sales_return = SalesReturn(
                business_id=business_id,
                invoice_id=invoice.id,
                return_number=return_number,
                idempotency_key=clean_key,
                created_by_user_id=user_id,
                refund_amount=0.0,
                reason=data.reason.strip(),
                notes=data.notes,
                created_at=datetime.utcnow(),
            )
            db.add(sales_return)
            db.flush()

            sum_line_totals = sum(float(ii.total_amount) for ii in invoice.items)
            net_ratio = (float(invoice.total_amount) / sum_line_totals) if sum_line_totals > 0 else 1.0
            total_refund = 0.0

            for req_item in data.items:
                pid = req_item.product_id
                matched_lines = items_by_pid[pid]
                avg_effective_unit = (
                    sum(float(ii.total_amount) for ii in matched_lines)
                    / max(1e-9, sum(float(ii.quantity) for ii in matched_lines))
                ) * net_ratio
                refund_unit = round(avg_effective_unit, 2)
                refund_sub = round(refund_unit * float(req_item.quantity), 2)
                total_refund = round(total_refund + refund_sub, 2)

                restock_flag = (req_item.restock_inventory or "YES").strip().upper()
                should_restock = restock_flag == "YES"
                settled_batch_id = _settle_item_allocations_reverse(
                    db=db,
                    business_id=business_id,
                    user_id=user_id,
                    ordered_lines=list(reversed(matched_lines)),
                    qty_to_settle=float(req_item.quantity),
                    restock=should_restock,
                    reason_text=f"Sales Return ({return_number}): {data.reason}",
                    ref_type="sales_return",
                    ref_id=return_number,
                )

                db.add(
                    SalesReturnItem(
                        sales_return_id=sales_return.id,
                        product_id=pid,
                        batch_id=settled_batch_id if should_restock else None,
                        quantity=round(float(req_item.quantity), 4),
                        refund_unit_price=refund_unit,
                        refund_subtotal=refund_sub,
                        restock_inventory="YES" if should_restock else "NO",
                    )
                )

            max_remaining_refund = round(max(0.0, float(invoice.total_amount) - prior_refunded), 2)
            total_refund = round(min(max_remaining_refund, max(0.0, total_refund)), 2)
            sales_return.refund_amount = total_refund

            if invoice.credit_amount and invoice.credit_amount > 0 and invoice.customer_id:
                cust = (
                    db.query(Customer)
                    .filter(Customer.id == invoice.customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )
                credit_reduction = round(min(float(invoice.credit_amount), total_refund), 2)
                invoice.credit_amount = round(max(0.0, float(invoice.credit_amount) - credit_reduction), 2)
                if cust:
                    cust.outstanding_balance = round(max(0.0, float(cust.outstanding_balance or 0.0) - credit_reduction), 2)
                if invoice.credit_amount <= 0.01:
                    invoice.payment_status = "REFUNDED" if float(invoice.paid_amount or 0.0) <= 0.01 else "PAID"

            db.flush()
            all_returned = True
            for pid, total_invoiced in invoiced_by_pid.items():
                returned_now = prior_returned_by_pid.get(pid, 0.0) + requested_by_pid.get(pid, 0.0)
                if returned_now + 1e-4 < total_invoiced:
                    all_returned = False
                    break
            if all_returned:
                invoice.status = InvoiceStatusEnum.REFUNDED

            db.commit()
            db.refresh(sales_return)
            return sales_return
        except IntegrityError:
            db.rollback()
            if clean_key:
                existing = (
                    db.query(SalesReturn)
                    .filter(
                        SalesReturn.business_id == business_id,
                        SalesReturn.idempotency_key == clean_key,
                    )
                    .first()
                )
                if existing:
                    if existing.invoice_id != data.invoice_id:
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT,
                            detail="Idempotency key already used for a different invoice return",
                        )
                    return existing
            raise
        except Exception:
            db.rollback()
            raise
