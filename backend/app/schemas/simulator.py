from typing import List, Optional
from pydantic import BaseModel, Field


class UnifiedSimulationRequest(BaseModel):
    preset_id: Optional[str] = None
    horizon_days: int = Field(default=30, ge=7, le=90)
    demand_change_percent: float = Field(default=0.0, ge=-80.0, le=200.0)
    price_change_percent: float = Field(default=0.0, ge=-40.0, le=50.0)
    supplier_delay_days: int = Field(default=0, ge=0, le=30)
    khata_delay_days: int = Field(default=0, ge=0, le=60)
    category_name: Optional[str] = None
    product_id: Optional[int] = None
    trials: int = Field(default=500, ge=100, le=1000)


class ProfitBand(BaseModel):
    baseline: float
    p10_worst: float
    p50_expected: float
    p90_best: float
    delta_expected: float
    delta_percent: float


class CashFlowStressResult(BaseModel):
    upfront_cash_needed: float
    khata_receivables_locked: float
    estimated_monthly_fixed_costs: float
    baseline_ccc_days: float
    simulated_ccc_days: float
    net_cash_p10: float
    net_cash_p50: float
    cash_tight_out_of_10: int
    cash_status: str  # SAFE, TIGHT, CRUNCH
    cash_note: str


class SimulatedProductImpact(BaseModel):
    product_id: int
    product_name: str
    category_name: str
    unit: str
    current_stock: float
    incoming_po_stock: float
    expected_demand: float
    capped_sales: float
    stockout_shortfall: float
    spoilage_units: float
    stockout_out_of_10: int
    profit_delta_p50: float
    reorder_qty_needed: float
    capital_needed: float
    elasticity_used: float
    status: str  # CRITICAL, WARNING, SAFE, EXPIRY_RISK


class TechnicalSimulationDiagnostics(BaseModel):
    engine_version: str
    monte_carlo_trials: int
    horizon_days: int
    avg_elasticity_applied: float
    cannibalization_haircut_pct: float
    break_even_volume_lift_pct: Optional[float] = None
    expected_volume_lift_pct: float
    deterministic_vs_mc_gap: float
    runtime_ms: float


class UnifiedSimulationResult(BaseModel):
    preset_id: Optional[str] = None
    verdict: str  # SAFE, CAREFUL, RISKY
    verdict_title: str
    verdict_summary: str
    action_tips: List[str] = Field(default_factory=list)
    assumptions_note: str
    break_even_warning: Optional[str] = None
    profit: ProfitBand
    revenue_baseline: float
    revenue_expected: float
    revenue_delta: float
    lost_sales_from_stockouts: float
    spoilage_loss: float
    stockout_items_count: int
    stockout_out_of_10: int
    total_products_simulated: int
    cash_flow: CashFlowStressResult
    impacted_products: List[SimulatedProductImpact] = Field(default_factory=list)
    diagnostics: TechnicalSimulationDiagnostics
