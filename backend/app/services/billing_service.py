from collections import defaultdict
from datetime import datetime
from decimal import Decimal
from typing import Dict, List, Optional, Union

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.utils.money import HUNDRED, ZERO_MONEY, ZERO_QTY, as_float, money, qty, to_decimal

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
    PromoCode,
    SalesReturn,
    SalesReturnItem,
)
from app.models.product import Product
from app.schemas.invoice import InvoiceCreate, SalesReturnCreate
from app.services.promo_service import validate_and_compute_promo_discount
from app.services.inventory_service import (
    _persist_or_defer_negative_stock_alert,
    add_batch_stock,
    deduct_batches_fefo,
    ensure_opening_batch_consistency,
    get_stock_breakdown_map,
    persist_deferred_anomaly_alert,
    sqlite_write_guard,
)


def _generate_yearly_doc_number(db: Session, model_cls, col_attr, prefix_code: str, business_id: int) -> str:
    current_year = datetime.utcnow().year
    prefix = f"{prefix_code}-{current_year}-"
    last_row = (
        db.query(model_cls)
        .filter(model_cls.business_id == business_id, col_attr.like(f"{prefix}%"))
        .order_by(model_cls.id.desc())
        .with_for_update()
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


def _check_existing_invoice_idempotency(
    db: Session,
    business_id: int,
    clean_key: Optional[str],
) -> Optional[Invoice]:
    if not clean_key:
        return None
    return (
        db.query(Invoice)
        .filter(
            Invoice.business_id == business_id,
            Invoice.idempotency_key == clean_key,
        )
        .first()
    )


def create_sale_invoice(
    db: Session,
    business_id: int,
    user_id: int,
    data: InvoiceCreate,
    tax_mode: TaxModeEnum = TaxModeEnum.REGULAR_GST,
) -> Invoice:
    clean_key = (data.idempotency_key or "").strip() or None
    if clean_key and len(clean_key) > 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="idempotency_key exceeds maximum length of 100 characters",
        )

    with sqlite_write_guard(db):
        for attempt in range(5):
            try:
                return _create_sale_invoice_once(
                    db=db,
                    business_id=business_id,
                    user_id=user_id,
                    data=data,
                    tax_mode=tax_mode,
                    clean_key=clean_key,
                )
            except IntegrityError:
                db.rollback()
                if clean_key:
                    existing = _check_existing_invoice_idempotency(db, business_id, clean_key)
                    if existing:
                        return existing
                if attempt < 4:
                    continue
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Invoice numbering conflict detected; please retry",
                )
            except Exception as exc:
                db.rollback()
                persist_deferred_anomaly_alert(db, exc)
                raise


def _create_sale_invoice_once(
    *,
    db: Session,
    business_id: int,
    user_id: int,
    data: InvoiceCreate,
    tax_mode: TaxModeEnum,
    clean_key: Optional[str],
) -> Invoice:
            # 1. Idempotency check under lock so concurrent retries converge cleanly
            existing = _check_existing_invoice_idempotency(db, business_id, clean_key)
            if existing:
                return existing

            # Lock known Customer BEFORE Products/Invoices (standard Customer -> Invoice/Product order)
            prelocked_customer: Optional[Customer] = None
            if data.customer_id is not None:
                if data.customer_id <= 0:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Invalid customer_id: must be a positive integer",
                    )
                prelocked_customer = (
                    db.query(Customer)
                    .filter(Customer.id == data.customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )
                if not prelocked_customer:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail="Customer not found in this business",
                    )

            # 2. Aggregate requested qty per product and lock products in canonical ID order
            requested_by_product: Dict[int, Decimal] = defaultdict(lambda: ZERO_QTY)
            for item_in in data.items:
                requested_by_product[item_in.product_id] = qty(
                    requested_by_product[item_in.product_id] + qty(item_in.quantity)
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
                if saleable_qty + 1e-6 < float(total_req_qty):
                    if expired_qty > 0:
                        exc = HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"Insufficient non-expired stock for '{product.name}'. "
                                f"Saleable: {saleable_qty}, Expired: {expired_qty}, Requested: {as_float(total_req_qty, 3)}"
                            ),
                        )
                    else:
                        exc = HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=(
                                f"Insufficient stock for '{product.name}'. "
                                f"Current: {product.current_stock}, Requested: {as_float(total_req_qty, 3)}"
                            ),
                        )
                    _persist_or_defer_negative_stock_alert(
                        db=db,
                        business_id=business_id,
                        product_id=product.id,
                        description=(
                            f"Attempted to sell {as_float(total_req_qty, 3)} units of {product.name} with "
                            f"saleable stock {saleable_qty} (expired: {expired_qty})"
                        ),
                        exc=exc,
                    )
                    raise exc

            # 3. Validate & compute invoice totals (allocating invoice-level discount before GST)
            subtotal = ZERO_MONEY
            total_tax = ZERO_MONEY
            total_cost = ZERO_MONEY
            line_discount_total = ZERO_MONEY
            prelim_items = []

            for item_in in data.items:
                product = locked_products[item_in.product_id]
                q_dec = qty(item_in.quantity)
                u_price = money(item_in.unit_price)
                u_cost = money(product.purchase_cost)
                line_subtotal = money(q_dec * u_price)
                line_discount = money(min(line_subtotal, max(ZERO_MONEY, money(item_in.discount_amount))))
                base_after_line = money(max(ZERO_MONEY, line_subtotal - line_discount))
                tax_rate = money(product.tax_rate_percent) if tax_mode == TaxModeEnum.REGULAR_GST else ZERO_MONEY
                line_cost = money(q_dec * u_cost)

                subtotal = money(subtotal + line_subtotal)
                total_cost = money(total_cost + line_cost)
                line_discount_total = money(line_discount_total + line_discount)

                prelim_items.append({
                    "product": product,
                    "quantity": q_dec,
                    "unit_price": u_price,
                    "unit_cost": u_cost,
                    "line_subtotal": line_subtotal,
                    "line_discount": line_discount,
                    "base_after_line": base_after_line,
                    "tax_rate_percent": tax_rate,
                    "total_cost": line_cost,
                })

            # 3b. Resolve or auto-register Customer first so promo & loyalty rules apply before GST allocation
            customer_id = data.customer_id
            customer = prelocked_customer
            if customer is not None:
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
                        outstanding_balance=ZERO_MONEY,
                        loyalty_points=ZERO_MONEY,
                        created_at=datetime.utcnow(),
                    )
                    db.add(customer)
                    db.flush()

                customer_id = customer.id

            # 4. Validate promo code & loyalty point redemption, then proportionally allocate overall discounts before GST
            net_after_line_discounts = money(max(ZERO_MONEY, subtotal - line_discount_total))
            manual_overall_discount = money(min(net_after_line_discounts, max(ZERO_MONEY, money(data.discount_amount))))

            applied_promo: Optional[PromoCode] = None
            applied_promo_code_str: Optional[str] = None
            promo_discount = ZERO_MONEY
            remaining_after_manual = money(max(ZERO_MONEY, net_after_line_discounts - manual_overall_discount))

            if data.promo_code and data.promo_code.strip():
                applied_promo, raw_promo_disc = validate_and_compute_promo_discount(
                    db=db,
                    business_id=business_id,
                    code=data.promo_code,
                    order_amount=net_after_line_discounts,
                    lock=True,
                )
                promo_discount = money(min(remaining_after_manual, raw_promo_disc))
                applied_promo_code_str = applied_promo.code
                applied_promo.times_used = int(applied_promo.times_used or 0) + 1

            requested_loyalty_pts = money(max(ZERO_MONEY, money(data.redeem_loyalty_points)))
            loyalty_points_redeemed = ZERO_MONEY
            loyalty_discount = ZERO_MONEY
            remaining_after_promo = money(max(ZERO_MONEY, remaining_after_manual - promo_discount))

            if requested_loyalty_pts > ZERO_MONEY:
                if customer is None:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Customer selection is required to redeem loyalty points",
                    )
                available_pts = money(customer.loyalty_points or ZERO_MONEY)
                if requested_loyalty_pts > available_pts:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Insufficient loyalty points: available {float(available_pts):.2f}, "
                            f"requested {float(requested_loyalty_pts):.2f}"
                        ),
                    )
                loyalty_points_redeemed = money(min(requested_loyalty_pts, remaining_after_promo))
                loyalty_discount = loyalty_points_redeemed
                customer.loyalty_points = money(max(ZERO_MONEY, available_pts - loyalty_points_redeemed))

            overall_discount = money(
                min(net_after_line_discounts, manual_overall_discount + promo_discount + loyalty_discount)
            )
            total_discount = money(min(subtotal, overall_discount + line_discount_total))

            positive_indices = [idx for idx, it in enumerate(prelim_items) if it["base_after_line"] > ZERO_MONEY]
            remaining_extra_disc = overall_discount
            invoice_items_to_create = []
            final_total = ZERO_MONEY

            for idx, it in enumerate(prelim_items):
                if overall_discount > ZERO_MONEY and net_after_line_discounts > ZERO_MONEY and idx in positive_indices:
                    if idx == positive_indices[-1]:
                        extra_disc = money(min(it["base_after_line"], remaining_extra_disc))
                    else:
                        extra_disc = money(overall_discount * (it["base_after_line"] / net_after_line_discounts))
                        extra_disc = money(min(it["base_after_line"], min(remaining_extra_disc, extra_disc)))
                        remaining_extra_disc = money(remaining_extra_disc - extra_disc)
                else:
                    extra_disc = ZERO_MONEY

                effective_line_discount = money(it["line_discount"] + extra_disc)
                taxable_amount = money(max(ZERO_MONEY, it["line_subtotal"] - effective_line_discount))
                line_tax = money((taxable_amount * it["tax_rate_percent"]) / HUNDRED)
                line_total = money(taxable_amount + line_tax)

                total_tax = money(total_tax + line_tax)
                final_total = money(final_total + line_total)

                invoice_items_to_create.append({
                    "product": it["product"],
                    "quantity": it["quantity"],
                    "unit_price": it["unit_price"],
                    "unit_cost": it["unit_cost"],
                    "discount_amount": effective_line_discount,
                    "tax_rate_percent": it["tax_rate_percent"],
                    "tax_amount": line_tax,
                    "total_amount": line_total,
                    "total_cost": it["total_cost"],
                })

            final_total = max(ZERO_MONEY, money(final_total))
            cgst = money(total_tax / Decimal("2"))
            sgst = money(total_tax - cgst)

            if subtotal > ZERO_MONEY and (total_discount / subtotal) > Decimal("0.25"):
                discount_percent = (total_discount / subtotal) * HUNDRED
                db.add(
                    AnomalyAlert(
                        business_id=business_id,
                        alert_type="EXCESSIVE_DISCOUNT",
                        severity=AnomalySeverityEnum.MEDIUM,
                        description=f"High discount rate of {float(discount_percent):.1f}% applied on invoice subtotal ₹{as_float(subtotal):.2f}",
                        entity_type="invoice",
                        status=AnomalyStatusEnum.PENDING_REVIEW,
                    )
                )

            # 5. Update Khata credit balance & award loyalty points (1 point per ₹100 net total)
            loyalty_points_earned = ZERO_MONEY
            if customer is not None and final_total > ZERO_MONEY:
                loyalty_points_earned = money(final_total / HUNDRED)
                customer.loyalty_points = money(to_decimal(customer.loyalty_points) + loyalty_points_earned)

            if data.payment_method == PaymentMethodEnum.CREDIT:
                raw_paid = money(data.paid_amount) if data.paid_amount is not None else ZERO_MONEY
                actual_paid = money(max(ZERO_MONEY, min(final_total, raw_paid)))
                credit_due = money(max(ZERO_MONEY, final_total - actual_paid))
                if customer:
                    customer.outstanding_balance = money(to_decimal(customer.outstanding_balance) + credit_due)
                payment_status = "PAID" if credit_due == ZERO_MONEY else ("PARTIAL" if actual_paid > ZERO_MONEY else "DUE")
            else:
                actual_paid = final_total
                credit_due = ZERO_MONEY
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
                subtotal=money(subtotal),
                discount_amount=money(total_discount),
                tax_amount=money(total_tax),
                cgst_amount=cgst,
                sgst_amount=sgst,
                igst_amount=ZERO_MONEY,
                total_amount=final_total,
                total_cost=money(total_cost),
                paid_amount=actual_paid,
                credit_amount=credit_due,
                payment_method=data.payment_method,
                payment_status=payment_status,
                status=InvoiceStatusEnum.COMPLETED,
                idempotency_key=clean_key,
                promo_code_id=applied_promo.id if applied_promo else None,
                promo_code=applied_promo_code_str,
                promo_discount_amount=promo_discount,
                loyalty_points_earned=loyalty_points_earned,
                loyalty_points_redeemed=loyalty_points_redeemed,
                loyalty_discount_amount=loyalty_discount,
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
                    quantity_needed=as_float(item_data["quantity"], 3),
                    movement_type=MovementTypeEnum.SALE,
                    unit_cost=as_float(item_data["unit_cost"], 2),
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
                            quantity_allocated=qty(alloc_qty),
                            quantity_returned=ZERO_QTY,
                            unit_cost=money(batch_obj.purchase_cost if batch_obj.purchase_cost is not None else item_data["unit_cost"]),
                            created_at=datetime.utcnow(),
                        )
                    )

            db.commit()
            db.refresh(invoice)
            return invoice


def _settle_item_allocations_reverse(
    db: Session,
    business_id: int,
    user_id: int,
    ordered_lines: List[InvoiceItem],
    qty_to_settle: Union[float, Decimal],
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
    remaining = qty(qty_to_settle)
    if not ordered_lines or remaining <= ZERO_QTY:
        return None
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
            if remaining <= ZERO_QTY:
                break
            restorable = qty(max(ZERO_QTY, qty(alloc.quantity_allocated) - qty(alloc.quantity_returned)))
            if restorable <= ZERO_QTY:
                continue
            take = qty(min(remaining, restorable))
            if restock:
                batch_obj, _mv = add_batch_stock(
                    db=db,
                    business_id=business_id,
                    product=prod,
                    quantity=as_float(take, 3),
                    unit_cost=as_float(inv_item.unit_cost, 2),
                    movement_type=MovementTypeEnum.SALE_RETURN,
                    target_batch_id=alloc.batch_id,
                    reference_type=ref_type,
                    reference_id=ref_id,
                    reason=reason_text,
                    user_id=user_id,
                )
                last_batch_id = batch_obj.id
            alloc.quantity_returned = qty(to_decimal(alloc.quantity_returned) + qty(take))
            remaining = qty(remaining - qty(take))

        if remaining <= ZERO_QTY:
            break

    db.flush()

    if remaining > Decimal("0.001"):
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
                quantity=as_float(remaining, 3),
                unit_cost=as_float(ordered_lines[0].unit_cost, 2),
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
            # Standardize lock acquisition order: Customer -> Invoice to match Khata services
            cust_meta = (
                db.query(Invoice.customer_id)
                .filter(Invoice.id == invoice_id, Invoice.business_id == business_id)
                .first()
            )
            cust: Optional[Customer] = None
            if cust_meta and cust_meta.customer_id:
                cust = (
                    db.query(Customer)
                    .filter(Customer.id == cust_meta.customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )

            invoice = (
                db.query(Invoice)
                .filter(Invoice.id == invoice_id, Invoice.business_id == business_id)
                .with_for_update()
                .first()
            )

            if not invoice:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
            if invoice.customer_id and (cust is None or cust.id != invoice.customer_id):
                cust = (
                    db.query(Customer)
                    .filter(Customer.id == invoice.customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )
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
                    already_returned = min(qty(item.quantity), qty(prior_returns_all.get(item.product_id, ZERO_QTY)))
                    prior_returns_all[item.product_id] = max(
                        ZERO_QTY,
                        qty(qty(prior_returns_all.get(item.product_id, ZERO_QTY)) - already_returned),
                    )
                    qty_left = qty(qty(item.quantity) - already_returned)
                    if qty_left > ZERO_QTY:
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
            if invoice.payment_method == PaymentMethodEnum.CREDIT or money(invoice.credit_amount) > ZERO_MONEY:
                invoice.payment_status = "CANCELLED"

            # Reverse remaining open Khata credit due cleanly (using pre-locked Customer)
            if invoice.payment_method == PaymentMethodEnum.CREDIT and invoice.customer_id:
                if cust:
                    reversal = (
                        money(invoice.credit_amount)
                        if invoice.credit_amount is not None and money(invoice.credit_amount) > ZERO_MONEY
                        else ZERO_MONEY
                    )
                    cust.outstanding_balance = max(ZERO_MONEY, money(to_decimal(cust.outstanding_balance) - reversal))
                    invoice.credit_amount = ZERO_MONEY

            # Reverse loyalty points earned/redeemed and promo code usage count
            if invoice.customer_id and cust:
                earned_pts = money(invoice.loyalty_points_earned or ZERO_MONEY)
                redeemed_pts = money(invoice.loyalty_points_redeemed or ZERO_MONEY)
                if earned_pts > ZERO_MONEY or redeemed_pts > ZERO_MONEY:
                    cust.loyalty_points = max(
                        ZERO_MONEY,
                        money(to_decimal(cust.loyalty_points) + redeemed_pts - earned_pts),
                    )
            if invoice.promo_code_id:
                used_promo = (
                    db.query(PromoCode)
                    .filter(
                        PromoCode.id == invoice.promo_code_id,
                        PromoCode.business_id == business_id,
                    )
                    .with_for_update()
                    .first()
                )
                if used_promo:
                    used_promo.times_used = max(0, int(used_promo.times_used or 0) - 1)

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
        for attempt in range(3):
            try:
                return _create_sales_return_once(
                    db=db,
                    business_id=business_id,
                    user_id=user_id,
                    data=data,
                    clean_key=clean_key,
                )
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
                if attempt < 2:
                    continue
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Sales return numbering conflict detected; please retry",
                )
            except Exception as exc:
                db.rollback()
                persist_deferred_anomaly_alert(db, exc)
                raise


def _create_sales_return_once(
    *,
    db: Session,
    business_id: int,
    user_id: int,
    data: SalesReturnCreate,
    clean_key: Optional[str],
) -> SalesReturn:
            # 1. Pre-check idempotency before status validation so full-return retries still replay 200
            replay = _check_existing_return_idempotency(db, business_id, data.invoice_id, clean_key)
            if replay is not None:
                return replay

            # Standardize lock order: Customer -> Invoice
            cust_meta = (
                db.query(Invoice.customer_id)
                .filter(Invoice.id == data.invoice_id, Invoice.business_id == business_id)
                .first()
            )
            cust: Optional[Customer] = None
            if cust_meta and cust_meta.customer_id:
                cust = (
                    db.query(Customer)
                    .filter(Customer.id == cust_meta.customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )

            # 2. Lock invoice so concurrent return attempts serialize per invoice
            invoice = (
                db.query(Invoice)
                .filter(Invoice.id == data.invoice_id, Invoice.business_id == business_id)
                .with_for_update()
                .first()
            )
            if not invoice:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invoice not found")
            if invoice.customer_id and (cust is None or cust.id != invoice.customer_id):
                cust = (
                    db.query(Customer)
                    .filter(Customer.id == invoice.customer_id, Customer.business_id == business_id)
                    .with_for_update()
                    .first()
                )

            # Re-check idempotency after acquiring Invoice lock
            replay = _check_existing_return_idempotency(db, business_id, data.invoice_id, clean_key)
            if replay is not None:
                return replay

            if invoice.status != InvoiceStatusEnum.COMPLETED:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot process return on a {invoice.status.value} invoice",
                )

            invoiced_by_pid: Dict[int, Decimal] = defaultdict(lambda: ZERO_QTY)
            items_by_pid: Dict[int, List[InvoiceItem]] = defaultdict(list)
            for ii in invoice.items:
                invoiced_by_pid[ii.product_id] = qty(invoiced_by_pid[ii.product_id] + qty(ii.quantity))
                items_by_pid[ii.product_id].append(ii)

            prior_returned_by_pid: Dict[int, Decimal] = defaultdict(lambda: ZERO_QTY)
            prior_refunded = ZERO_MONEY
            for ret in invoice.returns:
                prior_refunded = money(prior_refunded + money(ret.refund_amount))
                for r_item in ret.items:
                    prior_returned_by_pid[r_item.product_id] = qty(
                        prior_returned_by_pid[r_item.product_id] + qty(r_item.quantity)
                    )

            requested_by_pid: Dict[int, Decimal] = defaultdict(lambda: ZERO_QTY)
            for req_item in data.items:
                if req_item.product_id not in invoiced_by_pid:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Product ID {req_item.product_id} was not part of invoice {invoice.invoice_number}",
                    )
                requested_by_pid[req_item.product_id] = qty(
                    requested_by_pid[req_item.product_id] + qty(req_item.quantity)
                )

            for pid, req_qty in requested_by_pid.items():
                already = prior_returned_by_pid.get(pid, ZERO_QTY)
                max_returnable = qty(invoiced_by_pid[pid] - already)
                if req_qty > max_returnable:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Return quantity {as_float(req_qty, 3)} exceeds remaining returnable quantity "
                            f"{as_float(max_returnable, 3)} for product ID {pid}"
                        ),
                    )

            return_number = _generate_yearly_doc_number(db, SalesReturn, SalesReturn.return_number, "RET", business_id)
            sales_return = SalesReturn(
                business_id=business_id,
                invoice_id=invoice.id,
                return_number=return_number,
                idempotency_key=clean_key,
                created_by_user_id=user_id,
                refund_amount=ZERO_MONEY,
                reason=data.reason.strip(),
                notes=data.notes,
                created_at=datetime.utcnow(),
            )
            db.add(sales_return)
            db.flush()

            sum_line_totals = sum((money(ii.total_amount) for ii in invoice.items), ZERO_MONEY)
            net_ratio = (money(invoice.total_amount) / sum_line_totals) if sum_line_totals > ZERO_MONEY else Decimal("1")
            total_refund = ZERO_MONEY

            for req_item in data.items:
                pid = req_item.product_id
                req_qty_dec = qty(req_item.quantity)
                matched_lines = items_by_pid[pid]
                line_amt_sum = sum((money(ii.total_amount) for ii in matched_lines), ZERO_MONEY)
                line_qty_sum = sum((qty(ii.quantity) for ii in matched_lines), ZERO_QTY)
                avg_effective_unit = (
                    (line_amt_sum / line_qty_sum) if line_qty_sum > ZERO_QTY else ZERO_MONEY
                ) * net_ratio
                refund_unit = money(avg_effective_unit)
                refund_sub = money(refund_unit * req_qty_dec)
                total_refund = money(total_refund + refund_sub)

                restock_flag = (req_item.restock_inventory or "YES").strip().upper()
                should_restock = restock_flag == "YES"
                settled_batch_id = _settle_item_allocations_reverse(
                    db=db,
                    business_id=business_id,
                    user_id=user_id,
                    ordered_lines=list(reversed(matched_lines)),
                    qty_to_settle=req_qty_dec,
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
                        quantity=req_qty_dec,
                        refund_unit_price=refund_unit,
                        refund_subtotal=refund_sub,
                        restock_inventory="YES" if should_restock else "NO",
                    )
                )

            max_remaining_refund = max(ZERO_MONEY, money(money(invoice.total_amount) - prior_refunded))
            total_refund = min(max_remaining_refund, max(ZERO_MONEY, total_refund))
            sales_return.refund_amount = total_refund

            if invoice.credit_amount is not None and money(invoice.credit_amount) > ZERO_MONEY and invoice.customer_id:
                inv_credit = money(invoice.credit_amount)
                credit_reduction = min(inv_credit, total_refund)
                invoice.credit_amount = max(ZERO_MONEY, money(inv_credit - credit_reduction))
                if cust:
                    cust.outstanding_balance = max(ZERO_MONEY, money(to_decimal(cust.outstanding_balance) - credit_reduction))
                if invoice.credit_amount <= Decimal("0.01"):
                    invoice.payment_status = "REFUNDED" if money(invoice.paid_amount) <= Decimal("0.01") else "PAID"

            db.flush()
            all_returned = True
            for pid, total_invoiced in invoiced_by_pid.items():
                returned_now = qty(prior_returned_by_pid.get(pid, ZERO_QTY) + requested_by_pid.get(pid, ZERO_QTY))
                if returned_now + Decimal("0.001") < total_invoiced:
                    all_returned = False
                    break
            if all_returned:
                invoice.status = InvoiceStatusEnum.REFUNDED

            db.commit()
            db.refresh(sales_return)
            return sales_return
