from pydantic import BaseModel
from typing import Optional, List
from datetime import date

class FinancialSummaryOut(BaseModel):
    start_date: date
    end_date: date
    gross_sales: float
    discounts: float
    returns: float
    net_sales: float
    cost_of_goods_sold: float
    gross_profit: float
    gross_margin_percent: float
    operating_expenses: float
    operating_profit: float
    total_invoices_count: int
    average_order_value: float
    inventory_valuation: float  # current inventory worth (units * WAC)
    total_stock_units: float
    low_stock_products_count: int

class DailySalesPoint(BaseModel):
    date: str
    sales: float
    cost: float
    profit: float
    invoices: int

class ProductPerformancePoint(BaseModel):
    product_id: int
    product_name: str
    category_name: Optional[str] = None
    units_sold: float
    revenue: float
    cost: float
    gross_profit: float
    margin_percent: float

class CategoryPerformancePoint(BaseModel):
    category_id: Optional[int] = None
    category_name: str
    units_sold: float
    revenue: float
    revenue_percentage: float

class StockAgeingCohort(BaseModel):
    cohort_name: str  # 0-30 days, 31-60 days, 61-90 days, 90+ days
    product_count: int
    total_units: float
    total_tied_up_capital: float

class StockAgeingProduct(BaseModel):
    product_id: int
    product_name: str
    current_stock: float
    unit_cost: float
    inventory_value: float
    days_since_last_sale: int
    status: str  # ACTIVE, SLOW, DORMANT, DEAD

class StockAgeingReportOut(BaseModel):
    cohorts: List[StockAgeingCohort]
    slow_and_dead_products: List[StockAgeingProduct]
    total_dead_stock_value: float

class Gstr1B2bItem(BaseModel):
    invoice_number: str
    invoice_date: str
    customer_name: str
    customer_gstin: str
    taxable_value: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_amount: float

class Gstr1B2csItem(BaseModel):
    tax_rate: float
    taxable_value: float
    cgst_amount: float
    sgst_amount: float
    total_amount: float
    invoice_count: int

class Gstr1HsnItem(BaseModel):
    product_name: str
    sku: Optional[str] = None
    unit: str
    total_quantity: float
    tax_rate: float
    taxable_value: float
    cgst_amount: float
    sgst_amount: float
    total_amount: float

class Gstr1Summary(BaseModel):
    start_date: str
    end_date: str
    total_invoices: int
    cancelled_invoices: int
    net_invoices: int
    first_invoice_number: Optional[str] = None
    last_invoice_number: Optional[str] = None
    total_taxable_value: float
    total_cgst: float
    total_sgst: float
    total_igst: float
    total_tax: float
    grand_total: float

class Gstr1ReportOut(BaseModel):
    summary: Gstr1Summary
    b2b: List[Gstr1B2bItem]
    b2cs: List[Gstr1B2csItem]
    hsn_summary: List[Gstr1HsnItem]


class Gstr3bOutwardSupplyRow(BaseModel):
    section: str
    taxable_value: float
    cgst_amount: float
    sgst_amount: float
    igst_amount: float
    total_tax: float
    invoice_count: int


class Gstr3bItcSummary(BaseModel):
    eligible_purchase_value: float
    cgst_itc: float
    sgst_itc: float
    igst_itc: float
    total_itc: float
    purchase_receipts_count: int


class Gstr3bReportOut(BaseModel):
    month: str
    start_date: str
    end_date: str
    table_3_1_outward: List[Gstr3bOutwardSupplyRow]
    outward_taxable_value: float
    outward_cgst: float
    outward_sgst: float
    outward_igst: float
    total_outward_tax: float
    table_4_itc: Gstr3bItcSummary
    net_cgst_payable: float
    net_sgst_payable: float
    net_igst_payable: float
    net_cash_tax_payable: float
    itc_carry_forward: float
    notes: Optional[str] = None


# ─────────────────────────────────────────────────────────────────────────────
# Financial Analytics v3.0 — Research-Backed P&L, Cash Flow, CCC & GMROI
# ─────────────────────────────────────────────────────────────────────────────

class PeriodDeltaOut(BaseModel):
    current: float
    previous: float
    change_abs: float
    change_pct: Optional[float] = None
    direction: str  # UP, DOWN, FLAT


class PnLWaterfallStep(BaseModel):
    key: str
    label_en: str
    label_kn: str
    amount: float
    step_type: str  # BASE, DEDUCTION, SUBTOTAL, TOTAL
    share_of_gross_pct: float


class PaymentModeSplit(BaseModel):
    method: str  # CASH, UPI, CARD, CREDIT, SPLIT
    amount: float
    invoice_count: int
    share_pct: float


class KhataAgeingBucket(BaseModel):
    bucket: str  # 0-30d, 31-60d, 61-90d, 90+d
    rbi_tag: str  # Current / SMA-0, SMA-1, SMA-2, Overdue 90+
    amount: float
    customer_count: int
    share_pct: float


class WorkingCapitalOut(BaseModel):
    dio_days: float
    dso_days: float
    dpo_days: float
    ccc_days: float
    total_pending_khata: float
    khata_overdue_30d: float
    khata_ageing: List[KhataAgeingBucket]


class GmroiSkuPoint(BaseModel):
    product_id: int
    product_name: str
    category_name: Optional[str] = None
    units_sold: float
    revenue: float
    gross_profit: float
    margin_percent: float
    stock_value: float
    gmroi: float
    quadrant: str  # STAR, FAST_STAPLE, CASH_TRAP, MARGIN_LEAK


class FinancialAlertItem(BaseModel):
    severity: str  # CRITICAL, WARNING, INFO
    code: str
    title_en: str
    title_kn: str
    detail_en: str
    detail_kn: str


class FinancialIntelligenceOut(BaseModel):
    engine_version: str
    start_date: date
    end_date: date
    period_days: int
    prev_start_date: date
    prev_end_date: date

    health_status: str  # HEALTHY, WATCH, TIGHT
    headline_en: str
    headline_kn: str
    summary_en: str
    summary_kn: str
    action_tips_en: List[str]
    action_tips_kn: List[str]
    alerts: List[FinancialAlertItem]

    revenue_delta: PeriodDeltaOut
    gross_profit_delta: PeriodDeltaOut
    operating_profit_delta: PeriodDeltaOut
    gross_margin_delta_pp: float

    waterfall: List[PnLWaterfallStep]

    total_billed_incl_gst: float
    cash_collected_from_sales: float
    khata_sales_in_period: float
    khata_collections_in_period: float
    net_cash_flow: float
    cash_conversion_pct: float
    payment_modes: List[PaymentModeSplit]

    gst_collected_output: float
    gst_itc_input: float
    gst_net_reserve: float
    gst_itc_credit_carryforward: float

    working_capital: WorkingCapitalOut

    store_gmroi: float
    gmroi_quadrant_counts: dict
    gmroi_skus: List[GmroiSkuPoint]

