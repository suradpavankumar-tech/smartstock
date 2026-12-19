from pydantic import BaseModel, Field
from typing import Optional, List


class ModelEvaluationMetrics(BaseModel):
    model_name: str
    mae: float
    wape: float
    training_days_count: int
    test_days_count: int
    baseline_comparison: str


class ForecastDailyPoint(BaseModel):
    day_offset: int
    date: str
    day_name: str
    projected_demand: float
    lower_bound: float
    upper_bound: float
    is_weekend: bool = False
    event_tag: Optional[str] = None


class ForecastItemOut(BaseModel):
    product_id: int
    product_name: str
    unit: str = "units"
    current_stock: float = 0.0
    incoming_po_stock: float = 0.0
    projected_stock: float = 0.0
    status: str  # ACTIVE_ENSEMBLE, ROLLING_TREND, ADAPTIVE_VELOCITY, INTERMITTENT_TSB, INTERMITTENT_SBA, CATEGORY_POOLED, NO_SALES_RECORDED
    action_status: str = "HEALTHY"  # ORDER_TODAY, ORDER_SOON, HEALTHY, EXPIRY_RISK, NO_DATA
    demand_pattern: str = "NEW"  # DAILY_STAPLE, ERRATIC, OCCASIONAL, LUMPY, NEW
    pattern_label: str = "New Item"
    horizon_days: int
    forecast_quantity: float
    lower_bound: float
    upper_bound: float
    historical_daily_avg: float
    daily_run_rate: float
    suggested_order_qty: float = 0.0
    safety_stock: float = 0.0
    estimated_order_cost: float = 0.0
    supplier_lead_time_days: int = 3
    supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    nearest_expiry_days: Optional[int] = None
    expiry_risk_qty: float = 0.0
    expiry_warning: Optional[str] = None
    trend_direction: str = "FLAT"  # UP, DOWN, FLAT
    trend_percent: float = 0.0
    reliability_label: str = "Learning"  # High, Medium, Learning
    censored_stockout_days: int = 0
    adi: Optional[float] = None
    cv_squared: Optional[float] = None
    selected_model: str
    confidence_level: str  # HIGH, MEDIUM, BASELINE, INSUFFICIENT
    mae: Optional[float] = None
    wape: Optional[float] = None
    model_version: str
    trained_at: Optional[str] = None
    stockout_risk_days: Optional[float] = None
    drivers: List[str] = Field(default_factory=list)
    plain_summary: str = ""
    explanation: str
    daily_projections: List[ForecastDailyPoint] = Field(default_factory=list)


class ProductForecastReport(BaseModel):
    product_id: int
    product_name: str
    sku: Optional[str] = None
    category_name: Optional[str] = None
    unit: str = "units"
    current_stock: float
    incoming_po_stock: float = 0.0
    projected_stock: float = 0.0
    status: str
    action_status: str = "HEALTHY"  # ORDER_TODAY, ORDER_SOON, HEALTHY, EXPIRY_RISK, NO_DATA
    demand_pattern: str = "NEW"  # DAILY_STAPLE, ERRATIC, OCCASIONAL, LUMPY, NEW
    pattern_label: str = "New Item"
    confidence_level: str = "BASELINE"
    reliability_label: str = "Learning"
    model_name: str = "Adaptive Velocity"
    daily_velocity: float = 0.0
    days_of_sales_history: int
    required_history_days: int = 14
    forecast_7d: Optional[float] = None
    forecast_14d: Optional[float] = None
    forecast_30d: Optional[float] = None
    stockout_risk_days: Optional[float] = None
    suggested_order_qty: float = 0.0
    estimated_order_cost: float = 0.0
    supplier_lead_time_days: int = 3
    supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    nearest_expiry_days: Optional[int] = None
    expiry_risk_qty: float = 0.0
    expiry_warning: Optional[str] = None
    trend_direction: str = "FLAT"
    trend_percent: float = 0.0
    censored_stockout_days: int = 0
    adi: Optional[float] = None
    cv_squared: Optional[float] = None
    drivers: List[str] = Field(default_factory=list)
    plain_summary: str = ""
    model_metrics: Optional[ModelEvaluationMetrics] = None
    explanation: str


class ReorderRecommendationOut(BaseModel):
    product_id: int
    product_name: str
    sku: Optional[str] = None
    current_stock: float
    incoming_po_stock: float
    effective_stock: float  # current_stock + incoming_po_stock
    avg_daily_demand: float
    supplier_lead_time_days: int
    lead_time_demand: float  # avg_daily_demand * lead_time_days
    safety_stock: float
    reorder_point: float  # lead_time_demand + safety_stock
    recommended_order_qty: float
    min_order_qty: float
    unit: str
    unit_cost: float
    estimated_cost: float
    supplier_id: Optional[int] = None
    supplier_name: Optional[str] = None
    urgency_level: str  # CRITICAL, HIGH, MEDIUM, LOW, HEALTHY
    stockout_risk_days: Optional[float] = None
    needs_reorder: bool = True
    reason: str
    is_forecast_backed: bool
