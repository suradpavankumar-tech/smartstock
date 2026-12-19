from datetime import date, timedelta
import numpy as np

from app.services.forecast_calendar import (
    get_festival_signal,
    get_upcoming_festival_label,
    is_payday_window,
)
from app.services.ml_forecasting_service import (
    _build_series_with_censoring,
    classify_demand_sbc,
    evaluate_models_v3,
    forecast_damped_holt,
    forecast_sba,
    forecast_tsb,
    round_order_qty,
)


def test_sbc_classification_thresholds():
    # Daily staple: continuous, low variance -> ADI=1.0, CV2<0.49
    smooth = np.array([10, 11, 10, 9, 10, 11, 10, 10, 9, 11, 10, 10], dtype=float)
    pat, label, adi, cv2 = classify_demand_sbc(smooth)
    assert pat == "DAILY_STAPLE"
    assert label == "Daily Staple"
    assert adi == 1.0
    assert cv2 is not None and cv2 < 0.49

    # Intermittent: lots of zeros, steady non-zero size -> ADI>=1.32, CV2<0.49
    intermittent = np.array([0, 0, 5, 0, 0, 0, 5, 0, 0, 6, 0, 0, 5, 0], dtype=float)
    pat2, _, adi2, cv2_2 = classify_demand_sbc(intermittent)
    assert pat2 == "OCCASIONAL"
    assert adi2 is not None and adi2 >= 1.32
    assert cv2_2 is not None and cv2_2 < 0.49

    # Lumpy: lots of zeros + huge spikes -> ADI>=1.32, CV2>=0.49
    lumpy = np.array([0, 0, 1, 0, 0, 25, 0, 0, 1, 0, 0, 30, 0, 0], dtype=float)
    pat3, _, adi3, cv2_3 = classify_demand_sbc(lumpy)
    assert pat3 == "LUMPY"
    assert adi3 is not None and adi3 >= 1.32
    assert cv2_3 is not None and cv2_3 >= 0.49


def test_tsb_decays_when_product_stops_selling_unlike_sba():
    # Active sales followed by 20 zero-sale days (fading/obsolete item)
    fading = np.array([10, 0, 8, 0, 12, 0, 9] + [0] * 20, dtype=float)
    sba_rate = forecast_sba(fading, alpha=0.15)
    tsb_rate = forecast_tsb(fading, alpha=0.15, beta=0.15)
    assert sba_rate > 1.0  # SBA stays stuck on last non-zero rate
    assert tsb_rate < sba_rate * 0.25  # TSB decays cleanly toward zero


def test_stockout_censoring_masks_empty_shelf_zeros():
    start = date(2026, 11, 1)
    sales_by_date = {start + timedelta(days=i): 10.0 for i in range(10)}
    # Days 10, 11, 12 had 0 sales because stock was 0
    stockout_dates = {start + timedelta(days=10), start + timedelta(days=11), start + timedelta(days=12)}
    today = start + timedelta(days=12)

    all_dates, all_vals, unc_dates, unc_vals, censored = _build_series_with_censoring(
        sales_by_date, stockout_dates, today
    )
    assert len(all_vals) == 13
    assert censored == 3
    assert len(unc_vals) == 10
    assert float(np.mean(unc_vals)) == 10.0  # Uncorrupted by stockouts
    assert float(np.mean(all_vals)) < 8.0  # Naive mean would have dropped


def test_fractional_uom_rounding_preserves_loose_kirana_units():
    # Loose weight/volume preserves 0.25/0.5 steps (avoids Odoo #263663 whole-unit over-rounding)
    assert round_order_qty(1.1, "kg") == 1.25
    assert round_order_qty(2.2, "kg") == 2.5
    assert round_order_qty(3.1, "L") == 3.5
    # Discrete units round up to whole integers and respect min_order_qty
    assert round_order_qty(2.2, "piece") == 3.0
    assert round_order_qty(2.2, "packet", min_order_qty=6) == 6.0
    assert round_order_qty(0.0, "piece", min_order_qty=6) == 0.0


def test_indian_calendar_signals_and_ridge_tournament():
    assert is_payday_window(date(2026, 11, 2)) is True
    assert is_payday_window(date(2026, 11, 18)) is False

    # 3 days before Diwali 2026 (Nov 8)
    intensity, name = get_festival_signal(date(2026, 11, 5))
    assert intensity > 0.5
    assert name == "Diwali"
    assert get_upcoming_festival_label(date(2026, 11, 1), horizon_days=10) == "Diwali in 7d"

    # Run v3 walk-forward tournament on 28 days of smooth seasonal demand
    start = date(2026, 10, 15)
    dates = [start + timedelta(days=i) for i in range(28)]
    vals = np.array([12.0 if d.weekday() in (5, 6) else 8.0 for d in dates], dtype=float)
    best_name, daily_rate, mae, wape, _ = evaluate_models_v3(dates, vals, "DAILY_STAPLE", has_expiry=False)
    assert best_name in ("Ridge ML (Calendar + Lags)", "Damped Holt Smoothing", "Weekly Seasonal Pattern")
    assert 6.0 <= daily_rate <= 14.0
    assert wape < 25.0
    assert forecast_damped_holt(vals) > 0.0
