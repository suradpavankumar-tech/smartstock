"""
SmartStock Demand Forecasting Engine v3.0 ("Simple Outside, Hard-Working Inside")

Research-grounded, Vercel-serverless-safe forecasting and replenishment engine:
  - 3-query batch SQL pipeline (eliminates N+1 per-SKU queries)
  - Stockout-censored demand masking using StockMovement ledger
  - Syntetos-Boylan-Croston (SBC) ADI / CV^2 demand classification
  - Intermittent/lumpy SKU models: SBA & TSB (decaying probability for fading/perishable SKUs)
  - Smooth/erratic SKU walk-forward tournament:
      1. scikit-learn Ridge Regression (lags + day-of-week + payday + Indian festivals)
      2. Damped Holt Exponential Smoothing (phi=0.88)
      3. Learned Day-of-Week Seasonal Naive
  - Category-level hierarchical cold-start pooling for new SKUs (<7 days history)
  - Projected stock (on_hand + incoming PO), empirical upper-quantile safety stock,
    fractional-UoM-safe rounding (kg/L vs. discrete packs), and FEFO expiry guard.
"""
from __future__ import annotations

import math
from collections import defaultdict
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
import pandas as pd
from fastapi import HTTPException, status
from sklearn.linear_model import Ridge
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.models.inventory import StockMovement
from app.models.invoice import Invoice, InvoiceItem, InvoiceStatusEnum
from app.models.product import Product, ProductBatch
from app.models.purchase import POStatusEnum, PurchaseOrder, PurchaseOrderItem
from app.schemas.forecast import (
    ForecastDailyPoint,
    ForecastItemOut,
    ModelEvaluationMetrics,
    ProductForecastReport,
)
from app.services.forecast_calendar import (
    get_festival_signal,
    get_upcoming_festival_label,
    is_payday_window,
)

MIN_DAYS_FOR_ENSEMBLE = 14
MODEL_VERSION = "smartstock-v3.0-sbc-ridge-tsb"

# Syntetos-Boylan-Croston (2005) exact cutoffs
ADI_THRESHOLD = 1.32
CV2_THRESHOLD = 0.49

# Units where fractional order quantities (e.g., 2.5 kg, 1.5 L) must be preserved
FRACTIONAL_UNITS = {"kg", "kilogram", "g", "gm", "gram", "l", "ltr", "litre", "liter", "ml"}


# ---------------------------------------------------------------------------
# Pure Mathematical Core (SBC, SBA, TSB, Damped Holt, Ridge, UoM Rounding)
# ---------------------------------------------------------------------------

def classify_demand_sbc(values: np.ndarray) -> Tuple[str, str, Optional[float], Optional[float]]:
    """
    Syntetos-Boylan-Croston (2005) classification on uncensored demand array.
    Returns (pattern_code, human_label, adi, cv_squared).
    """
    n = len(values)
    non_zero = values[values > 0]
    nz_count = len(non_zero)
    if n == 0 or nz_count == 0:
        return ("NEW", "New Item", None, None)

    adi = float(n / nz_count)
    if nz_count >= 2 and float(np.mean(non_zero)) > 0:
        mean_nz = float(np.mean(non_zero))
        std_nz = float(np.std(non_zero, ddof=0))
        cv2 = float((std_nz / mean_nz) ** 2)
    else:
        cv2 = 0.0

    if adi < ADI_THRESHOLD and cv2 < CV2_THRESHOLD:
        return ("DAILY_STAPLE", "Daily Staple", round(adi, 2), round(cv2, 2))
    if adi < ADI_THRESHOLD and cv2 >= CV2_THRESHOLD:
        return ("ERRATIC", "Spiky Seller", round(adi, 2), round(cv2, 2))
    if adi >= ADI_THRESHOLD and cv2 < CV2_THRESHOLD:
        return ("OCCASIONAL", "Occasional Seller", round(adi, 2), round(cv2, 2))
    return ("LUMPY", "Bulk / Irregular", round(adi, 2), round(cv2, 2))


def forecast_sba(values: np.ndarray, alpha: float = 0.15) -> float:
    """
    Syntetos-Boylan Approximation (2005): bias-corrected Croston estimator.
    y_hat = (1 - alpha / 2) * (z_hat / p_hat)
    """
    if len(values) == 0 or np.sum(values > 0) == 0:
        return 0.0

    first_nz = int(np.argmax(values > 0))
    z_hat = float(values[first_nz])
    p_hat = float(max(1, first_nz + 1))
    interval = 1

    for v in values[first_nz + 1:]:
        if v > 0:
            z_hat = alpha * float(v) + (1.0 - alpha) * z_hat
            p_hat = alpha * float(interval) + (1.0 - alpha) * p_hat
            interval = 1
        else:
            interval += 1

    if p_hat <= 0:
        return 0.0
    return max(0.0, (1.0 - alpha / 2.0) * (z_hat / p_hat))


def forecast_tsb(values: np.ndarray, alpha: float = 0.15, beta: float = 0.15) -> float:
    """
    Teunter-Syntetos-Babai (2011): updates demand probability d_hat on EVERY period
    (including zeros), so fading or discontinued SKUs decay cleanly toward zero.
    """
    if len(values) == 0 or np.sum(values > 0) == 0:
        return 0.0

    first_nz = int(np.argmax(values > 0))
    z_hat = float(values[first_nz])
    d_hat = float(np.mean(values[: first_nz + 1] > 0))

    for v in values[first_nz + 1:]:
        if v > 0:
            z_hat = z_hat + alpha * (float(v) - z_hat)
            d_hat = d_hat + beta * (1.0 - d_hat)
        else:
            d_hat = d_hat + beta * (0.0 - d_hat)

    return max(0.0, d_hat * z_hat)


def forecast_damped_holt(
    values: np.ndarray,
    alpha: float = 0.30,
    beta: float = 0.12,
    phi: float = 0.88,
) -> float:
    """Damped Holt linear trend smoothing (prevents runaway trend extrapolation)."""
    if len(values) == 0:
        return 0.0
    if len(values) == 1:
        return max(0.0, float(values[0]))
    level = float(values[0])
    trend = float(values[1] - values[0]) * 0.5
    for v in values[1:]:
        prev_level = level
        level = alpha * float(v) + (1.0 - alpha) * (level + phi * trend)
        trend = beta * (level - prev_level) + (1.0 - beta) * phi * trend
    return max(0.0, level + phi * trend)


def _compute_dow_multipliers(dates: List[date], values: np.ndarray) -> Dict[int, float]:
    """
    Learns per-SKU day-of-week multipliers shrunk toward 1.0 (empirical Bayes)
    so sparse SKUs don't overfit noisy single-weekday spikes.
    """
    overall = float(np.mean(values)) if len(values) > 0 else 0.0
    if overall <= 1e-6 or len(values) < 14:
        return {d: 1.0 for d in range(7)}

    by_dow: Dict[int, List[float]] = defaultdict(list)
    for d, v in zip(dates, values):
        by_dow[d.weekday()].append(float(v))

    multipliers: Dict[int, float] = {}
    prior_weight = 3.0  # shrink toward 1.0 until >=3 observations per weekday
    for dow in range(7):
        obs = by_dow.get(dow, [])
        if not obs:
            multipliers[dow] = 1.0
        else:
            raw_ratio = float(np.mean(obs)) / overall
            shrunk = (len(obs) * raw_ratio + prior_weight * 1.0) / (len(obs) + prior_weight)
            multipliers[dow] = round(float(np.clip(shrunk, 0.70, 1.45)), 3)
    return multipliers


def _build_ridge_row(
    target_date: date,
    lag1: float,
    lag7: float,
    roll7: float,
) -> List[float]:
    dow = target_date.weekday()
    fest_intensity, _ = get_festival_signal(target_date)
    return [
        lag1,
        lag7,
        roll7,
        1.0 if dow in (5, 6) else 0.0,
        1.0 if dow in (0, 1) else 0.0,
        1.0 if is_payday_window(target_date) else 0.0,
        fest_intensity,
    ]


def _fit_and_predict_ridge(
    dates: List[date],
    values: np.ndarray,
    horizon_days: int,
) -> Optional[Tuple[np.ndarray, Ridge]]:
    """
    Trains scikit-learn Ridge Regression with lag + Indian retail calendar features
    and produces recursive multi-step daily forecasts.
    """
    n = len(values)
    if n < 14:
        return None

    X_rows: List[List[float]] = []
    y_rows: List[float] = []
    for idx in range(7, n):
        lag1 = float(values[idx - 1])
        lag7 = float(values[idx - 7])
        roll7 = float(np.mean(values[idx - 7 : idx]))
        X_rows.append(_build_ridge_row(dates[idx], lag1, lag7, roll7))
        y_rows.append(float(values[idx]))

    if len(X_rows) < 7:
        return None

    model = Ridge(alpha=5.0)
    model.fit(np.array(X_rows, dtype=float), np.array(y_rows, dtype=float))

    # Recursive horizon forecast
    history = list(values.astype(float))
    last_date = dates[-1]
    preds: List[float] = []
    max_cap = max(float(np.max(values)) * 2.0, float(np.mean(values)) * 3.0, 1.0)

    for step in range(1, horizon_days + 1):
        target_date = last_date + timedelta(days=step)
        lag1 = history[-1]
        lag7 = history[-7]
        roll7 = float(np.mean(history[-7:]))
        row = np.array([_build_ridge_row(target_date, lag1, lag7, roll7)], dtype=float)
        pred = float(np.clip(model.predict(row)[0], 0.0, max_cap))
        preds.append(pred)
        history.append(pred)

    return np.array(preds, dtype=float), model


def round_order_qty(raw_qty: float, unit: str, min_order_qty: float = 0.0) -> float:
    """
    Fractional-UoM-safe rounding (avoids Odoo #263663 over-ordering bug on loose kg/L):
      - Loose weight/volume (kg, L, g, ml): round up to nearest 0.5 (or 0.25 if < 2)
      - Discrete packs/pieces: round up to whole integer
    Enforces min_order_qty only when raw_qty > 0.
    """
    if raw_qty <= 0.01:
        return 0.0
    u = (unit or "piece").strip().lower()
    if u in FRACTIONAL_UNITS:
        step = 0.25 if raw_qty < 2.0 else 0.5
        qty = math.ceil(raw_qty / step) * step
        qty = round(qty, 2)
    else:
        qty = float(math.ceil(raw_qty))

    if min_order_qty and min_order_qty > 0 and qty < min_order_qty:
        qty = float(min_order_qty)
    return round(qty, 2)


def _compute_quantile_safety_stock(
    uncensored_values: np.ndarray,
    daily_rate: float,
    lead_plus_review_days: int,
    is_intermittent: bool,
) -> float:
    """
    Empirical upper-quantile safety buffer (Kolassa 2016 / M5 Uncertainty principle):
    avoids normal z*sigma underestimation on skewed/intermittent Kirana SKUs.
    """
    if daily_rate <= 0 or len(uncensored_values) == 0:
        return 0.0

    if len(uncensored_values) >= 7:
        p90_daily = float(np.percentile(uncensored_values, 90))
        excess = max(0.0, p90_daily - daily_rate)
        scale = math.sqrt(max(1, lead_plus_review_days))
        buffer_qty = excess * scale
        if is_intermittent:
            # Ensure at least 1 typical non-zero order size buffer on lumpy items
            nz = uncensored_values[uncensored_values > 0]
            if len(nz) > 0:
                buffer_qty = max(buffer_qty, float(np.median(nz)))
        return round(max(0.0, buffer_qty), 2)

    # Low-history fallback: 35% of lead-time demand
    return round(daily_rate * lead_plus_review_days * 0.35, 2)


def _compute_trend(uncensored_values: np.ndarray) -> Tuple[str, float]:
    """Compares recent 7 uncensored days against prior 7 uncensored days."""
    if len(uncensored_values) < 10:
        return ("FLAT", 0.0)
    recent = float(np.mean(uncensored_values[-7:]))
    prior = float(np.mean(uncensored_values[-14:-7])) if len(uncensored_values) >= 14 else float(np.mean(uncensored_values[:-7]))
    if prior <= 1e-6:
        return ("UP", 100.0) if recent > 0 else ("FLAT", 0.0)
    pct = round(((recent - prior) / prior) * 100.0, 1)
    if pct >= 10.0:
        return ("UP", pct)
    if pct <= -10.0:
        return ("DOWN", pct)
    return ("FLAT", pct)


# ---------------------------------------------------------------------------
# Chronological Walk-Forward Tournament
# ---------------------------------------------------------------------------

def evaluate_models_v3(
    dates: List[date],
    values: np.ndarray,
    pattern: str,
    has_expiry: bool,
) -> Tuple[str, float, float, float, Optional[np.ndarray]]:
    """
    Routes intermittent/lumpy SKUs to SBA/TSB and smooth/erratic SKUs to a
    chronological holdout tournament (Ridge vs Damped Holt vs Seasonal Naive).
    Returns (best_model_name, best_daily_rate, mae, wape_percent, optional_30d_daily_preds).
    """
    n = len(values)
    if n < MIN_DAYS_FOR_ENSEMBLE:
        mean_v = float(np.mean(values)) if n > 0 else 0.0
        return ("Adaptive Velocity", mean_v, 0.0, 0.0, None)

    split_idx = max(10, int(n * 0.8))
    train_vals = values[:split_idx]
    test_vals = values[split_idx:]
    train_dates = dates[:split_idx]
    test_sum = float(np.sum(test_vals))

    def _metrics(preds: np.ndarray) -> Tuple[float, float]:
        mae = float(np.mean(np.abs(test_vals - preds)))
        wape = float((np.sum(np.abs(test_vals - preds)) / test_sum * 100.0) if test_sum > 0 else 0.0)
        return mae, wape

    candidates: List[Tuple[str, float, float, float, Optional[np.ndarray]]] = []

    if pattern in ("OCCASIONAL", "LUMPY"):
        # Intermittent / Lumpy route: compete TSB vs SBA
        tsb_train = forecast_tsb(train_vals)
        tsb_mae, tsb_wape = _metrics(np.full(len(test_vals), tsb_train))
        tsb_full = forecast_tsb(values)
        candidates.append(("TSB Intermittent Decay", tsb_full, tsb_mae, tsb_wape, None))

        sba_train = forecast_sba(train_vals)
        sba_mae, sba_wape = _metrics(np.full(len(test_vals), sba_train))
        sba_full = forecast_sba(values)
        # For perishable SKUs, strongly prefer TSB so fading demand decays cleanly
        sba_penalty = 5.0 if has_expiry else 0.0
        candidates.append(("Syntetos-Boylan (SBA)", sba_full, sba_mae, sba_wape + sba_penalty, None))
    else:
        # Smooth / Erratic route: compete Ridge, Damped Holt, Learned Day-of-Week
        # 1. Damped Holt
        holt_train = forecast_damped_holt(train_vals)
        holt_mae, holt_wape = _metrics(np.full(len(test_vals), holt_train))
        holt_full = forecast_damped_holt(values)
        candidates.append(("Damped Holt Smoothing", holt_full, holt_mae, holt_wape, None))

        # 2. Learned Day-of-Week Seasonal
        dow_mult = _compute_dow_multipliers(train_dates, train_vals)
        base_7 = float(np.mean(train_vals[-7:]))
        sn_test_preds = np.array([base_7 * dow_mult[d.weekday()] for d in dates[split_idx:]], dtype=float)
        sn_mae, sn_wape = _metrics(sn_test_preds)
        candidates.append(("Weekly Seasonal Pattern", float(np.mean(values[-7:])), sn_mae, sn_wape, None))

        # 3. scikit-learn Ridge Regression with lags + Indian calendar features
        ridge_val = _fit_and_predict_ridge(train_dates, train_vals, len(test_vals))
        if ridge_val is not None:
            r_test_preds, _ = ridge_val
            r_mae, r_wape = _metrics(r_test_preds)
            ridge_full = _fit_and_predict_ridge(dates, values, 30)
            if ridge_full is not None:
                r_30d, _ = ridge_full
                candidates.append(("Ridge ML (Calendar + Lags)", float(np.mean(r_30d[:7])), r_mae, r_wape, r_30d))

    candidates.sort(key=lambda x: (x[3], x[2]))
    return candidates[0]


# ---------------------------------------------------------------------------
# Database Fetchers (Backwards-Compatible Single + Fast 3-Query Batch)
# ---------------------------------------------------------------------------

def fetch_product_daily_sales(
    db: Session,
    business_id: int,
    product_id: int,
) -> pd.DataFrame:
    """
    Fetches real completed sales for a single product aggregated by calendar date,
    with continuous daily range up to today. Kept public for predictive_service.py.
    """
    rows = (
        db.query(
            func.date(Invoice.created_at).label("sale_date"),
            func.sum(InvoiceItem.quantity).label("units_sold"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .filter(
            Invoice.business_id == business_id,
            InvoiceItem.product_id == product_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
        )
        .group_by(func.date(Invoice.created_at))
        .order_by(func.date(Invoice.created_at))
        .all()
    )

    if not rows:
        return pd.DataFrame(columns=["date", "demand"])

    data = [{"date": pd.to_datetime(r.sale_date), "demand": float(r.units_sold or 0.0)} for r in rows]
    df = pd.DataFrame(data)
    min_date = df["date"].min()
    today_dt = pd.to_datetime(date.today())
    max_date = max(df["date"].max(), today_dt)
    full_idx = pd.date_range(min_date, max_date, freq="D")
    df = df.set_index("date").reindex(full_idx, fill_value=0.0).rename_axis("date").reset_index()
    return df


def _parse_date(val: Any) -> date:
    if isinstance(val, date) and not isinstance(val, datetime):
        return val
    if isinstance(val, datetime):
        return val.date()
    return datetime.strptime(str(val)[:10], "%Y-%m-%d").date()


def _fetch_stockout_dates_batch(
    db: Session,
    business_id: int,
    product_ids: Optional[List[int]] = None,
) -> Dict[int, Set[date]]:
    """
    Identifies calendar dates where a product's end-of-day stock balance hit <= 0
    so zero-sale days during empty-shelf periods are treated as censored, not zero demand.
    """
    q = db.query(
        StockMovement.product_id,
        func.date(StockMovement.created_at).label("mv_date"),
        func.min(StockMovement.balance_after).label("min_bal"),
    ).filter(StockMovement.business_id == business_id)

    if product_ids is not None:
        if not product_ids:
            return {}
        q = q.filter(StockMovement.product_id.in_(product_ids))

    rows = q.group_by(StockMovement.product_id, func.date(StockMovement.created_at)).all()
    out: Dict[int, Set[date]] = defaultdict(set)
    for r in rows:
        if r.min_bal is not None and float(r.min_bal) <= 0.0:
            out[int(r.product_id)].add(_parse_date(r.mv_date))
    return out


def _fetch_incoming_po_batch(
    db: Session,
    business_id: int,
    product_ids: Optional[List[int]] = None,
) -> Dict[int, float]:
    """Returns open incoming PO quantity per product (ORDERED / PARTIALLY_RECEIVED)."""
    q = (
        db.query(
            PurchaseOrderItem.product_id,
            func.sum(PurchaseOrderItem.quantity_ordered - PurchaseOrderItem.quantity_received).label("incoming"),
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.purchase_order_id)
        .filter(
            PurchaseOrder.business_id == business_id,
            PurchaseOrder.status.in_([POStatusEnum.ORDERED, POStatusEnum.PARTIALLY_RECEIVED]),
        )
    )
    if product_ids is not None:
        if not product_ids:
            return {}
        q = q.filter(PurchaseOrderItem.product_id.in_(product_ids))

    rows = q.group_by(PurchaseOrderItem.product_id).all()
    return {int(r.product_id): max(0.0, float(r.incoming or 0.0)) for r in rows}


def _fetch_nearest_expiry_batch(
    db: Session,
    business_id: int,
    product_ids: Optional[List[int]] = None,
) -> Dict[int, Tuple[date, float]]:
    """Returns (nearest_expiry_date, qty_in_that_batch) for active FEFO batches."""
    q = db.query(ProductBatch).filter(
        ProductBatch.business_id == business_id,
        ProductBatch.is_active == True,
        ProductBatch.quantity > 0,
        ProductBatch.expiry_date.isnot(None),
    )
    if product_ids is not None:
        if not product_ids:
            return {}
        q = q.filter(ProductBatch.product_id.in_(product_ids))

    batches = q.order_by(ProductBatch.expiry_date.asc()).all()
    result: Dict[int, Tuple[date, float]] = {}
    for b in batches:
        pid = int(b.product_id)
        if pid not in result:
            result[pid] = (b.expiry_date, float(b.quantity))
        elif b.expiry_date == result[pid][0]:
            result[pid] = (b.expiry_date, result[pid][1] + float(b.quantity))
    return result


def _build_series_with_censoring(
    sales_by_date: Dict[date, float],
    stockout_dates: Set[date],
    today: date,
) -> Tuple[List[date], np.ndarray, List[date], np.ndarray, int]:
    """
    Constructs continuous daily series from first sale to today, and returns both:
      - full (dates, values)
      - uncensored (dates, values) excluding zero-sale days where stock hit 0
      - censored_count
    """
    if not sales_by_date:
        return ([], np.array([], dtype=float), [], np.array([], dtype=float), 0)

    min_d = min(sales_by_date.keys())
    max_d = max(max(sales_by_date.keys()), today)
    total_days = (max_d - min_d).days + 1

    all_dates: List[date] = []
    all_vals: List[float] = []
    unc_dates: List[date] = []
    unc_vals: List[float] = []
    censored_count = 0

    for offset in range(total_days):
        d = min_d + timedelta(days=offset)
        qty = float(sales_by_date.get(d, 0.0))
        all_dates.append(d)
        all_vals.append(qty)
        # Mask days with zero recorded sales where stock was depleted
        if qty <= 0.0 and d in stockout_dates:
            censored_count += 1
        else:
            unc_dates.append(d)
            unc_vals.append(qty)

    # Guard: if every day was censored, fall back to full series
    if not unc_vals:
        return (
            all_dates,
            np.array(all_vals, dtype=float),
            all_dates,
            np.array(all_vals, dtype=float),
            0,
        )

    return (
        all_dates,
        np.array(all_vals, dtype=float),
        unc_dates,
        np.array(unc_vals, dtype=float),
        censored_count,
    )


def _build_daily_projections(
    daily_rate: float,
    std_dev: float,
    horizon_days: int,
    dow_multipliers: Dict[int, float],
    ridge_preds: Optional[np.ndarray] = None,
    today: Optional[date] = None,
) -> List[ForecastDailyPoint]:
    today = today or date.today()
    projections: List[ForecastDailyPoint] = []

    for i in range(1, horizon_days + 1):
        target_date = today + timedelta(days=i)
        dow = target_date.weekday()
        is_wknd = dow in (5, 6)
        fest_intensity, fest_name = get_festival_signal(target_date)
        payday = is_payday_window(target_date)

        event_tag: Optional[str] = None
        if fest_name:
            event_tag = fest_name
        elif payday and target_date.day <= 5:
            event_tag = "Month-start payday"

        if ridge_preds is not None and i <= len(ridge_preds):
            expected = round(max(0.0, float(ridge_preds[i - 1])), 2)
        else:
            mult = dow_multipliers.get(dow, 1.0)
            if fest_intensity > 0:
                mult *= 1.0 + 0.15 * fest_intensity
            elif payday:
                mult *= 1.06
            expected = round(max(0.0, daily_rate * mult), 2)

        margin = round(max(0.2, 1.28 * std_dev * math.sqrt(max(0.5, i / 7.0))), 2)
        projections.append(
            ForecastDailyPoint(
                day_offset=i,
                date=target_date.strftime("%Y-%m-%d"),
                day_name=target_date.strftime("%a"),
                projected_demand=expected,
                lower_bound=max(0.0, round(expected - margin, 2)),
                upper_bound=round(expected + margin, 2),
                is_weekend=is_wknd,
                event_tag=event_tag,
            )
        )
    return projections


# ---------------------------------------------------------------------------
# Core Per-Product Forecast Computation (Shared by Overview & Detail)
# ---------------------------------------------------------------------------

def _compute_product_forecast_core(
    product: Product,
    sales_by_date: Dict[date, float],
    stockout_dates: Set[date],
    incoming_po: float,
    expiry_info: Optional[Tuple[date, float]],
    category_median_velocity: float,
    horizon_days: int = 7,
    include_daily_projections: bool = False,
) -> Dict[str, Any]:
    today = date.today()
    unit = product.unit or "piece"
    current_stock = float(product.current_stock or 0.0)
    projected_stock = round(current_stock + incoming_po, 2)
    lead_time_days = int(product.supplier.lead_time_days) if product.supplier and product.supplier.lead_time_days else 3
    supplier_id = product.supplier_id
    supplier_name = product.supplier.name if product.supplier else None
    unit_cost = float(product.purchase_cost or 0.0)
    min_order_qty = float(product.min_order_qty or 0.0)

    nearest_expiry_days: Optional[int] = None
    expiry_risk_qty = 0.0
    if expiry_info is not None:
        exp_date, exp_qty = expiry_info
        nearest_expiry_days = (exp_date - today).days
        expiry_risk_qty = round(exp_qty, 2)

    all_dates, all_vals, unc_dates, unc_vals, censored_days = _build_series_with_censoring(
        sales_by_date, stockout_dates, today
    )
    n_days = len(all_vals)
    total_sold = float(np.sum(all_vals)) if n_days > 0 else 0.0
    overall_mean = float(np.mean(unc_vals)) if len(unc_vals) > 0 else 0.0

    # 1. Determine Demand Pattern (SBC) & Run Forecasting Engine
    mae: Optional[float] = None
    wape: Optional[float] = None
    ridge_30d: Optional[np.ndarray] = None
    dow_mult = _compute_dow_multipliers(unc_dates, unc_vals)
    pattern, pattern_label, adi, cv2 = classify_demand_sbc(unc_vals)
    trend_dir, trend_pct = _compute_trend(unc_vals)

    if n_days == 0 or total_sold <= 0.0:
        # Cold-start: borrow conservative category median if available
        if category_median_velocity > 0.05:
            daily_rate = round(category_median_velocity * 0.6, 2)
            status_code = "CATEGORY_POOLED"
            confidence = "BASELINE"
            reliability = "Learning"
            selected_model = "Category Cold-Start Prior"
            std_dev = max(0.3, daily_rate * 0.4)
        else:
            daily_rate = 0.0
            status_code = "NO_SALES_RECORDED"
            confidence = "INSUFFICIENT"
            reliability = "Learning"
            selected_model = "Awaiting First Sale"
            std_dev = 0.0
    elif len(unc_vals) < 7:
        daily_rate = max(0.05, overall_mean)
        status_code = "ADAPTIVE_VELOCITY"
        confidence = "BASELINE"
        reliability = "Learning"
        selected_model = "Adaptive Velocity"
        std_dev = float(np.std(unc_vals)) if len(unc_vals) > 1 and float(np.std(unc_vals)) > 0 else max(0.3, daily_rate * 0.3)
    elif len(unc_vals) < MIN_DAYS_FOR_ENSEMBLE:
        recent_7 = unc_vals[-7:]
        daily_rate = float(np.mean(recent_7))
        status_code = "ROLLING_TREND"
        confidence = "MEDIUM"
        reliability = "Medium"
        selected_model = "7-Day Rolling Trend"
        std_dev = float(np.std(recent_7)) if float(np.std(recent_7)) > 0 else max(0.3, daily_rate * 0.25)
    else:
        selected_model, daily_rate, mae_val, wape_val, ridge_30d = evaluate_models_v3(
            unc_dates, unc_vals, pattern, has_expiry=(nearest_expiry_days is not None)
        )
        mae = round(mae_val, 2)
        wape = round(wape_val, 1)
        if pattern in ("OCCASIONAL", "LUMPY"):
            status_code = "INTERMITTENT_TSB" if "TSB" in selected_model else "INTERMITTENT_SBA"
        else:
            status_code = "ACTIVE_ENSEMBLE"
        confidence = "HIGH" if (wape is not None and wape <= 35.0) else "MEDIUM"
        reliability = "High" if confidence == "HIGH" else "Medium"
        std_dev = float(np.std(unc_vals[-14:])) if len(unc_vals) >= 14 else max(0.3, daily_rate * 0.25)

    # 2. Multi-horizon forecasts (7d, 14d, 30d + requested horizon)
    proj_30 = _build_daily_projections(
        daily_rate=daily_rate,
        std_dev=std_dev,
        horizon_days=max(30, horizon_days),
        dow_multipliers=dow_mult,
        ridge_preds=ridge_30d,
        today=today,
    )
    forecast_7d = round(sum(p.projected_demand for p in proj_30[:7]), 1)
    forecast_14d = round(sum(p.projected_demand for p in proj_30[:14]), 1)
    forecast_30d = round(sum(p.projected_demand for p in proj_30[:30]), 1)
    forecast_h = round(sum(p.projected_demand for p in proj_30[:horizon_days]), 1)

    # 3. Inventory Decision Layer: Runway, Safety Stock, Suggested Order Qty, FEFO Guard
    effective_daily = daily_rate if daily_rate > 0 else 0.0
    days_left = round(projected_stock / effective_daily, 1) if effective_daily > 0 else (999.0 if projected_stock > 0 else 0.0)

    is_intermittent = pattern in ("OCCASIONAL", "LUMPY")
    review_period_days = 1
    lead_plus_review = lead_time_days + review_period_days
    safety_stock = _compute_quantile_safety_stock(unc_vals, effective_daily, lead_plus_review, is_intermittent)

    # Target stock covers lead time + 7-day replenishment cycle + safety buffer
    target_cover_days = max(7, lead_plus_review + 7)
    target_demand = sum(p.projected_demand for p in proj_30[: min(len(proj_30), target_cover_days)])
    raw_order_needed = max(0.0, (target_demand + safety_stock) - projected_stock)

    # Trigger reorder only when projected stock is below reorder point (lead_plus_review demand + safety_stock)
    lead_demand = sum(p.projected_demand for p in proj_30[: min(len(proj_30), lead_plus_review)])
    reorder_point = lead_demand + safety_stock

    # FEFO Expiry Guard: if existing batch will expire before it can sell at current pace, suppress reorder
    expiry_warning: Optional[str] = None
    if nearest_expiry_days is not None and current_stock > 0:
        if nearest_expiry_days <= 0:
            expiry_warning = f"Batch expired ({expiry_risk_qty:g} {unit}) — remove from shelf"
        elif effective_daily > 0 and days_left > nearest_expiry_days and nearest_expiry_days <= 30:
            unsold_at_expiry = max(0.0, round(expiry_risk_qty - effective_daily * nearest_expiry_days, 1))
            if unsold_at_expiry > 0:
                expiry_warning = f"{expiry_risk_qty:g} {unit} expires in {nearest_expiry_days}d (faster than sales pace)"
        elif effective_daily == 0 and nearest_expiry_days <= 30:
            expiry_warning = f"{expiry_risk_qty:g} {unit} expires in {nearest_expiry_days}d with no recent sales"

    if expiry_warning is not None:
        action_status = "EXPIRY_RISK"
        suggested_order_qty = 0.0
    elif status_code == "NO_SALES_RECORDED":
        action_status = "NO_DATA"
        suggested_order_qty = 0.0
    elif projected_stock <= reorder_point or days_left <= lead_plus_review:
        action_status = "ORDER_TODAY"
        suggested_order_qty = round_order_qty(raw_order_needed, unit, min_order_qty)
    elif days_left <= 14.0:
        action_status = "ORDER_SOON"
        suggested_order_qty = round_order_qty(raw_order_needed, unit, min_order_qty)
    else:
        action_status = "HEALTHY"
        suggested_order_qty = 0.0

    estimated_order_cost = round(suggested_order_qty * unit_cost, 2)

    # 4. Plain-Language Drivers & Shopkeeper Summary
    drivers: List[str] = [pattern_label]
    if trend_dir == "UP":
        drivers.append(f"Sales up {abs(trend_pct):.0f}% this week")
    elif trend_dir == "DOWN":
        drivers.append(f"Sales down {abs(trend_pct):.0f}% this week")

    fest_label = get_upcoming_festival_label(today, horizon_days=14)
    if fest_label:
        drivers.append(fest_label)
    elif is_payday_window(today + timedelta(days=2)):
        drivers.append("Month-start payday lift")

    if incoming_po > 0:
        drivers.append(f"+{incoming_po:g} {unit} incoming on PO")
    if censored_days > 0:
        drivers.append(f"{censored_days} empty-shelf day(s) corrected")
    if expiry_warning:
        drivers.append("FEFO expiry alert")

    # Single clear sentence for the shopkeeper
    if action_status == "EXPIRY_RISK":
        plain_summary = f"Hold off on ordering — {expiry_warning}. Consider a discount or clearance bundle."
    elif action_status == "NO_DATA":
        plain_summary = "No sales recorded yet. Record bills at POS to unlock automatic reorder advice."
    elif action_status == "ORDER_TODAY":
        plain_summary = (
            f"Sells ~{effective_daily:.1f} {unit}/day. With {projected_stock:g} {unit} available "
            f"(~{days_left:.0f}d left) and a {lead_time_days}d supplier lead time, order {suggested_order_qty:g} {unit} today."
        )
    elif action_status == "ORDER_SOON":
        plain_summary = (
            f"Sells ~{effective_daily:.1f} {unit}/day (~{days_left:.0f}d of stock left). "
            f"Plan to order {suggested_order_qty:g} {unit} this week."
        )
    else:
        runway_txt = "90+ days" if days_left >= 90 else f"~{days_left:.0f} days"
        plain_summary = f"Stock is healthy ({runway_txt} cover at ~{effective_daily:.1f} {unit}/day). No reorder needed."

    # Technical explanation (for judges / expandable drawer)
    if status_code == "NO_SALES_RECORDED":
        tech_explanation = f"No customer sales recorded yet for '{product.name}'. Record sales at the POS terminal to unlock automatic forecasting."
    elif status_code == "CATEGORY_POOLED":
        tech_explanation = (
            f"Cold-start category pooling applied ({category_median_velocity:.2f} {unit}/day category median scaled to "
            f"{effective_daily:.2f}/day prior until POS history accumulates)."
        )
    else:
        metrics_str = f"WAPE {wape:.1f}%, MAE {mae:.2f}" if (wape is not None and mae is not None) else f"{len(unc_vals)} active days"
        sbc_str = f"ADI={adi}, CV²={cv2} ({pattern_label})" if (adi is not None and cv2 is not None) else pattern_label
        tech_explanation = (
            f"Selected {selected_model} [{sbc_str}] via chronological validation ({metrics_str}). "
            f"Safety buffer={safety_stock:g} {unit}, lead+review={lead_plus_review}d, "
            f"censored stockout days excluded={censored_days}."
        )

    margin_h = round(max(0.2, 1.64 * std_dev * math.sqrt(horizon_days)), 2)
    lower_h = max(0.0, round(forecast_h - margin_h, 2))
    upper_h = round(forecast_h + margin_h, 2)

    return {
        "product_id": product.id,
        "product_name": product.name,
        "sku": product.sku,
        "category_name": product.category.name if product.category else "General",
        "unit": unit,
        "current_stock": current_stock,
        "incoming_po_stock": round(incoming_po, 2),
        "projected_stock": projected_stock,
        "status": status_code,
        "action_status": action_status,
        "demand_pattern": pattern,
        "pattern_label": pattern_label,
        "confidence_level": confidence,
        "reliability_label": reliability,
        "selected_model": selected_model,
        "daily_velocity": round(effective_daily, 2),
        "historical_daily_avg": round(overall_mean, 2),
        "days_of_sales_history": n_days,
        "forecast_7d": forecast_7d,
        "forecast_14d": forecast_14d,
        "forecast_30d": forecast_30d,
        "forecast_h": forecast_h,
        "lower_h": lower_h,
        "upper_h": upper_h,
        "stockout_risk_days": days_left,
        "suggested_order_qty": suggested_order_qty,
        "safety_stock": safety_stock,
        "estimated_order_cost": estimated_order_cost,
        "supplier_lead_time_days": lead_time_days,
        "supplier_id": supplier_id,
        "supplier_name": supplier_name,
        "nearest_expiry_days": nearest_expiry_days,
        "expiry_risk_qty": expiry_risk_qty,
        "expiry_warning": expiry_warning,
        "trend_direction": trend_dir,
        "trend_percent": trend_pct,
        "censored_stockout_days": censored_days,
        "adi": adi,
        "cv_squared": cv2,
        "mae": mae,
        "wape": wape,
        "drivers": drivers[:4],
        "plain_summary": plain_summary,
        "explanation": tech_explanation,
        "daily_projections": proj_30[:horizon_days] if include_daily_projections else [],
    }


# ---------------------------------------------------------------------------
# Public Service API
# ---------------------------------------------------------------------------

def generate_product_forecast(
    db: Session,
    business_id: int,
    product_id: int,
    horizon_days: int = 7,
) -> ForecastItemOut:
    product = (
        db.query(Product)
        .options(joinedload(Product.category), joinedload(Product.supplier))
        .filter(Product.id == product_id, Product.business_id == business_id)
        .first()
    )
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product {product_id} not found in this shop",
        )

    rows = (
        db.query(
            func.date(Invoice.created_at).label("sale_date"),
            func.sum(InvoiceItem.quantity).label("units_sold"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .filter(
            Invoice.business_id == business_id,
            InvoiceItem.product_id == product_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
        )
        .group_by(func.date(Invoice.created_at))
        .all()
    )
    sales_by_date = {_parse_date(r.sale_date): float(r.units_sold or 0.0) for r in rows}
    stockout_dates = _fetch_stockout_dates_batch(db, business_id, [product_id]).get(product_id, set())
    incoming_po = _fetch_incoming_po_batch(db, business_id, [product_id]).get(product_id, 0.0)
    expiry_info = _fetch_nearest_expiry_batch(db, business_id, [product_id]).get(product_id)

    res = _compute_product_forecast_core(
        product=product,
        sales_by_date=sales_by_date,
        stockout_dates=stockout_dates,
        incoming_po=incoming_po,
        expiry_info=expiry_info,
        category_median_velocity=0.0,
        horizon_days=horizon_days,
        include_daily_projections=True,
    )

    return ForecastItemOut(
        product_id=res["product_id"],
        product_name=res["product_name"],
        unit=res["unit"],
        current_stock=res["current_stock"],
        incoming_po_stock=res["incoming_po_stock"],
        projected_stock=res["projected_stock"],
        status=res["status"],
        action_status=res["action_status"],
        demand_pattern=res["demand_pattern"],
        pattern_label=res["pattern_label"],
        horizon_days=horizon_days,
        forecast_quantity=res["forecast_h"],
        lower_bound=res["lower_h"],
        upper_bound=res["upper_h"],
        historical_daily_avg=res["historical_daily_avg"],
        daily_run_rate=res["daily_velocity"],
        suggested_order_qty=res["suggested_order_qty"],
        safety_stock=res["safety_stock"],
        estimated_order_cost=res["estimated_order_cost"],
        supplier_lead_time_days=res["supplier_lead_time_days"],
        supplier_id=res["supplier_id"],
        supplier_name=res["supplier_name"],
        nearest_expiry_days=res["nearest_expiry_days"],
        expiry_risk_qty=res["expiry_risk_qty"],
        expiry_warning=res["expiry_warning"],
        trend_direction=res["trend_direction"],
        trend_percent=res["trend_percent"],
        reliability_label=res["reliability_label"],
        censored_stockout_days=res["censored_stockout_days"],
        adi=res["adi"],
        cv_squared=res["cv_squared"],
        selected_model=res["selected_model"],
        confidence_level=res["confidence_level"],
        mae=res["mae"],
        wape=res["wape"],
        model_version=MODEL_VERSION,
        trained_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        stockout_risk_days=res["stockout_risk_days"],
        drivers=res["drivers"],
        plain_summary=res["plain_summary"],
        explanation=res["explanation"],
        daily_projections=res["daily_projections"],
    )


def get_shop_forecast_overview(
    db: Session,
    business_id: int,
) -> List[ProductForecastReport]:
    """
    Fast batch overview: executes 5 compact SQL queries total regardless of SKU count
    (eliminating the old N+1 per-product query loop).
    Sorted by operational urgency: ORDER_TODAY -> EXPIRY_RISK -> ORDER_SOON -> HEALTHY -> NO_DATA.
    """
    products = (
        db.query(Product)
        .options(joinedload(Product.category), joinedload(Product.supplier))
        .filter(Product.business_id == business_id, Product.is_archived == False)
        .order_by(Product.name)
        .all()
    )
    if not products:
        return []

    product_ids = [p.id for p in products]

    # Batch query 1: daily sales across all active SKUs
    sale_rows = (
        db.query(
            InvoiceItem.product_id,
            func.date(Invoice.created_at).label("sale_date"),
            func.sum(InvoiceItem.quantity).label("units_sold"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .filter(
            Invoice.business_id == business_id,
            InvoiceItem.product_id.in_(product_ids),
            Invoice.status == InvoiceStatusEnum.COMPLETED,
        )
        .group_by(InvoiceItem.product_id, func.date(Invoice.created_at))
        .all()
    )
    sales_map: Dict[int, Dict[date, float]] = defaultdict(dict)
    for r in sale_rows:
        sales_map[int(r.product_id)][_parse_date(r.sale_date)] = float(r.units_sold or 0.0)

    # Batch queries 2-4: stockout dates, open incoming POs, nearest FEFO batch expiry
    stockout_map = _fetch_stockout_dates_batch(db, business_id, product_ids)
    incoming_map = _fetch_incoming_po_batch(db, business_id, product_ids)
    expiry_map = _fetch_nearest_expiry_batch(db, business_id, product_ids)

    # Compute category median velocities for cold-start hierarchical pooling
    today = date.today()
    cat_velocities: Dict[int, List[float]] = defaultdict(list)
    for p in products:
        sdict = sales_map.get(p.id, {})
        if sdict and p.category_id:
            span = max(1, (max(max(sdict.keys()), today) - min(sdict.keys())).days + 1)
            vel = sum(sdict.values()) / span
            if vel > 0:
                cat_velocities[int(p.category_id)].append(vel)

    cat_median_map: Dict[int, float] = {
        cid: float(np.median(vals)) for cid, vals in cat_velocities.items() if vals
    }

    reports: List[ProductForecastReport] = []
    for p in products:
        cat_med = cat_median_map.get(int(p.category_id), 0.0) if p.category_id else 0.0
        res = _compute_product_forecast_core(
            product=p,
            sales_by_date=sales_map.get(p.id, {}),
            stockout_dates=stockout_map.get(p.id, set()),
            incoming_po=incoming_map.get(p.id, 0.0),
            expiry_info=expiry_map.get(p.id),
            category_median_velocity=cat_med,
            horizon_days=7,
            include_daily_projections=False,
        )

        metrics_obj = None
        if res["mae"] is not None and res["wape"] is not None:
            metrics_obj = ModelEvaluationMetrics(
                model_name=res["selected_model"],
                mae=res["mae"],
                wape=res["wape"],
                training_days_count=int(res["days_of_sales_history"] * 0.8),
                test_days_count=max(1, int(res["days_of_sales_history"] * 0.2)),
                baseline_comparison="Chronological walk-forward tournament",
            )

        reports.append(
            ProductForecastReport(
                product_id=res["product_id"],
                product_name=res["product_name"],
                sku=res["sku"],
                category_name=res["category_name"],
                unit=res["unit"],
                current_stock=res["current_stock"],
                incoming_po_stock=res["incoming_po_stock"],
                projected_stock=res["projected_stock"],
                status=res["status"],
                action_status=res["action_status"],
                demand_pattern=res["demand_pattern"],
                pattern_label=res["pattern_label"],
                confidence_level=res["confidence_level"],
                reliability_label=res["reliability_label"],
                model_name=res["selected_model"],
                daily_velocity=res["daily_velocity"],
                days_of_sales_history=res["days_of_sales_history"],
                required_history_days=MIN_DAYS_FOR_ENSEMBLE,
                forecast_7d=res["forecast_7d"],
                forecast_14d=res["forecast_14d"],
                forecast_30d=res["forecast_30d"],
                stockout_risk_days=res["stockout_risk_days"],
                suggested_order_qty=res["suggested_order_qty"],
                estimated_order_cost=res["estimated_order_cost"],
                supplier_lead_time_days=res["supplier_lead_time_days"],
                supplier_id=res["supplier_id"],
                supplier_name=res["supplier_name"],
                nearest_expiry_days=res["nearest_expiry_days"],
                expiry_risk_qty=res["expiry_risk_qty"],
                expiry_warning=res["expiry_warning"],
                trend_direction=res["trend_direction"],
                trend_percent=res["trend_percent"],
                censored_stockout_days=res["censored_stockout_days"],
                adi=res["adi"],
                cv_squared=res["cv_squared"],
                drivers=res["drivers"],
                plain_summary=res["plain_summary"],
                model_metrics=metrics_obj,
                explanation=res["explanation"],
            )
        )

    # Operational priority sort so "Order Today" and "Expiry Risk" items surface at the top
    priority = {
        "ORDER_TODAY": 0,
        "EXPIRY_RISK": 1,
        "ORDER_SOON": 2,
        "HEALTHY": 3,
        "NO_DATA": 4,
    }
    reports.sort(key=lambda r: (priority.get(r.action_status, 9), r.stockout_risk_days or 999.0, r.product_name.lower()))
    return reports
