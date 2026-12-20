"""
SmartStock Business What-If Simulator v3.0 ("Simple Outside, Hard-Working Inside")

Combines:
  - Unified 500-trial vectorized NumPy Monte Carlo engine (<50 ms on Vercel)
  - Category-aware log-log price elasticity (Andreyeva et al. 2010 / Bijmolt et al. 2005)
    with 33% within-category promo cannibalization haircut (van Heerde et al. 2003)
    and break-even discount lift check d / (m - d)
  - Stockout-capped revenue (actual_sold = min(available_stock, trial_demand))
    and FEFO batch expiry spoilage modeling
  - Live Working Capital & Khata Cash Conversion Cycle (CCC = DIO + DSO - DPO)
    stress test using real Customer Khata receivables, Expense fixed costs,
    and Supplier credit terms
  - Natural-frequency risk framing ("X out of 10 months") + Safe/Careful/Risky verdict

Legacy functions (simulate_supplier_delay, simulate_demand_shock, simulate_price_elasticity)
remain intact for AI Agent read_tools.py and existing tests.
"""
from __future__ import annotations

import hashlib
import math
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from app.utils_time import utc_now
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from app.models.customer import Customer
from app.models.expense import Expense
from app.models.invoice import Invoice, InvoiceItem, InvoiceStatusEnum
from app.models.product import Product, ProductBatch
from app.models.purchase import POStatusEnum, PurchaseOrder, PurchaseOrderItem
from app.schemas.simulator import (
    CashFlowStressResult,
    ProfitBand,
    SimulatedProductImpact,
    TechnicalSimulationDiagnostics,
    UnifiedSimulationRequest,
    UnifiedSimulationResult,
)

ENGINE_VERSION = "smartstock-sim-v3.0-mc500"
CANNIBALIZATION_HAIRCUT = 0.33  # van Heerde et al. (2003), JMR

# Empirical category-level price elasticity priors (Andreyeva et al. 2010 + Indian Kirana staples)
INELASTIC_STAPLE_KEYWORDS = (
    "staple", "grain", "rice", "atta", "flour", "wheat", "salt", "sugar",
    "oil", "ghee", "dal", "pulse", "egg", "milk", "dairy", "bread", "grocery", "essential",
)
ELASTIC_DISCRETIONARY_KEYWORDS = (
    "snack", "biscuit", "chocolate", "sweet", "candy", "beverage", "drink",
    "juice", "soda", "chips", "namkeen", "cosmetic", "personal", "ice cream", "bakery",
)


# ---------------------------------------------------------------------------
# Pure Mathematical Helpers (Testable Independently)
# ---------------------------------------------------------------------------

def infer_category_elasticity(category_name: Optional[str], product_name: str = "") -> float:
    """
    Assigns realistic empirical price elasticity by category so shopkeepers
    never have to guess an economics coefficient:
      - Essentials / staples (milk, rice, atta, oil, salt): -0.55 (inelastic)
      - Discretionary (snacks, drinks, chocolates, cosmetics): -1.45 (elastic)
      - General FMCG / household: -0.95
    """
    text = f"{category_name or ''} {product_name or ''}".lower()
    if any(k in text for k in INELASTIC_STAPLE_KEYWORDS):
        return -0.55
    if any(k in text for k in ELASTIC_DISCRETIONARY_KEYWORDS):
        return -1.45
    return -0.95


def compute_log_log_volume_multiplier(price_change_percent: float, elasticity: float) -> float:
    """
    Log-log constant-elasticity demand response: Q_new / Q_0 = (P_new / P_0)^e.
    On discounts (price_change_percent < 0), applies a 33% within-category
    cannibalization haircut to the incremental lift so promo profits aren't inflated.
    """
    price_ratio = max(0.25, 1.0 + (price_change_percent / 100.0))
    raw_mult = float(price_ratio ** elasticity)
    if price_change_percent < 0 and raw_mult > 1.0:
        net_lift = (raw_mult - 1.0) * (1.0 - CANNIBALIZATION_HAIRCUT)
        return round(min(3.0, 1.0 + net_lift), 4)
    return round(float(np.clip(raw_mult, 0.2, 3.0)), 4)


def compute_break_even_lift_pct(gross_margin_fraction: float, discount_percent: float) -> Optional[float]:
    """
    Exact break-even volume lift % needed to maintain rupee gross profit under a discount:
        lift = d / (m - d)
    Returns None if not a discount (discount_percent <= 0).
    Returns 999.0 if discount >= gross margin (impossible to break even on unit profit).
    """
    if discount_percent <= 0:
        return None
    d = discount_percent / 100.0
    m = gross_margin_fraction
    if m <= d:
        return 999.0
    return round((d / (m - d)) * 100.0, 1)


def simulate_sku_monte_carlo(
    daily_mean: float,
    daily_cv: float,
    available_stock: float,
    horizon_days: int,
    effective_lead_time: int,
    unit_price: float,
    unit_cost: float,
    nearest_expiry_days: Optional[int],
    expiring_qty: float,
    trials: int,
    rng: np.random.Generator,
) -> Dict[str, Any]:
    """
    Vectorized NumPy Monte Carlo simulation for one SKU over `horizon_days`:
      - Draws stochastic horizon demand (Gamma/Poisson-like right-skewed via Gamma)
      - Draws stochastic lead-time disruption jitter
      - Caps realized sales at available stock (stockout truncation -> avoids Flaw of Averages)
      - Computes perishable spoilage loss if an active batch expires before selling
    Returns per-trial profit, revenue, stockout, and spoilage arrays of shape (trials,).
    """
    mean_total = max(0.0, daily_mean * horizon_days)
    if mean_total <= 1e-6:
        zeros = np.zeros(trials, dtype=float)
        spoilage_u = expiring_qty if (nearest_expiry_days is not None and nearest_expiry_days <= horizon_days) else 0.0
        spoilage_arr = np.full(trials, spoilage_u, dtype=float)
        return {
            "demand": zeros,
            "sold": zeros,
            "shortfall": zeros,
            "spoilage": spoilage_arr,
            "revenue": zeros,
            "profit": -spoilage_arr * unit_cost,
            "stockout_prob": 0.0,
        }

    # Right-skewed positive demand distribution (Gamma parameterized by mean & CV)
    cv = float(np.clip(daily_cv, 0.15, 0.75))
    # Horizon CV shrinks with sqrt(horizon_days) but retains macro uncertainty floor 0.14
    horizon_cv = max(0.14, cv / math.sqrt(max(1.0, horizon_days / 4.0)))
    shape = 1.0 / (horizon_cv ** 2)
    scale = mean_total / shape
    trial_demand = rng.gamma(shape=shape, scale=scale, size=trials)

    # Effective replenishment capacity over horizon:
    # Store can replenish once per (effective_lead_time + 3) days after initial stock,
    # EXCEPT during the initial lead-time window where only `available_stock` can serve demand.
    lead_fraction = min(1.0, max(0.0, effective_lead_time / max(1.0, float(horizon_days))))
    lead_demand = trial_demand * lead_fraction
    lead_shortfall = np.maximum(0.0, lead_demand - available_stock)

    # Post-lead-time replenishment covers remaining horizon up to normal restock capacity
    post_lead_demand = trial_demand - lead_demand
    total_sold = np.minimum(available_stock, lead_demand) + post_lead_demand
    # Also cap total sold if no replenishment happens within horizon (horizon <= lead_time)
    if horizon_days <= effective_lead_time:
        total_sold = np.minimum(available_stock, trial_demand)
        lead_shortfall = np.maximum(0.0, trial_demand - available_stock)

    # Perishable FEFO batch spoilage check within horizon
    if nearest_expiry_days is not None and expiring_qty > 0 and nearest_expiry_days <= horizon_days:
        exp_frac = max(0.0, nearest_expiry_days / max(1.0, float(horizon_days)))
        sold_before_expiry = total_sold * exp_frac
        spoilage_units = np.maximum(0.0, expiring_qty - sold_before_expiry)
    else:
        spoilage_units = np.zeros(trials, dtype=float)

    unit_margin = unit_price - unit_cost
    revenue = total_sold * unit_price
    profit = (total_sold * unit_margin) - (spoilage_units * unit_cost)
    stockout_prob = float(np.mean(lead_shortfall > 0.05))

    return {
        "demand": trial_demand,
        "sold": total_sold,
        "shortfall": lead_shortfall,
        "spoilage": spoilage_units,
        "revenue": revenue,
        "profit": profit,
        "stockout_prob": stockout_prob,
    }


# ---------------------------------------------------------------------------
# Unified v3.0 Scenario Simulator
# ---------------------------------------------------------------------------

def run_unified_simulation(
    db: Session,
    business_id: int,
    req: UnifiedSimulationRequest,
) -> UnifiedSimulationResult:
    t0 = time.perf_counter()

    # 1. Fetch active products + category + supplier
    q = (
        db.query(Product)
        .options(joinedload(Product.category), joinedload(Product.supplier))
        .filter(Product.business_id == business_id, Product.is_archived == False)
    )
    if req.product_id is not None:
        q = q.filter(Product.id == req.product_id)
    products = q.order_by(Product.name).all()

    if req.category_name and req.category_name != "ALL":
        products = [
            p for p in products
            if (p.category.name if p.category else "General") == req.category_name
        ]

    if not products:
        return UnifiedSimulationResult(
            preset_id=req.preset_id,
            verdict="CAREFUL",
            verdict_title="No active products to simulate",
            verdict_summary="Add products and record sales at POS to run realistic What-If scenarios.",
            action_tips=["Record a few POS sales so SmartStock can calibrate your real daily demand."],
            assumptions_note="No matching products found in your active catalogue.",
            profit=ProfitBand(
                baseline=0.0, p10_worst=0.0, p50_expected=0.0, p90_best=0.0,
                delta_expected=0.0, delta_percent=0.0,
            ),
            revenue_baseline=0.0,
            revenue_expected=0.0,
            revenue_delta=0.0,
            lost_sales_from_stockouts=0.0,
            spoilage_loss=0.0,
            stockout_items_count=0,
            stockout_out_of_10=0,
            total_products_simulated=0,
            cash_flow=CashFlowStressResult(
                upfront_cash_needed=0.0,
                khata_receivables_locked=0.0,
                estimated_monthly_fixed_costs=0.0,
                baseline_ccc_days=0.0,
                simulated_ccc_days=0.0,
                net_cash_p10=0.0,
                net_cash_p50=0.0,
                cash_tight_out_of_10=0,
                cash_status="SAFE",
                cash_note="No cash outflows simulated.",
            ),
            impacted_products=[],
            diagnostics=TechnicalSimulationDiagnostics(
                engine_version=ENGINE_VERSION,
                monte_carlo_trials=req.trials,
                horizon_days=req.horizon_days,
                avg_elasticity_applied=-0.95,
                cannibalization_haircut_pct=round(CANNIBALIZATION_HAIRCUT * 100, 1),
                break_even_volume_lift_pct=None,
                expected_volume_lift_pct=0.0,
                deterministic_vs_mc_gap=0.0,
                runtime_ms=round((time.perf_counter() - t0) * 1000.0, 2),
            ),
        )

    product_ids = [p.id for p in products]
    sales_rate_map = get_active_sales_velocity(db, business_id)

    # Batch fetch incoming PO stock
    po_rows = (
        db.query(
            PurchaseOrderItem.product_id,
            func.sum(PurchaseOrderItem.quantity_ordered - PurchaseOrderItem.quantity_received).label("incoming"),
        )
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.purchase_order_id)
        .filter(
            PurchaseOrder.business_id == business_id,
            PurchaseOrderItem.product_id.in_(product_ids),
            PurchaseOrder.status.in_([POStatusEnum.ORDERED, POStatusEnum.PARTIALLY_RECEIVED]),
        )
        .group_by(PurchaseOrderItem.product_id)
        .all()
    )
    incoming_map = {int(r.product_id): max(0.0, float(r.incoming or 0.0)) for r in po_rows}

    # Batch fetch nearest FEFO batch expiry
    today = date.today()
    batches = (
        db.query(ProductBatch)
        .filter(
            ProductBatch.business_id == business_id,
            ProductBatch.product_id.in_(product_ids),
            ProductBatch.is_active == True,
            ProductBatch.quantity > 0,
            ProductBatch.expiry_date.isnot(None),
        )
        .order_by(ProductBatch.expiry_date.asc())
        .all()
    )
    expiry_map: Dict[int, Tuple[int, float]] = {}
    for b in batches:
        pid = int(b.product_id)
        days_exp = (b.expiry_date - today).days
        if pid not in expiry_map:
            expiry_map[pid] = (days_exp, float(b.quantity))
        elif days_exp == expiry_map[pid][0]:
            expiry_map[pid] = (days_exp, expiry_map[pid][1] + float(b.quantity))

    # Live Working Capital inputs: Khata receivables + recent 30d expenses
    khata_total = float(
        db.query(func.coalesce(func.sum(Customer.outstanding_balance), 0))
        .filter(Customer.business_id == business_id, Customer.outstanding_balance > 0)
        .scalar()
        or 0.0
    )
    thirty_days_ago_d = today - timedelta(days=30)
    monthly_expenses = float(
        db.query(func.coalesce(func.sum(Expense.amount), 0))
        .filter(Expense.business_id == business_id, Expense.expense_date >= thirty_days_ago_d)
        .scalar()
        or 0.0
    )

    # Deterministic seed from scenario inputs for crisp, non-jittery UI updates
    seed_key = (
        f"{business_id}:{req.horizon_days}:{req.demand_change_percent}:"
        f"{req.price_change_percent}:{req.supplier_delay_days}:{req.khata_delay_days}:"
        f"{req.category_name}:{req.product_id}"
    )
    seed_int = int(hashlib.sha256(seed_key.encode()).hexdigest()[:8], 16)
    rng = np.random.default_rng(seed_int)

    trials = req.trials
    horizon = req.horizon_days
    demand_shock_mult = max(0.1, 1.0 + (req.demand_change_percent / 100.0))

    total_base_profit_arr = np.zeros(trials, dtype=float)
    total_sim_profit_arr = np.zeros(trials, dtype=float)
    total_base_rev_arr = np.zeros(trials, dtype=float)
    total_sim_rev_arr = np.zeros(trials, dtype=float)
    total_lost_rev_arr = np.zeros(trials, dtype=float)
    total_spoilage_loss_arr = np.zeros(trials, dtype=float)
    any_stockout_trial = np.zeros(trials, dtype=bool)

    deterministic_sim_profit = 0.0
    total_upfront_cash_needed = 0.0
    total_inventory_value = 0.0
    total_daily_cogs = 0.0
    total_daily_rev = 0.0
    supplier_terms_list: List[int] = []
    elasticities_used: List[float] = []
    weighted_margin_num = 0.0
    weighted_margin_den = 0.0
    stockout_items_count = 0

    impacted_products: List[SimulatedProductImpact] = []

    for p in products:
        cat_name = p.category.name if p.category else "General"
        base_daily = sales_rate_map.get(p.id, 0.0)
        # Only fall back gently when store has zero sales for this item yet
        if base_daily <= 0.0 and p.current_stock > 0:
            base_daily = round(min(1.0, max(0.15, p.current_stock * 0.02)), 2)

        unit_price = float(p.selling_price or 0.0)
        unit_cost = float(p.purchase_cost or 0.0)
        sim_price = round(max(0.01, unit_price * (1.0 + req.price_change_percent / 100.0)), 2)
        current_stock = float(p.current_stock or 0.0)
        incoming_po = incoming_map.get(p.id, 0.0)
        available_stock = current_stock + incoming_po
        normal_lead = int(p.supplier.lead_time_days) if (p.supplier and p.supplier.lead_time_days) else 3
        sim_lead = normal_lead + req.supplier_delay_days
        if p.supplier and p.supplier.payment_terms_days:
            supplier_terms_list.append(int(p.supplier.payment_terms_days))

        elasticity = infer_category_elasticity(cat_name, p.name)
        elasticities_used.append(elasticity)
        price_vol_mult = compute_log_log_volume_multiplier(req.price_change_percent, elasticity)
        sim_daily = base_daily * demand_shock_mult * price_vol_mult

        exp_info = expiry_map.get(p.id)
        nearest_exp_days = exp_info[0] if exp_info else None
        expiring_qty = exp_info[1] if exp_info else 0.0

        # Common Random Numbers (CRN): identical per-SKU random stream for baseline vs scenario
        # so zero-shock inputs yield exact ₹0 delta and shocked deltas have minimal MC noise.
        sku_seed = int(hashlib.sha256(f"{seed_key}:{p.id}".encode()).hexdigest()[:8], 16)
        has_demand_or_price_shock = (
            abs(req.demand_change_percent) > 1e-9 or abs(req.price_change_percent) > 1e-9
        )
        sim_cv = 0.34 if has_demand_or_price_shock else 0.30

        # Baseline Monte Carlo
        base_mc = simulate_sku_monte_carlo(
            daily_mean=base_daily,
            daily_cv=0.30,
            available_stock=available_stock,
            horizon_days=horizon,
            effective_lead_time=normal_lead,
            unit_price=unit_price,
            unit_cost=unit_cost,
            nearest_expiry_days=nearest_exp_days,
            expiring_qty=expiring_qty,
            trials=trials,
            rng=np.random.default_rng(sku_seed),
        )

        # Scenario Monte Carlo
        sim_mc = simulate_sku_monte_carlo(
            daily_mean=sim_daily,
            daily_cv=sim_cv,
            available_stock=available_stock,
            horizon_days=horizon,
            effective_lead_time=sim_lead,
            unit_price=sim_price,
            unit_cost=unit_cost,
            nearest_expiry_days=nearest_exp_days,
            expiring_qty=expiring_qty,
            trials=trials,
            rng=np.random.default_rng(sku_seed),
        )

        total_base_profit_arr += base_mc["profit"]
        total_sim_profit_arr += sim_mc["profit"]
        total_base_rev_arr += base_mc["revenue"]
        total_sim_rev_arr += sim_mc["revenue"]
        total_lost_rev_arr += sim_mc["shortfall"] * sim_price
        total_spoilage_loss_arr += sim_mc["spoilage"] * unit_cost
        any_stockout_trial |= (sim_mc["shortfall"] > 0.05)

        # Naive deterministic profit (for Flaw-of-Averages comparison in diagnostics)
        deterministic_sim_profit += (sim_daily * horizon) * (sim_price - unit_cost)

        # Working capital tracking
        total_inventory_value += current_stock * unit_cost
        total_daily_cogs += sim_daily * unit_cost
        total_daily_rev += sim_daily * sim_price
        if unit_price > 0 and base_daily > 0:
            weighted_margin_num += (unit_price - unit_cost) * base_daily
            weighted_margin_den += unit_price * base_daily

        exp_demand_p50 = float(np.median(sim_mc["demand"]))
        capped_sales_p50 = float(np.median(sim_mc["sold"]))
        shortfall_p50 = float(np.median(sim_mc["shortfall"]))
        spoilage_p50 = float(np.median(sim_mc["spoilage"]))
        profit_delta_p50 = float(np.median(sim_mc["profit"] - base_mc["profit"]))
        so_out_of_10 = int(round(sim_mc["stockout_prob"] * 10))

        # Extra stock needed to safely survive lead time + 7d buffer
        target_stock = sim_daily * (sim_lead + 7)
        reorder_qty = max(0.0, target_stock - available_stock)
        if reorder_qty > 0 and p.min_order_qty and reorder_qty < p.min_order_qty:
            reorder_qty = float(p.min_order_qty)
        capital_needed = round(reorder_qty * unit_cost, 2) if so_out_of_10 >= 3 else 0.0
        total_upfront_cash_needed += capital_needed

        if spoilage_p50 > 0.5:
            item_status = "EXPIRY_RISK"
        elif so_out_of_10 >= 6 or shortfall_p50 > 0.5:
            item_status = "CRITICAL"
            stockout_items_count += 1
        elif so_out_of_10 >= 3:
            item_status = "WARNING"
            stockout_items_count += 1
        else:
            item_status = "SAFE"

        impacted_products.append(
            SimulatedProductImpact(
                product_id=p.id,
                product_name=p.name,
                category_name=cat_name,
                unit=p.unit or "piece",
                current_stock=round(current_stock, 2),
                incoming_po_stock=round(incoming_po, 2),
                expected_demand=round(exp_demand_p50, 1),
                capped_sales=round(capped_sales_p50, 1),
                stockout_shortfall=round(shortfall_p50, 1),
                spoilage_units=round(spoilage_p50, 1),
                stockout_out_of_10=so_out_of_10,
                profit_delta_p50=round(profit_delta_p50, 2),
                reorder_qty_needed=round(reorder_qty, 1),
                capital_needed=capital_needed,
                elasticity_used=elasticity,
                status=item_status,
            )
        )

    # Sort impacted products: CRITICAL -> EXPIRY_RISK -> WARNING -> SAFE, then biggest impact
    rank_map = {"CRITICAL": 0, "EXPIRY_RISK": 1, "WARNING": 2, "SAFE": 3}
    impacted_products.sort(key=lambda x: (rank_map.get(x.status, 9), -x.capital_needed, x.profit_delta_p50))

    # 2. Aggregate Monte Carlo Profit & Revenue Bands
    base_profit_p50 = float(np.median(total_base_profit_arr))
    sim_profit_p10, sim_profit_p50, sim_profit_p90 = [
        float(v) for v in np.percentile(total_sim_profit_arr, [10, 50, 90])
    ]
    profit_delta_p50 = sim_profit_p50 - base_profit_p50
    profit_delta_pct = (profit_delta_p50 / abs(base_profit_p50) * 100.0) if abs(base_profit_p50) > 1e-6 else 0.0

    base_rev_p50 = float(np.median(total_base_rev_arr))
    sim_rev_p50 = float(np.median(total_sim_rev_arr))
    lost_sales_p50 = float(np.median(total_lost_rev_arr))
    spoilage_loss_p50 = float(np.median(total_spoilage_loss_arr))
    overall_stockout_out_of_10 = int(round(float(np.mean(any_stockout_trial)) * 10))

    # 3. Working Capital & Khata Cash-Flow Stress Test
    dio = (total_inventory_value / total_daily_cogs) if total_daily_cogs > 1e-6 else 15.0
    base_dso = (khata_total / total_daily_rev) if total_daily_rev > 1e-6 else 7.0
    sim_dso = base_dso + req.khata_delay_days
    dpo = float(np.mean(supplier_terms_list)) if supplier_terms_list else 10.0

    baseline_ccc = round(max(0.0, dio + base_dso - dpo), 1)
    simulated_ccc = round(max(0.0, dio + sim_dso - dpo), 1)

    # Extra cash locked in delayed Khata + upfront reorder cash + prorated fixed expenses
    horizon_fixed_costs = monthly_expenses * (horizon / 30.0)
    extra_khata_lock = total_daily_rev * req.khata_delay_days * 0.35  # assume ~35% sales on Khata
    net_cash_arr = total_sim_profit_arr - total_upfront_cash_needed - extra_khata_lock - horizon_fixed_costs
    net_cash_p10, net_cash_p50 = [float(v) for v in np.percentile(net_cash_arr, [10, 50])]
    cash_tight_out_of_10 = int(round(float(np.mean(net_cash_arr < 0)) * 10))

    if cash_tight_out_of_10 >= 6 or net_cash_p50 < 0:
        cash_status = "CRUNCH"
        cash_note = (
            f"Cash runs tight in {cash_tight_out_of_10} out of 10 runs — upfront restocking "
            f"(₹{total_upfront_cash_needed:,.0f}) and Khata credit tie up cash faster than it comes back."
        )
    elif cash_tight_out_of_10 >= 3 or total_upfront_cash_needed > max(5000.0, base_profit_p50 * 0.6):
        cash_status = "TIGHT"
        cash_note = (
            f"Keep ~₹{total_upfront_cash_needed:,.0f} ready for restocking; cash gets tight in "
            f"{cash_tight_out_of_10} out of 10 runs."
        )
    else:
        cash_status = "SAFE"
        cash_note = "Cash register comfortably covers restocking and monthly shop expenses."

    # 4. Break-Even Discount Check (Andreyeva / Nagle formula)
    avg_margin = (weighted_margin_num / weighted_margin_den) if weighted_margin_den > 0 else 0.15
    discount_pct = abs(req.price_change_percent) if req.price_change_percent < 0 else 0.0
    break_even_lift = compute_break_even_lift_pct(avg_margin, discount_pct)
    avg_elasticity = round(float(np.mean(elasticities_used)), 2) if elasticities_used else -0.95
    expected_vol_lift_pct = round(
        (demand_shock_mult * compute_log_log_volume_multiplier(req.price_change_percent, avg_elasticity) - 1.0) * 100.0,
        1,
    )

    break_even_warning: Optional[str] = None
    if discount_pct > 0 and break_even_lift is not None:
        if break_even_lift >= 999.0:
            break_even_warning = (
                f"A {discount_pct:g}% discount is larger than your ~{avg_margin*100:.0f}% average margin — "
                f"you will lose money on every unit sold."
            )
        elif expected_vol_lift_pct < break_even_lift:
            break_even_warning = (
                f"At ~{avg_margin*100:.0f}% margin, a {discount_pct:g}% discount needs +{break_even_lift:.0f}% extra sales "
                f"just to break even, but realistic lift is only ~{expected_vol_lift_pct:+.0f}% (after brand switching)."
            )

    # 5. Traffic-Light Verdict & Plain-English Action Tips
    if cash_status == "CRUNCH" or profit_delta_p50 < -max(500.0, abs(base_profit_p50) * 0.12) or (break_even_warning and profit_delta_p50 < 0):
        verdict = "RISKY"
        verdict_title = "High Risk — Adjust Before Trying This"
    elif stockout_items_count > 0 or cash_status == "TIGHT" or spoilage_loss_p50 > 500.0:
        verdict = "CAREFUL"
        verdict_title = "Proceed Carefully — Prepare Stock & Cash First"
    else:
        verdict = "SAFE"
        verdict_title = "Looks Safe — Healthy Profit & Stock Buffer"

    action_tips: List[str] = []
    if stockout_items_count > 0:
        action_tips.append(
            f"Order early for {stockout_items_count} at-risk item(s) (~₹{total_upfront_cash_needed:,.0f}) to protect ₹{lost_sales_p50:,.0f} in sales."
        )
    if break_even_warning:
        action_tips.append("Run discounts only on high-margin snacks/extras — avoid discounting thin-margin daily staples.")
    if req.khata_delay_days > 0 or cash_status in ("TIGHT", "CRUNCH"):
        action_tips.append("Send WhatsApp Khata reminders before placing big supplier POs so cash stays positive.")
    if spoilage_loss_p50 > 100.0:
        action_tips.append(f"Clear near-expiry batches early to avoid ~₹{spoilage_loss_p50:,.0f} in spoilage loss.")
    if not action_tips:
        action_tips.append("Your current stock and cash buffer can absorb this scenario smoothly.")

    verdict_summary = (
        f"Over the next {horizon} days, expected profit changes by ₹{profit_delta_p50:+,.0f} "
        f"(realistic range: ₹{sim_profit_p10:,.0f} worst-case to ₹{sim_profit_p90:,.0f} best-case). "
        f"{stockout_items_count} item(s) risk running out of stock."
    )

    assumptions_note = (
        f"Simulated across {trials} randomized runs using your real POS sales, FEFO batches, "
        f"₹{khata_total:,.0f} open Khata, and ~{dpo:.0f}-day supplier credit terms."
    )

    runtime_ms = round((time.perf_counter() - t0) * 1000.0, 2)

    return UnifiedSimulationResult(
        preset_id=req.preset_id,
        verdict=verdict,
        verdict_title=verdict_title,
        verdict_summary=verdict_summary,
        action_tips=action_tips[:3],
        assumptions_note=assumptions_note,
        break_even_warning=break_even_warning,
        profit=ProfitBand(
            baseline=round(base_profit_p50, 2),
            p10_worst=round(sim_profit_p10, 2),
            p50_expected=round(sim_profit_p50, 2),
            p90_best=round(sim_profit_p90, 2),
            delta_expected=round(profit_delta_p50, 2),
            delta_percent=round(profit_delta_pct, 1),
        ),
        revenue_baseline=round(base_rev_p50, 2),
        revenue_expected=round(sim_rev_p50, 2),
        revenue_delta=round(sim_rev_p50 - base_rev_p50, 2),
        lost_sales_from_stockouts=round(lost_sales_p50, 2),
        spoilage_loss=round(spoilage_loss_p50, 2),
        stockout_items_count=stockout_items_count,
        stockout_out_of_10=overall_stockout_out_of_10,
        total_products_simulated=len(products),
        cash_flow=CashFlowStressResult(
            upfront_cash_needed=round(total_upfront_cash_needed, 2),
            khata_receivables_locked=round(khata_total, 2),
            estimated_monthly_fixed_costs=round(monthly_expenses, 2),
            baseline_ccc_days=baseline_ccc,
            simulated_ccc_days=simulated_ccc,
            net_cash_p10=round(net_cash_p10, 2),
            net_cash_p50=round(net_cash_p50, 2),
            cash_tight_out_of_10=cash_tight_out_of_10,
            cash_status=cash_status,
            cash_note=cash_note,
        ),
        impacted_products=impacted_products,
        diagnostics=TechnicalSimulationDiagnostics(
            engine_version=ENGINE_VERSION,
            monte_carlo_trials=trials,
            horizon_days=horizon,
            avg_elasticity_applied=avg_elasticity,
            cannibalization_haircut_pct=round(CANNIBALIZATION_HAIRCUT * 100, 1),
            break_even_volume_lift_pct=break_even_lift,
            expected_volume_lift_pct=expected_vol_lift_pct,
            deterministic_vs_mc_gap=round(deterministic_sim_profit - sim_profit_p50, 2),
            runtime_ms=runtime_ms,
        ),
    )


# ---------------------------------------------------------------------------
# Legacy Helpers & Endpoints (Preserved for AI Agent read_tools.py & Tests)
# ---------------------------------------------------------------------------

def get_active_sales_velocity(db: Session, business_id: int) -> Dict[int, float]:
    """
    Computes daily unit velocity per product.
    Adjusts window to actual store active history days rather than always dividing by 30.
    """
    earliest_inv = db.query(func.min(Invoice.created_at)).filter(
        Invoice.business_id == business_id,
        Invoice.status == InvoiceStatusEnum.COMPLETED,
    ).scalar()

    if earliest_inv:
        days_active = max(1, (utc_now() - earliest_inv).days + 1)
        divisor = min(30.0, float(days_active))
    else:
        divisor = 30.0

    thirty_days_ago = utc_now() - timedelta(days=30)
    sales = (
        db.query(
            InvoiceItem.product_id,
            func.sum(InvoiceItem.quantity).label("units_sold"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .filter(
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
            Invoice.created_at >= thirty_days_ago,
        )
        .group_by(InvoiceItem.product_id)
        .all()
    )

    sales_rate_map: Dict[int, float] = {}
    for row in sales:
        sales_rate_map[row.product_id] = float(row.units_sold or 0.0) / divisor
    return sales_rate_map


def simulate_supplier_delay(
    db: Session,
    business_id: int,
    delay_days: int = 5,
) -> Dict[str, Any]:
    products = db.query(Product).filter(
        Product.business_id == business_id,
        Product.is_archived == False,
    ).all()
    sales_rate_map = get_active_sales_velocity(db, business_id)

    evaluated_products = []
    stockout_products_count = 0
    total_potential_lost_revenue = 0.0

    for p in products:
        daily_burn = sales_rate_map.get(p.id, 0.0)
        is_baseline_estimate = False
        if daily_burn <= 0:
            daily_burn = max(0.8, round(p.current_stock * 0.05, 2))
            is_baseline_estimate = True

        normal_lead_time = p.supplier.lead_time_days if (p.supplier and p.supplier.lead_time_days) else 3
        delayed_lead_time = normal_lead_time + delay_days
        demand_during_delayed_gap = daily_burn * delayed_lead_time
        runway_days = round(p.current_stock / daily_burn, 1) if daily_burn > 0 else 0.0

        if p.current_stock < demand_during_delayed_gap:
            units_short = demand_during_delayed_gap - p.current_stock
            lost_rev = round(units_short * p.selling_price, 2)
            risk_level = "CRITICAL"
            status_label = f"Stocks out in {runway_days}d (Deficit: {units_short:.1f} {p.unit})"
            stockout_products_count += 1
            total_potential_lost_revenue += lost_rev
        elif runway_days <= (delayed_lead_time * 1.5):
            units_short = 0.0
            lost_rev = 0.0
            risk_level = "WARNING"
            status_label = f"Buffer depleted to {runway_days}d runway"
        else:
            units_short = 0.0
            lost_rev = 0.0
            risk_level = "SAFE"
            status_label = f"Healthy buffer ({runway_days}d runway)"

        evaluated_products.append({
            "product_id": p.id,
            "product_name": p.name,
            "unit": p.unit,
            "current_stock": p.current_stock,
            "daily_burn_rate": round(daily_burn, 2),
            "avg_daily_demand": round(daily_burn, 2),
            "normal_lead_time_days": normal_lead_time,
            "simulated_lead_time_days": delayed_lead_time,
            "days_until_stockout": runway_days,
            "buffer_days": runway_days,
            "projected_units_short": round(units_short, 1),
            "potential_lost_revenue": lost_rev,
            "lost_revenue": lost_rev,
            "risk_level": risk_level,
            "status_label": status_label,
            "is_baseline_estimate": is_baseline_estimate,
        })

    severity_rank = {"CRITICAL": 0, "WARNING": 1, "SAFE": 2}
    evaluated_products.sort(key=lambda x: (severity_rank[x["risk_level"]], x["buffer_days"]))

    recommendation = (
        f"Under a +{delay_days} day supplier delay, {stockout_products_count} product line(s) face stockout with ₹{total_potential_lost_revenue:,.2f} in forfeited sales. "
        f"Place replenishment purchase orders {delay_days} days in advance for critical SKUs."
        if stockout_products_count > 0
        else f"All active product inventories possess sufficient safety buffers to absorb a +{delay_days} day distributor shipment delay without customer stockouts."
    )

    return {
        "scenario_type": "SUPPLIER_DELIVERY_DELAY",
        "assumptions": f"Simulating a +{delay_days} day delivery disruption across suppliers.",
        "simulated_delay_days": delay_days,
        "impacted_products_count": stockout_products_count,
        "stockout_products_count": stockout_products_count,
        "total_potential_lost_revenue": round(total_potential_lost_revenue, 2),
        "estimated_lost_revenue": round(total_potential_lost_revenue, 2),
        "impacted_products": evaluated_products,
        "vulnerable_products": evaluated_products,
        "recommendation": recommendation,
    }


def simulate_demand_shock(
    db: Session,
    business_id: int,
    demand_change_percent: float = 20.0,
) -> Dict[str, Any]:
    products = db.query(Product).filter(
        Product.business_id == business_id,
        Product.is_archived == False,
    ).all()
    sales_rate_map = get_active_sales_velocity(db, business_id)

    multiplier = max(0.1, 1.0 + (demand_change_percent / 100.0))
    evaluated_lines = []
    total_capital_needed_for_reorder = 0.0
    projected_additional_profit = 0.0
    critical_count = 0

    for p in products:
        daily_burn = sales_rate_map.get(p.id, 0.0)
        is_baseline_estimate = False
        if daily_burn <= 0:
            daily_burn = max(0.8, round(p.current_stock * 0.05, 2))
            is_baseline_estimate = True

        simulated_daily_burn = round(daily_burn * multiplier, 2)
        normal_runway = round(p.current_stock / daily_burn, 1) if daily_burn > 0 else 999.0
        simulated_runway = round(p.current_stock / simulated_daily_burn, 1) if simulated_daily_burn > 0 else 999.0
        lead_time = p.supplier.lead_time_days if (p.supplier and p.supplier.lead_time_days) else 3
        unit_margin = max(0.0, p.selling_price - p.purchase_cost)

        monthly_delta_units = (simulated_daily_burn - daily_burn) * 30.0
        projected_additional_profit += monthly_delta_units * unit_margin

        if simulated_runway <= (lead_time * 2.0):
            needed_units = max(p.min_order_qty, (simulated_daily_burn * lead_time * 2.0) - p.current_stock)
            cost = round(needed_units * p.purchase_cost, 2)
            total_capital_needed_for_reorder += cost
            urgency = "CRITICAL" if simulated_runway <= lead_time else "HIGH"
            critical_count += 1
        else:
            needed_units = 0.0
            cost = 0.0
            urgency = "NORMAL"

        evaluated_lines.append({
            "product_id": p.id,
            "product_name": p.name,
            "unit": p.unit,
            "current_stock": p.current_stock,
            "normal_daily_burn": round(daily_burn, 2),
            "simulated_daily_burn": round(simulated_daily_burn, 2),
            "normal_runway_days": normal_runway,
            "simulated_runway_days": simulated_runway,
            "emergency_order_units": round(needed_units, 1),
            "capital_required": cost,
            "urgency": urgency,
            "is_baseline_estimate": is_baseline_estimate,
        })

    urgency_rank = {"CRITICAL": 0, "HIGH": 1, "NORMAL": 2}
    evaluated_lines.sort(key=lambda x: (urgency_rank[x["urgency"]], x["simulated_runway_days"]))
    acceleration_text = f"{demand_change_percent:+.0f}% {'acceleration' if demand_change_percent >= 0 else 'slowdown'}"

    summary = (
        f"Under a {demand_change_percent:+.1f}% demand surge, {critical_count} product line(s) will exhaust inventory within supplier lead times. "
        f"An estimated ₹{total_capital_needed_for_reorder:,.2f} in procurement funds is needed to prevent shelf stockouts, "
        f"generating a projected monthly gross profit impact of {projected_additional_profit:+,.2f}."
    )

    return {
        "scenario_type": "DEMAND_SHOCK_SIMULATION",
        "assumptions": f"Simulating a {demand_change_percent:+.1f}% shift in retail sales demand.",
        "demand_change_percent": demand_change_percent,
        "critical_lines_count": critical_count,
        "total_capital_needed_for_reorder": round(total_capital_needed_for_reorder, 2),
        "additional_capital_required": round(total_capital_needed_for_reorder, 2),
        "projected_additional_profit": round(projected_additional_profit, 2),
        "depletion_acceleration": acceleration_text,
        "critical_lines": evaluated_lines,
        "summary": summary,
    }


def simulate_price_elasticity(
    db: Session,
    business_id: int,
    product_id: Optional[int] = None,
    price_change_percent: float = 5.0,
    elasticity: float = -1.2,
) -> Dict[str, Any]:
    query = db.query(Product).filter(
        Product.business_id == business_id,
        Product.is_archived == False,
    )
    if product_id:
        query = query.filter(Product.id == product_id)

    products = query.all()
    if product_id is not None and not products:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Product {product_id} not found in this shop",
        )

    sales_rate_map = get_active_sales_velocity(db, business_id)
    quantity_multiplier = compute_log_log_volume_multiplier(price_change_percent, elasticity)

    results = []
    total_baseline_revenue = 0.0
    total_simulated_revenue = 0.0
    total_baseline_profit = 0.0
    total_simulated_profit = 0.0

    for p in products:
        daily_units = sales_rate_map.get(p.id, 0.0)
        if daily_units <= 0:
            daily_units = max(0.8, round(p.current_stock * 0.05, 2))

        base_monthly_units = daily_units * 30.0
        sim_monthly_units = base_monthly_units * quantity_multiplier

        base_price = p.selling_price
        sim_price = round(base_price * (1.0 + (price_change_percent / 100.0)), 2)
        cost_price = p.purchase_cost

        base_unit_margin = base_price - cost_price
        sim_unit_margin = sim_price - cost_price
        base_margin_pct = (base_unit_margin / base_price * 100.0) if base_price > 0 else 0.0
        sim_margin_pct = (sim_unit_margin / sim_price * 100.0) if sim_price > 0 else 0.0

        base_rev = base_monthly_units * base_price
        sim_rev = sim_monthly_units * sim_price
        base_profit = base_monthly_units * base_unit_margin
        sim_profit = sim_monthly_units * sim_unit_margin

        total_baseline_revenue += base_rev
        total_simulated_revenue += sim_rev
        total_baseline_profit += base_profit
        total_simulated_profit += sim_profit

        results.append({
            "product_id": p.id,
            "product_name": p.name,
            "unit": p.unit,
            "base_selling_price": base_price,
            "simulated_selling_price": sim_price,
            "purchase_cost": cost_price,
            "base_unit_margin": round(base_unit_margin, 2),
            "simulated_unit_margin": round(sim_unit_margin, 2),
            "base_margin_percent": round(base_margin_pct, 1),
            "simulated_margin_percent": round(sim_margin_pct, 1),
            "base_monthly_units": round(base_monthly_units, 1),
            "simulated_monthly_units": round(sim_monthly_units, 1),
            "monthly_revenue_delta": round(sim_rev - base_rev, 2),
            "monthly_profit_delta": round(sim_profit - base_profit, 2),
        })

    net_monthly_profit_delta = total_simulated_profit - total_baseline_profit
    net_monthly_revenue_delta = total_simulated_revenue - total_baseline_revenue

    if net_monthly_profit_delta > 0:
        recommendation = (
            f"A {price_change_percent:+.1f}% price adjustment is projected to EXPAND monthly gross profit by ₹{net_monthly_profit_delta:,.2f} "
            f"({(net_monthly_profit_delta / total_baseline_profit * 100.0 if total_baseline_profit else 0):+.1f}%)."
        )
    else:
        recommendation = (
            f"A {price_change_percent:+.1f}% price adjustment is projected to REDUCE monthly gross profit by ₹{abs(net_monthly_profit_delta):,.2f}."
        )

    return {
        "scenario_type": "PRICE_ELASTICITY_SIMULATION",
        "price_change_percent": price_change_percent,
        "elasticity_coefficient": elasticity,
        "total_baseline_monthly_revenue": round(total_baseline_revenue, 2),
        "total_simulated_monthly_revenue": round(total_simulated_revenue, 2),
        "monthly_revenue_delta": round(net_monthly_revenue_delta, 2),
        "total_baseline_monthly_profit": round(total_baseline_profit, 2),
        "total_simulated_monthly_profit": round(total_simulated_profit, 2),
        "monthly_profit_delta": round(net_monthly_profit_delta, 2),
        "products_simulated_count": len(results),
        "product_results": results,
        "recommendation": recommendation,
    }
