from collections import defaultdict
from datetime import datetime, date, timezone
from decimal import Decimal
import math
from typing import Dict, List, Optional, Tuple
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.utils.money import HUNDRED, ZERO_MONEY, ZERO_QTY, as_float, money, qty, to_decimal

from app.models.purchase import (
    Supplier,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
    POStatusEnum,
)
from app.models.product import Product
from app.models.inventory import MovementTypeEnum
from app.schemas.purchase import POCreate, POReceiptCreate
from app.services.inventory_service import (
    add_batch_stock,
    ensure_opening_batch_consistency,
    sqlite_write_guard,
)

def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def generate_po_number(db: Session, business_id: int) -> str:
    current_year = _utc_now_naive().year
    prefix = f"PO-{current_year}-"
    last_po = db.query(PurchaseOrder).filter(
        PurchaseOrder.business_id == business_id,
        PurchaseOrder.po_number.like(f"{prefix}%")
    ).order_by(PurchaseOrder.id.desc()).with_for_update().first()

    if not last_po:
        return f"{prefix}00001"
    try:
        last_seq = int(last_po.po_number.split("-")[-1])
        return f"{prefix}{last_seq + 1:05d}"
    except (ValueError, IndexError):
        count = db.query(PurchaseOrder).filter(PurchaseOrder.business_id == business_id).count() + 1
        return f"{prefix}{count:05d}"

def create_purchase_order(
    db: Session,
    business_id: int,
    user_id: int,
    data: POCreate,
    commit: bool = True,
) -> PurchaseOrder:
    max_attempts = 5 if commit else 1
    with sqlite_write_guard(db):
        for attempt in range(max_attempts):
            try:
                supplier = db.query(Supplier).filter(
                    Supplier.id == data.supplier_id,
                    Supplier.business_id == business_id
                ).first()
                if not supplier:
                    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Supplier not found")

                subtotal = ZERO_MONEY
                tax_total = ZERO_MONEY
                po_items_to_create = []

                for item_in in data.items:
                    product = db.query(Product).filter(
                        Product.id == item_in.product_id,
                        Product.business_id == business_id
                    ).first()
                    if not product:
                        raise HTTPException(
                            status_code=status.HTTP_404_NOT_FOUND,
                            detail=f"Product ID {item_in.product_id} not found",
                        )

                    q_ord = qty(item_in.quantity_ordered)
                    u_cost = money(item_in.unit_cost)
                    t_rate = money(item_in.tax_rate_percent)
                    line_subtotal = money(q_ord * u_cost)
                    line_tax = money((line_subtotal * t_rate) / HUNDRED)
                    line_total = money(line_subtotal + line_tax)

                    subtotal += line_subtotal
                    tax_total += line_tax

                    po_items_to_create.append({
                        "product_id": product.id,
                        "quantity_ordered": q_ord,
                        "unit_cost": u_cost,
                        "tax_rate_percent": t_rate,
                        "total_cost": line_total
                    })

                po_number = generate_po_number(db, business_id)
                subtotal_q = money(subtotal)
                tax_total_q = money(tax_total)
                po = PurchaseOrder(
                    business_id=business_id,
                    supplier_id=supplier.id,
                    po_number=po_number,
                    status=POStatusEnum.ORDERED,
                    order_date=data.order_date,
                    expected_delivery_date=data.expected_delivery_date,
                    subtotal=subtotal_q,
                    tax_amount=tax_total_q,
                    total_amount=money(subtotal_q + tax_total_q),
                    notes=data.notes,
                    created_by_user_id=user_id,
                    created_at=_utc_now_naive(),
                )
                db.add(po)
                db.flush()

                for item in po_items_to_create:
                    po_item = PurchaseOrderItem(
                        purchase_order_id=po.id,
                        product_id=item["product_id"],
                        quantity_ordered=item["quantity_ordered"],
                        quantity_received=ZERO_QTY,
                        unit_cost=item["unit_cost"],
                        tax_rate_percent=item["tax_rate_percent"],
                        total_cost=item["total_cost"]
                    )
                    db.add(po_item)

                if commit:
                    db.commit()
                    db.refresh(po)
                else:
                    db.flush()
                return po
            except IntegrityError:
                if commit:
                    db.rollback()
                    if attempt + 1 < max_attempts:
                        continue
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Purchase order numbering conflict detected; please retry",
                )
            except Exception:
                if commit:
                    db.rollback()
                raise

def _generate_next_receipt_number(db: Session, po: PurchaseOrder) -> str:
    existing_numbers = (
        db.query(PurchaseReceipt.receipt_number)
        .filter(PurchaseReceipt.purchase_order_id == po.id)
        .with_for_update()
        .all()
    )
    max_seq = 0
    for (rcp_no,) in existing_numbers:
        if not rcp_no:
            continue
        try:
            seq = int(str(rcp_no).rsplit("-", 1)[-1])
            if seq > max_seq:
                max_seq = seq
        except ValueError:
            continue
    return f"RCP-{po.po_number}-{max_seq + 1:02d}"


def _check_existing_receipt_idempotency(
    db: Session,
    business_id: int,
    po_id: int,
    clean_key: Optional[str],
) -> Optional[PurchaseOrder]:
    if not clean_key:
        return None
    existing = (
        db.query(PurchaseReceipt)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseReceipt.purchase_order_id)
        .filter(
            PurchaseOrder.business_id == business_id,
            PurchaseReceipt.idempotency_key == clean_key,
        )
        .first()
    )
    if existing:
        if existing.purchase_order_id != po_id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Idempotency key already used for a different purchase order",
            )
        db.refresh(existing.purchase_order)
        return existing.purchase_order
    return None


def receive_purchase_order_items(
    db: Session,
    business_id: int,
    user_id: int,
    po_id: int,
    data: POReceiptCreate,
) -> PurchaseOrder:
    clean_key = (data.idempotency_key or "").strip() or None
    if clean_key and len(clean_key) > 120:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="idempotency_key exceeds maximum length of 120 characters",
        )

    with sqlite_write_guard(db):
        for attempt in range(3):
            try:
                return _receive_purchase_order_items_once(
                    db=db,
                    business_id=business_id,
                    user_id=user_id,
                    po_id=po_id,
                    data=data,
                    clean_key=clean_key,
                )
            except IntegrityError:
                db.rollback()
                if clean_key:
                    replay = _check_existing_receipt_idempotency(db, business_id, po_id, clean_key)
                    if replay is not None:
                        return replay
                if attempt + 1 < 3:
                    continue
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Purchase receipt conflict detected; please retry",
                )
            except Exception:
                db.rollback()
                raise


def _receive_purchase_order_items_once(
    *,
    db: Session,
    business_id: int,
    user_id: int,
    po_id: int,
    data: POReceiptCreate,
    clean_key: Optional[str],
) -> PurchaseOrder:
            replay = _check_existing_receipt_idempotency(db, business_id, po_id, clean_key)
            if replay is not None:
                return replay

            po = (
                db.query(PurchaseOrder)
                .filter(
                    PurchaseOrder.id == po_id,
                    PurchaseOrder.business_id == business_id,
                )
                .with_for_update()
                .first()
            )
            if not po:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Purchase Order not found",
                )

            replay = _check_existing_receipt_idempotency(db, business_id, po_id, clean_key)
            if replay is not None:
                return replay

            if po.status not in (POStatusEnum.ORDERED, POStatusEnum.PARTIALLY_RECEIVED):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Cannot receive items on a {po.status.value} PO",
                )

            if not data.items:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="At least one receipt line item is required",
                )

            po_items = (
                db.query(PurchaseOrderItem)
                .filter(PurchaseOrderItem.purchase_order_id == po.id)
                .order_by(PurchaseOrderItem.id.asc())
                .with_for_update()
                .all()
            )
            po_items_by_id: Dict[int, PurchaseOrderItem] = {item.id: item for item in po_items}

            requested_by_po_item: Dict[int, Decimal] = defaultdict(lambda: ZERO_QTY)
            line_count_by_po_item: Dict[int, int] = defaultdict(int)
            validated_lines: List[Tuple] = []

            for item_input in data.items:
                raw_qty = item_input.quantity_received_now
                if raw_qty is None or not math.isfinite(float(raw_qty)):
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Receipt quantity must be a finite positive number",
                    )
                qty_now = qty(raw_qty)
                if qty_now <= ZERO_QTY:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="Receipt quantity must be greater than zero",
                    )

                po_item = po_items_by_id.get(item_input.po_item_id)
                if not po_item:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Purchase Order item ID {item_input.po_item_id} does not belong to "
                            f"PO {po.po_number}"
                        ),
                    )

                requested_by_po_item[po_item.id] = qty(requested_by_po_item[po_item.id] + qty_now)
                line_count_by_po_item[po_item.id] += 1
                validated_lines.append((item_input, po_item, qty_now))

            # Validate cumulative quantities against remaining PO item balances before mutating state
            for item_id in sorted(requested_by_po_item.keys()):
                po_item = po_items_by_id[item_id]
                ordered = qty(po_item.quantity_ordered)
                already_received = qty(po_item.quantity_received)
                remaining = qty(ordered - already_received)
                total_requested = requested_by_po_item[item_id]
                if remaining <= ZERO_QTY or total_requested > remaining:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=(
                            f"Over-receiving rejected for PO item #{item_id} "
                            f"(Product ID {po_item.product_id}): ordered {as_float(ordered, 3)}, "
                            f"already received {as_float(already_received, 3)}, "
                            f"remaining {max(0.0, as_float(remaining, 3))}, requested {as_float(total_requested, 3)}"
                        ),
                    )

            # Lock products in canonical ID order to prevent lock-order deadlocks
            product_ids = sorted({po_item.product_id for _, po_item, _ in validated_lines})
            locked_products: Dict[int, Product] = {}
            for pid in product_ids:
                prod = (
                    db.query(Product)
                    .filter(Product.id == pid, Product.business_id == business_id)
                    .with_for_update()
                    .first()
                )
                if not prod:
                    raise HTTPException(
                        status_code=status.HTTP_404_NOT_FOUND,
                        detail=f"Product ID {pid} not found",
                    )
                ensure_opening_batch_consistency(db=db, business_id=business_id, product=prod)
                locked_products[pid] = prod

            receipt_num = _generate_next_receipt_number(db, po)
            supplier_name = po.supplier.name if po.supplier else "Supplier"
            receipt = PurchaseReceipt(
                business_id=business_id,
                purchase_order_id=po.id,
                receipt_number=receipt_num,
                received_date=date.today(),
                notes=data.notes,
                idempotency_key=clean_key,
                created_by_user_id=user_id,
                created_at=_utc_now_naive(),
            )
            db.add(receipt)
            db.flush()

            seen_line_idx: Dict[int, int] = defaultdict(int)
            for item_input, po_item, qty_now in validated_lines:
                seen_line_idx[po_item.id] += 1
                ordered_dec = qty(po_item.quantity_ordered)
                received_dec = qty(po_item.quantity_received)
                line_remaining = qty(ordered_dec - received_dec)
                effective_qty = qty(min(qty_now, line_remaining))
                if effective_qty <= ZERO_QTY:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"Remaining quantity exhausted for PO item #{po_item.id}",
                    )

                new_received = qty(received_dec + effective_qty)
                if new_received >= ordered_dec:
                    new_received = ordered_dec
                po_item.quantity_received = new_received

                prod = locked_products[po_item.product_id]
                clean_batch = item_input.batch_number.strip() if item_input.batch_number else ""
                if clean_batch:
                    batch_label = clean_batch
                elif line_count_by_po_item[po_item.id] > 1:
                    batch_label = f"AUTO-{po.po_number}-{po_item.id}-{receipt_num}-{seen_line_idx[po_item.id]}"
                else:
                    batch_label = f"AUTO-{po.po_number}-{po_item.id}-{receipt_num}"

                batch, _movement = add_batch_stock(
                    db=db,
                    business_id=business_id,
                    product=prod,
                    quantity=as_float(effective_qty, 3),
                    unit_cost=as_float(po_item.unit_cost, 2),
                    movement_type=MovementTypeEnum.PURCHASE_RECEIVE,
                    batch_number=batch_label,
                    expiry_date=item_input.expiry_date,
                    received_date=date.today(),
                    reference_type="purchase_order",
                    reference_id=po.po_number,
                    reason=f"Purchase receiving from {supplier_name} ({receipt_num})",
                    user_id=user_id,
                )

                db.add(
                    PurchaseReceiptItem(
                        purchase_receipt_id=receipt.id,
                        purchase_order_item_id=po_item.id,
                        product_id=prod.id,
                        batch_id=batch.id,
                        quantity_received=effective_qty,
                        unit_cost=money(po_item.unit_cost),
                        batch_number=batch.batch_number,
                        expiry_date=item_input.expiry_date,
                        created_at=_utc_now_naive(),
                    )
                )

            all_completed = all(
                qty(item.quantity_received) >= qty(item.quantity_ordered)
                for item in po_items
            )
            any_received = any(qty(item.quantity_received) > ZERO_QTY for item in po_items)

            if all_completed:
                po.status = POStatusEnum.COMPLETED
                po.received_date = date.today()
            elif any_received:
                po.status = POStatusEnum.PARTIALLY_RECEIVED

            db.commit()
            db.refresh(po)
            return po
