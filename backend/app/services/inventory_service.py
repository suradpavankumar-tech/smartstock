import contextlib
import threading
from datetime import date, datetime
from typing import Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import case
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.models.anomaly import AnomalyAlert, AnomalySeverityEnum, AnomalyStatusEnum
from app.models.inventory import MovementTypeEnum, StockMovement
from app.models.product import Product, ProductBatch


def _insert_negative_stock_alert(
    bind,
    *,
    business_id: int,
    product_id: int,
    description: str,
) -> None:
    AlertSession = sessionmaker(bind=bind, autoflush=False, autocommit=False)
    with AlertSession() as alert_db:
        alert_db.add(
            AnomalyAlert(
                business_id=business_id,
                alert_type="NEGATIVE_STOCK_ATTEMPT",
                severity=AnomalySeverityEnum.HIGH,
                description=description,
                entity_type="product",
                entity_id=str(product_id),
                status=AnomalyStatusEnum.PENDING_REVIEW,
            )
        )
        alert_db.commit()


def _persist_or_defer_negative_stock_alert(
    db: Session,
    *,
    business_id: int,
    product_id: int,
    description: str,
    exc: BaseException,
) -> None:
    """Persist NEGATIVE_STOCK_ATTEMPT outside the failing transaction.

    On PostgreSQL (or SQLite prior to write lock acquisition), writes directly in an independent session.
    If SQLite holds an uncommitted outer write lock, attaches payload onto `exc` so callers persist it
    immediately after `db.rollback()`.
    """
    bind = db.get_bind()
    if bind is None:
        return
    try:
        _insert_negative_stock_alert(
            bind,
            business_id=business_id,
            product_id=product_id,
            description=description,
        )
    except OperationalError:
        setattr(
            exc,
            "_pending_negative_stock_alert",
            {
                "business_id": business_id,
                "product_id": product_id,
                "description": description,
            },
        )
    except Exception:
        setattr(
            exc,
            "_pending_negative_stock_alert",
            {
                "business_id": business_id,
                "product_id": product_id,
                "description": description,
            },
        )


def persist_deferred_anomaly_alert(db: Session, exc: BaseException) -> None:
    pending = getattr(exc, "_pending_negative_stock_alert", None)
    if not pending:
        return
    setattr(exc, "_pending_negative_stock_alert", None)
    bind = db.get_bind()
    if bind is None:
        return
    try:
        _insert_negative_stock_alert(bind, **pending)
    except Exception:
        pass

_SQLITE_LOCKS_GUARD = threading.Lock()
_SQLITE_DB_LOCKS: Dict[str, threading.RLock] = {}


@contextlib.contextmanager
def sqlite_write_guard(db: Session):
    """Serialize write critical sections when running on SQLite to avoid lock-upgrade busy errors.

    PostgreSQL relies on native row-level ``SELECT ... FOR UPDATE`` locks and runs lock-free here.
    When an active read-only snapshot transaction already started on SQLite (for example via FastAPI
    tenant dependencies), end it cleanly so fresh committed stock/batch state is observed.
    """
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "sqlite":
        yield
        return

    key = str(bind.url)
    with _SQLITE_LOCKS_GUARD:
        lock = _SQLITE_DB_LOCKS.setdefault(key, threading.RLock())

    with lock:
        if not db.new and not db.dirty and not db.deleted and db.in_transaction():
            db.rollback()
        yield


def get_stock_breakdown_map(
    db: Session,
    business_id: int,
    products: List[Product],
    as_of: Optional[date] = None,
) -> Dict[int, Tuple[float, float]]:
    """Return ``{product_id: (saleable_stock, expired_stock)}`` without N+1 queries."""
    if not products:
        return {}
    ref_date = as_of or date.today()
    product_ids = [p.id for p in products]
    batches = (
        db.query(ProductBatch)
        .filter(
            ProductBatch.business_id == business_id,
            ProductBatch.product_id.in_(product_ids),
            ProductBatch.is_active == True,
            ProductBatch.quantity > 0,
        )
        .all()
    )
    by_product: Dict[int, List[ProductBatch]] = {pid: [] for pid in product_ids}
    for b in batches:
        by_product.setdefault(b.product_id, []).append(b)

    result: Dict[int, Tuple[float, float]] = {}
    for p in products:
        p_batches = by_product.get(p.id, [])
        if not p_batches:
            stock = round(max(0.0, float(p.current_stock or 0.0)), 4)
            result[p.id] = (stock, 0.0)
            continue
        expired = round(
            sum(float(b.quantity or 0.0) for b in p_batches if b.expiry_date is not None and b.expiry_date < ref_date),
            4,
        )
        batch_saleable = round(
            sum(float(b.quantity or 0.0) for b in p_batches if b.expiry_date is None or b.expiry_date >= ref_date),
            4,
        )
        unbatched = max(0.0, round(float(p.current_stock or 0.0) - (batch_saleable + expired), 4))
        result[p.id] = (round(batch_saleable + unbatched, 4), expired)
    return result


def ensure_opening_batch_consistency(
    db: Session,
    business_id: int,
    product: Product,
    default_cost: Optional[float] = None,
) -> None:
    """Materialize any legacy/unbatched stock into an explicit undated ``UNBATCHED-OPENING`` lot."""
    active_batches = (
        db.query(ProductBatch)
        .filter(
            ProductBatch.business_id == business_id,
            ProductBatch.product_id == product.id,
            ProductBatch.is_active == True,
        )
        .with_for_update()
        .all()
    )
    active_sum = round(sum(max(0.0, float(b.quantity or 0.0)) for b in active_batches), 4)
    missing_qty = round(float(product.current_stock or 0.0) - active_sum, 4)
    if missing_qty > 1e-4:
        legacy_batch = ProductBatch(
            business_id=business_id,
            product_id=product.id,
            batch_number="UNBATCHED-OPENING",
            quantity=missing_qty,
            purchase_cost=float(default_cost if default_cost is not None else product.purchase_cost or 0.0),
            expiry_date=None,
            received_date=product.created_at.date() if product.created_at else date.today(),
            is_active=True,
            created_at=datetime.utcnow(),
        )
        db.add(legacy_batch)
        db.flush()


def record_stock_movement(
    db: Session,
    business_id: int,
    product_id: int,
    movement_type: MovementTypeEnum,
    quantity: float,
    unit_cost: float,
    reference_type: Optional[str] = None,
    reference_id: Optional[str] = None,
    reason: Optional[str] = None,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
    allow_negative: bool = False,
    batch_id: Optional[int] = None,
) -> StockMovement:
    """Update product stock (and WAC on receipts) and append an immutable StockMovement entry."""
    product = (
        db.query(Product)
        .filter(
            Product.id == product_id,
            Product.business_id == business_id,
        )
        .with_for_update()
        .first()
    )

    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product with ID {product_id} not found in this shop",
        )

    new_stock = round(float(product.current_stock) + float(quantity), 4)
    if new_stock < -1e-6 and not allow_negative:
        desc_text = (
            f"Attempted to deduct {abs(quantity)} units from {product.name} "
            f"with current stock {product.current_stock}"
        )
        exc = HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Insufficient stock for '{product.name}'. "
                f"Current: {product.current_stock}, Requested: {abs(quantity)}"
            ),
        )
        _persist_or_defer_negative_stock_alert(
            db=db,
            business_id=business_id,
            product_id=product.id,
            description=desc_text,
            exc=exc,
        )
        raise exc
    if new_stock < 0 and not allow_negative:
        new_stock = 0.0

    # Update Weighted Average Cost (WAC) on purchase receipts
    if movement_type == MovementTypeEnum.PURCHASE_RECEIVE and quantity > 0:
        prev_units = max(0.0, float(product.current_stock))
        prev_val = prev_units * float(product.purchase_cost)
        new_val = float(quantity) * float(unit_cost)
        total_units = prev_units + float(quantity)
        if total_units > 0:
            product.purchase_cost = round((prev_val + new_val) / total_units, 2)

    product.current_stock = new_stock

    if movement_type in (
        MovementTypeEnum.RECONCILIATION_ADJUSTMENT,
        MovementTypeEnum.AUDIT_CORRECTION,
        MovementTypeEnum.DAMAGE_WASTAGE,
    ):
        abs_qty = abs(float(quantity))
        total_val = abs_qty * float(unit_cost)
        if abs_qty >= 20.0 or total_val >= 2000.0:
            alert = AnomalyAlert(
                business_id=business_id,
                alert_type="LARGE_STOCK_ADJUSTMENT",
                severity=AnomalySeverityEnum.MEDIUM if total_val < 5000 else AnomalySeverityEnum.HIGH,
                description=(
                    f"Large manual stock change for '{product.name}': {quantity} units "
                    f"(Valued at ₹{total_val:.2f}). Reason: {reason or 'Not specified'}"
                ),
                entity_type="stock_movement",
                entity_id=str(product.id),
                status=AnomalyStatusEnum.PENDING_REVIEW,
            )
            db.add(alert)

    movement = StockMovement(
        business_id=business_id,
        product_id=product_id,
        batch_id=batch_id,
        movement_type=movement_type,
        quantity=round(float(quantity), 4),
        balance_after=product.current_stock,
        unit_cost=unit_cost,
        total_cost=round(abs(float(quantity)) * float(unit_cost), 2),
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason,
        notes=notes,
        created_by_user_id=user_id,
        created_at=datetime.utcnow(),
    )
    db.add(movement)
    return movement


def add_batch_stock(
    db: Session,
    business_id: int,
    product: Product,
    quantity: float,
    unit_cost: float,
    movement_type: MovementTypeEnum,
    batch_number: Optional[str] = None,
    expiry_date: Optional[date] = None,
    received_date: Optional[date] = None,
    target_batch_id: Optional[int] = None,
    reference_type: Optional[str] = None,
    reference_id: Optional[str] = None,
    reason: Optional[str] = None,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Tuple[ProductBatch, StockMovement]:
    """Increase stock on an explicit or newly minted ProductBatch and record a linked movement."""
    if quantity <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Positive quantity required to add batch stock",
        )

    batch: Optional[ProductBatch] = None
    if target_batch_id is not None:
        batch = (
            db.query(ProductBatch)
            .filter(
                ProductBatch.id == target_batch_id,
                ProductBatch.business_id == business_id,
                ProductBatch.product_id == product.id,
            )
            .with_for_update()
            .first()
        )
        if not batch:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Target batch ID {target_batch_id} not found for product '{product.name}'",
            )
        batch.quantity = round(float(batch.quantity or 0.0) + float(quantity), 4)
        batch.is_active = True
    else:
        clean_num = (batch_number or "").strip() or f"AUTO-{product.id}-{datetime.utcnow().strftime('%Y%m%d%H%M%S')}"
        batch = ProductBatch(
            business_id=business_id,
            product_id=product.id,
            batch_number=clean_num[:100],
            quantity=round(float(quantity), 4),
            purchase_cost=float(unit_cost),
            expiry_date=expiry_date,
            received_date=received_date or date.today(),
            is_active=True,
            created_at=datetime.utcnow(),
        )
        db.add(batch)
        db.flush()

    movement = record_stock_movement(
        db=db,
        business_id=business_id,
        product_id=product.id,
        movement_type=movement_type,
        quantity=quantity,
        unit_cost=unit_cost,
        reference_type=reference_type,
        reference_id=reference_id,
        reason=reason,
        notes=notes,
        user_id=user_id,
        batch_id=batch.id,
    )
    return batch, movement


def deduct_batches_fefo(
    db: Session,
    business_id: int,
    product: Product,
    quantity_needed: float,
    movement_type: MovementTypeEnum,
    unit_cost: Optional[float] = None,
    reference_type: Optional[str] = None,
    reference_id: Optional[str] = None,
    reason: Optional[str] = None,
    notes: Optional[str] = None,
    user_id: Optional[int] = None,
    target_batch_id: Optional[int] = None,
    allow_expired: bool = False,
    as_of: Optional[date] = None,
) -> List[Tuple[ProductBatch, float, StockMovement]]:
    """Deduct inventory across ProductBatch rows using FEFO ordering.

    Allocation order:
    1. Non-expired dated batches ordered earliest ``expiry_date`` first.
    2. Undated batches (``expiry_date IS NULL``) ordered oldest ``received_date`` / ``id`` first.
    Expired batches are excluded unless ``allow_expired=True`` (e.g., ``DAMAGE_WASTAGE``).
    """
    if quantity_needed <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Deduction quantity must be greater than zero",
        )

    today = as_of or date.today()
    ensure_opening_batch_consistency(db, business_id, product, default_cost=unit_cost)

    base_q = (
        db.query(ProductBatch)
        .filter(
            ProductBatch.business_id == business_id,
            ProductBatch.product_id == product.id,
            ProductBatch.is_active == True,
            ProductBatch.quantity > 0,
        )
        .order_by(
            case((ProductBatch.expiry_date.is_(None), 1), else_=0),
            ProductBatch.expiry_date.asc(),
            ProductBatch.received_date.asc(),
            ProductBatch.id.asc(),
        )
        .with_for_update()
    )
    all_batches = base_q.all()

    if target_batch_id is not None:
        batch = next((b for b in all_batches if b.id == target_batch_id), None)
        if not batch:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Active batch ID {target_batch_id} with stock not found for '{product.name}'",
            )
        if batch.expiry_date is not None and batch.expiry_date < today and not allow_expired:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Batch '{batch.batch_number}' for '{product.name}' expired on {batch.expiry_date} "
                    "and cannot be sold. Use DAMAGE_WASTAGE adjustment to write it off."
                ),
            )
        if float(batch.quantity) + 1e-6 < float(quantity_needed):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Insufficient quantity in batch '{batch.batch_number}' for '{product.name}'. "
                    f"Available: {batch.quantity}, Requested: {quantity_needed}"
                ),
            )
        take = round(float(quantity_needed), 4)
        batch.quantity = round(max(0.0, float(batch.quantity) - take), 4)
        eff_cost = float(unit_cost if unit_cost is not None else product.purchase_cost)
        mv = record_stock_movement(
            db=db,
            business_id=business_id,
            product_id=product.id,
            movement_type=movement_type,
            quantity=-take,
            unit_cost=eff_cost,
            reference_type=reference_type,
            reference_id=reference_id,
            reason=reason,
            notes=notes,
            user_id=user_id,
            batch_id=batch.id,
        )
        return [(batch, take, mv)]

    if allow_expired:
        eligible = all_batches
        expired_qty = 0.0
    else:
        eligible = [b for b in all_batches if b.expiry_date is None or b.expiry_date >= today]
        expired_qty = round(
            sum(float(b.quantity) for b in all_batches if b.expiry_date is not None and b.expiry_date < today),
            4,
        )

    available_saleable = round(sum(float(b.quantity) for b in eligible), 4)
    if available_saleable + 1e-6 < float(quantity_needed):
        desc_text = (
            f"Attempted to deduct {quantity_needed} units from {product.name} with "
            f"saleable stock {available_saleable} (expired: {expired_qty})"
        )
        if expired_qty > 0:
            exc = HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Insufficient non-expired stock for '{product.name}'. "
                    f"Saleable: {available_saleable}, Expired: {expired_qty}, Requested: {quantity_needed}"
                ),
            )
        else:
            exc = HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Insufficient stock for '{product.name}'. "
                    f"Current: {available_saleable}, Requested: {quantity_needed}"
                ),
            )
        _persist_or_defer_negative_stock_alert(
            db=db,
            business_id=business_id,
            product_id=product.id,
            description=desc_text,
            exc=exc,
        )
        raise exc

    allocations: List[Tuple[ProductBatch, float, StockMovement]] = []
    remaining = float(quantity_needed)
    eff_cost = float(unit_cost if unit_cost is not None else product.purchase_cost)

    for batch in eligible:
        if remaining <= 1e-6:
            break
        batch_qty = float(batch.quantity)
        take = round(min(remaining, batch_qty), 4)
        if take <= 0:
            continue
        batch.quantity = round(max(0.0, batch_qty - take), 4)
        remaining = round(max(0.0, remaining - take), 4)
        mv = record_stock_movement(
            db=db,
            business_id=business_id,
            product_id=product.id,
            movement_type=movement_type,
            quantity=-take,
            unit_cost=eff_cost,
            reference_type=reference_type,
            reference_id=reference_id,
            reason=reason,
            notes=notes,
            user_id=user_id,
            batch_id=batch.id,
        )
        allocations.append((batch, take, mv))

    return allocations

