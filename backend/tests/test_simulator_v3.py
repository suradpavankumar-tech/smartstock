import numpy as np
from fastapi.testclient import TestClient

from app.services.simulator_service import (
    compute_break_even_lift_pct,
    compute_log_log_volume_multiplier,
    infer_category_elasticity,
    simulate_sku_monte_carlo,
)


def test_category_elasticity_and_cannibalization_haircut():
    assert infer_category_elasticity("Staples", "Tata Salt 1kg") == -0.55
    assert infer_category_elasticity("Snacks & Beverages", "Potato Chips") == -1.45
    assert infer_category_elasticity("Household", "Detergent") == -0.95

    # 10% discount on elastic snack (-1.45): raw lift = (0.9^-1.45 - 1) = +16.5%
    # After 33% cannibalization haircut -> ~+11.1%
    mult = compute_log_log_volume_multiplier(-10.0, -1.45)
    assert 1.09 <= mult <= 1.13


def test_break_even_volume_lift_kirana_thin_margin():
    # 12% margin, 5% discount -> 0.05 / (0.12 - 0.05) = +71.4% required volume lift
    assert compute_break_even_lift_pct(0.12, 5.0) == 71.4
    # 12% margin, 15% discount -> impossible to break even (999.0 sentinel)
    assert compute_break_even_lift_pct(0.12, 15.0) == 999.0
    # Price increase has no break-even discount threshold
    assert compute_break_even_lift_pct(0.12, 0.0) is None


def test_monte_carlo_stockout_cap_and_percentile_ordering():
    rng = np.random.default_rng(42)
    # High demand (10/day over 7d = 70 units) but only 20 units in stock with 7d lead time
    res = simulate_sku_monte_carlo(
        daily_mean=10.0,
        daily_cv=0.30,
        available_stock=20.0,
        horizon_days=7,
        effective_lead_time=7,
        unit_price=100.0,
        unit_cost=80.0,
        nearest_expiry_days=None,
        expiring_qty=0.0,
        trials=500,
        rng=rng,
    )
    # Realized sales MUST be capped at available_stock (20)
    assert float(np.max(res["sold"])) <= 20.0001
    assert res["stockout_prob"] > 0.9
    p10, p50, p90 = np.percentile(res["profit"], [10, 50, 90])
    assert p10 <= p50 <= p90


def test_unified_simulator_endpoint_end_to_end(client: TestClient):
    reg = client.post("/api/v1/auth/register", json={
        "email": "sim_v3_test@smartstock.in",
        "password": "Password123!",
        "full_name": "Sim V3 Tester",
        "business_name": "Sim V3 Kirana",
        "city": "Davangere",
    })
    assert reg.status_code == 200, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['access_token']}"}

    # Add a thin-margin staple product
    p_resp = client.post("/api/v1/products/", headers=headers, json={
        "name": "Aashirvaad Atta 5kg",
        "purchase_cost": 220.0,
        "selling_price": 250.0,  # 12% margin
        "initial_stock": 8.0,
    })
    assert p_resp.status_code == 200, p_resp.text

    # Run 10% discount + 30% demand surge + 15d Khata delay
    sim_resp = client.post("/api/v1/simulator/run", headers=headers, json={
        "preset_id": "discount_10",
        "horizon_days": 30,
        "demand_change_percent": 30.0,
        "price_change_percent": -10.0,
        "supplier_delay_days": 3,
        "khata_delay_days": 15,
        "trials": 500,
    })
    assert sim_resp.status_code == 200, sim_resp.text
    data = sim_resp.json()
    assert data["verdict"] in ("SAFE", "CAREFUL", "RISKY")
    assert data["profit"]["p10_worst"] <= data["profit"]["p50_expected"] <= data["profit"]["p90_best"]
    assert data["break_even_warning"] is not None  # 10% off on 12% margin triggers warning
    assert data["diagnostics"]["monte_carlo_trials"] == 500
    assert data["total_products_simulated"] >= 1
