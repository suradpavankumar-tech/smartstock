"""
Financial Intelligence Service (v3.0) — Research-Backed SME Retail Analytics.

Implements:
- Period-over-Period delta comparisons (equal-length prior window)
- 7-step P&L Waterfall bridge (Gross Sales -> Discounts/Returns -> Net Sales -> COGS -> GP -> OpEx -> Operating Profit)
- Profit vs. Cash Flow reconciliation (Cash/UPI collected vs. Khata credit vs. Khata collections)
- GST Cash Set-Aside Reserve (Output GST - Input Tax Credit from received POs)
- Working Capital & Cash Conversion Cycle (CCC = DIO + DSO - DPO) + RBI SMA-aligned Khata ageing
- Annualized GMROI & 4-Quadrant SKU classification (Star, Fast Staple, Cash Trap, Margin Leak)
- Bilingual (EN/KN) plain-language health banner, leakage alerts, and action tips
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.customer import Customer, CustomerPayment
from app.models.expense import Expense, ExpenseCategoryEnum
from app.models.invoice import Invoice, InvoiceItem, InvoiceStatusEnum, PaymentMethodEnum
from app.models.product import Category, Product
from app.models.purchase import POStatusEnum, PurchaseOrder, Supplier
from app.schemas.analytics import (
    FinancialAlertItem,
    FinancialIntelligenceOut,
    GmroiSkuPoint,
    KhataAgeingBucket,
    PaymentModeSplit,
    PeriodDeltaOut,
    PnLWaterfallStep,
    WorkingCapitalOut,
)
from app.services.analytics_service import get_financial_summary
from app.utils.money import as_float, money

ENGINE_VERSION = "smartstock-fin-v3.0-gmroi-ccc"


def _build_delta(current: float, previous: float) -> PeriodDeltaOut:
    change_abs = round(current - previous, 2)
    if abs(previous) > 0.01:
        change_pct = round(((current - previous) / abs(previous)) * 100.0, 1)
    else:
        change_pct = None
    if change_abs > 0.01:
        direction = "UP"
    elif change_abs < -0.01:
        direction = "DOWN"
    else:
        direction = "FLAT"
    return PeriodDeltaOut(
        current=round(current, 2),
        previous=round(previous, 2),
        change_abs=change_abs,
        change_pct=change_pct,
        direction=direction,
    )


def _compute_khata_ageing(
    db: Session,
    business_id: int,
    as_of_date: date,
) -> Tuple[float, float, List[KhataAgeingBucket]]:
    """
    Reconciles customer.outstanding_balance into RBI SMA-aligned ageing buckets:
      0-30d (Current / SMA-0), 31-60d (SMA-1), 61-90d (SMA-2), 90+d (Overdue 90+).
    Strict invariant: sum(bucket.amount) == round(total_pending_khata, 2).
    """
    debtors = (
        db.query(Customer)
        .filter(
            Customer.business_id == business_id,
            Customer.outstanding_balance > 0,
        )
        .all()
    )

    bucket_specs = [
        ("0-30d", "Current / SMA-0"),
        ("31-60d", "SMA-1 (31–60d)"),
        ("61-90d", "SMA-2 (61–90d)"),
        ("90+d", "Overdue 90+d"),
    ]
    bucket_amounts: Dict[str, float] = {b[0]: 0.0 for b in bucket_specs}
    bucket_customers: Dict[str, set] = {b[0]: set() for b in bucket_specs}

    if not debtors:
        empty_buckets = [
            KhataAgeingBucket(
                bucket=key,
                rbi_tag=tag,
                amount=0.0,
                customer_count=0,
                share_pct=0.0,
            )
            for key, tag in bucket_specs
        ]
        return 0.0, 0.0, empty_buckets

    debtor_ids = [c.id for c in debtors]
    credit_invoices = (
        db.query(
            Invoice.customer_id,
            Invoice.credit_amount,
            Invoice.created_at,
        )
        .filter(
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
            Invoice.customer_id.in_(debtor_ids),
            Invoice.credit_amount > 0,
        )
        .order_by(Invoice.created_at.desc())
        .all()
    )

    invoices_by_customer: Dict[int, List[Tuple[float, date]]] = {}
    for cid, cred_amt, created_at in credit_invoices:
        inv_date = created_at.date() if isinstance(created_at, datetime) else as_of_date
        invoices_by_customer.setdefault(cid, []).append((as_float(money(cred_amt)), inv_date))

    def _bucket_for_age(age_days: int) -> str:
        if age_days <= 30:
            return "0-30d"
        if age_days <= 60:
            return "31-60d"
        if age_days <= 90:
            return "61-90d"
        return "90+d"

    total_pending = 0.0
    for cust in debtors:
        bal = round(as_float(money(cust.outstanding_balance)), 2)
        if bal <= 0:
            continue
        total_pending = round(total_pending + bal, 2)
        remaining = bal

        # Allocate outstanding balance against most recent credit invoices (FIFO payment settlement)
        for cred_amt, inv_date in invoices_by_customer.get(cust.id, []):
            if remaining <= 0.005:
                break
            alloc = min(remaining, cred_amt)
            age_days = max(0, (as_of_date - inv_date).days)
            b_key = _bucket_for_age(age_days)
            bucket_amounts[b_key] = round(bucket_amounts[b_key] + alloc, 2)
            bucket_customers[b_key].add(cust.id)
            remaining = round(remaining - alloc, 2)

        # Any legacy/opening balance not covered by credit invoices falls back to customer creation age
        if remaining > 0.005:
            cust_date = cust.created_at.date() if isinstance(cust.created_at, datetime) else as_of_date
            age_days = max(0, (as_of_date - cust_date).days)
            b_key = _bucket_for_age(age_days)
            bucket_amounts[b_key] = round(bucket_amounts[b_key] + remaining, 2)
            bucket_customers[b_key].add(cust.id)

    # Reconcile any 1-paise rounding residual onto the largest non-zero bucket
    sum_buckets = round(sum(bucket_amounts.values()), 2)
    diff = round(total_pending - sum_buckets, 2)
    if abs(diff) > 0.0 and total_pending > 0:
        largest_key = max(bucket_amounts.keys(), key=lambda k: bucket_amounts[k])
        bucket_amounts[largest_key] = round(bucket_amounts[largest_key] + diff, 2)

    overdue_30d = round(
        bucket_amounts["31-60d"] + bucket_amounts["61-90d"] + bucket_amounts["90+d"],
        2,
    )

    buckets_out = [
        KhataAgeingBucket(
            bucket=key,
            rbi_tag=tag,
            amount=round(bucket_amounts[key], 2),
            customer_count=len(bucket_customers[key]),
            share_pct=round((bucket_amounts[key] / total_pending) * 100.0, 1) if total_pending > 0 else 0.0,
        )
        for key, tag in bucket_specs
    ]
    return round(total_pending, 2), overdue_30d, buckets_out


def get_financial_intelligence(
    db: Session,
    business_id: int,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
) -> FinancialIntelligenceOut:
    if not end_date:
        end_date = date.today()
    if not start_date:
        start_date = end_date - timedelta(days=29)

    period_days = max(1, (end_date - start_date).days + 1)
    prev_end_date = start_date - timedelta(days=1)
    prev_start_date = prev_end_date - timedelta(days=period_days - 1)

    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())

    # 1. Current & Previous period summaries (exact parity with existing audited P&L)
    cur_summary = get_financial_summary(db, business_id, start_date=start_date, end_date=end_date)
    prev_summary = get_financial_summary(db, business_id, start_date=prev_start_date, end_date=prev_end_date)

    revenue_delta = _build_delta(cur_summary.net_sales, prev_summary.net_sales)
    gross_profit_delta = _build_delta(cur_summary.gross_profit, prev_summary.gross_profit)
    operating_profit_delta = _build_delta(cur_summary.operating_profit, prev_summary.operating_profit)
    gross_margin_delta_pp = round(cur_summary.gross_margin_percent - prev_summary.gross_margin_percent, 1)

    # 2. 7-step P&L Waterfall
    gross_base = cur_summary.gross_sales if cur_summary.gross_sales > 0 else 1.0
    discounts_and_returns = round(cur_summary.discounts + cur_summary.returns, 2)

    waterfall = [
        PnLWaterfallStep(
            key="gross_sales",
            label_en="Gross Sales",
            label_kn="ಒಟ್ಟು ಮಾರಾಟ",
            amount=round(cur_summary.gross_sales, 2),
            step_type="BASE",
            share_of_gross_pct=100.0 if cur_summary.gross_sales > 0 else 0.0,
        ),
        PnLWaterfallStep(
            key="discounts_returns",
            label_en="Discounts & Returns",
            label_kn="ರಿಯಾಯಿತಿ ಮತ್ತು ವಾಪಸಾತಿ",
            amount=-discounts_and_returns,
            step_type="DEDUCTION",
            share_of_gross_pct=round((discounts_and_returns / gross_base) * 100.0, 1) if cur_summary.gross_sales > 0 else 0.0,
        ),
        PnLWaterfallStep(
            key="net_sales",
            label_en="Net Sales",
            label_kn="ನಿವ್ವಳ ಮಾರಾಟ",
            amount=round(cur_summary.net_sales, 2),
            step_type="SUBTOTAL",
            share_of_gross_pct=round((cur_summary.net_sales / gross_base) * 100.0, 1) if cur_summary.gross_sales > 0 else 0.0,
        ),
        PnLWaterfallStep(
            key="cogs",
            label_en="Purchase Cost (COGS)",
            label_kn="ಖರೀದಿ ವೆಚ್ಚ (COGS)",
            amount=-round(cur_summary.cost_of_goods_sold, 2),
            step_type="DEDUCTION",
            share_of_gross_pct=round((cur_summary.cost_of_goods_sold / gross_base) * 100.0, 1) if cur_summary.gross_sales > 0 else 0.0,
        ),
        PnLWaterfallStep(
            key="gross_profit",
            label_en="Gross Profit",
            label_kn="ಒಟ್ಟು ಲಾಭ",
            amount=round(cur_summary.gross_profit, 2),
            step_type="SUBTOTAL",
            share_of_gross_pct=round((cur_summary.gross_profit / gross_base) * 100.0, 1) if cur_summary.gross_sales > 0 else 0.0,
        ),
        PnLWaterfallStep(
            key="operating_expenses",
            label_en="Shop Expenses",
            label_kn="ಅಂಗಡಿ ವೆಚ್ಚಗಳು",
            amount=-round(cur_summary.operating_expenses, 2),
            step_type="DEDUCTION",
            share_of_gross_pct=round((cur_summary.operating_expenses / gross_base) * 100.0, 1) if cur_summary.gross_sales > 0 else 0.0,
        ),
        PnLWaterfallStep(
            key="operating_profit",
            label_en="Operating Profit",
            label_kn="ನಿವ್ವಳ ಲಾಭ",
            amount=round(cur_summary.operating_profit, 2),
            step_type="TOTAL",
            share_of_gross_pct=round((cur_summary.operating_profit / gross_base) * 100.0, 1) if cur_summary.gross_sales > 0 else 0.0,
        ),
    ]

    # 3. Payment Mode Split & Cash vs. Khata Collection
    period_invoices = (
        db.query(
            Invoice.payment_method,
            Invoice.total_amount,
            Invoice.paid_amount,
            Invoice.credit_amount,
            Invoice.tax_amount,
        )
        .filter(
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
            Invoice.created_at >= start_dt,
            Invoice.created_at <= end_dt,
        )
        .all()
    )

    total_billed_incl_gst = 0.0
    cash_collected_from_sales = 0.0
    khata_sales_in_period = 0.0
    gst_collected_output = 0.0

    mode_totals: Dict[str, float] = {}
    mode_counts: Dict[str, int] = {}

    for pm, total_amt_raw, paid_amt_raw, credit_amt_raw, tax_amt_raw in period_invoices:
        pm_str = pm.value if isinstance(pm, PaymentMethodEnum) else str(pm or "CASH")
        tot = as_float(money(total_amt_raw))
        cred = as_float(money(credit_amt_raw))
        tax = as_float(money(tax_amt_raw))

        # Determine actual upfront cash/UPI collected on this bill
        if paid_amt_raw is not None and as_float(money(paid_amt_raw)) > 0:
            paid = as_float(money(paid_amt_raw))
        elif pm_str == "CREDIT":
            paid = max(0.0, round(tot - cred, 2))
            if cred <= 0 and tot > 0:
                cred = tot
                paid = 0.0
        else:
            paid = max(0.0, round(tot - cred, 2))

        total_billed_incl_gst = round(total_billed_incl_gst + tot, 2)
        cash_collected_from_sales = round(cash_collected_from_sales + paid, 2)
        khata_sales_in_period = round(khata_sales_in_period + cred, 2)
        gst_collected_output = round(gst_collected_output + tax, 2)

        mode_totals[pm_str] = round(mode_totals.get(pm_str, 0.0) + tot, 2)
        mode_counts[pm_str] = mode_counts.get(pm_str, 0) + 1

    # Khata repayments collected during the period
    khata_coll_raw = (
        db.query(func.coalesce(func.sum(CustomerPayment.amount), 0.0))
        .filter(
            CustomerPayment.business_id == business_id,
            CustomerPayment.is_reversed == False,  # noqa: E712
            CustomerPayment.created_at >= start_dt,
            CustomerPayment.created_at <= end_dt,
        )
        .scalar()
    )
    khata_collections_in_period = round(as_float(money(khata_coll_raw)), 2)

    # Net Cash Flow = Cash/UPI from sales + Khata repayments - COGS - Operating Expenses
    net_cash_flow = round(
        cash_collected_from_sales
        + khata_collections_in_period
        - cur_summary.cost_of_goods_sold
        - cur_summary.operating_expenses,
        2,
    )
    cash_conversion_pct = (
        round(min(100.0, (cash_collected_from_sales / total_billed_incl_gst) * 100.0), 1)
        if total_billed_incl_gst > 0
        else 0.0
    )

    payment_modes = [
        PaymentModeSplit(
            method=method,
            amount=amount,
            invoice_count=mode_counts.get(method, 0),
            share_pct=round((amount / total_billed_incl_gst) * 100.0, 1) if total_billed_incl_gst > 0 else 0.0,
        )
        for method, amount in sorted(mode_totals.items(), key=lambda kv: kv[1], reverse=True)
    ]

    # 4. GST Cash Set-Aside Reserve (Output GST - Eligible Input Tax Credit from received POs)
    po_itc_raw = (
        db.query(func.coalesce(func.sum(PurchaseOrder.tax_amount), 0.0))
        .filter(
            PurchaseOrder.business_id == business_id,
            PurchaseOrder.status.in_([POStatusEnum.COMPLETED, POStatusEnum.PARTIALLY_RECEIVED]),
            PurchaseOrder.created_at >= start_dt,
            PurchaseOrder.created_at <= end_dt,
        )
        .scalar()
    )
    gst_itc_input = round(as_float(money(po_itc_raw)), 2)
    gst_net_reserve = round(max(0.0, gst_collected_output - gst_itc_input), 2)
    gst_itc_credit_carryforward = round(max(0.0, gst_itc_input - gst_collected_output), 2)

    # 5. Working Capital & CCC (DIO + DSO - DPO) + RBI SMA Khata Ageing
    total_pending_khata, khata_overdue_30d, khata_ageing = _compute_khata_ageing(
        db=db,
        business_id=business_id,
        as_of_date=end_date,
    )

    daily_cogs = cur_summary.cost_of_goods_sold / period_days if period_days > 0 else 0.0
    daily_net_sales = cur_summary.net_sales / period_days if period_days > 0 else 0.0

    dio_days = round(min(365.0, cur_summary.inventory_valuation / daily_cogs), 1) if daily_cogs > 0.01 else 0.0
    dso_days = round(min(365.0, total_pending_khata / daily_net_sales), 1) if daily_net_sales > 0.01 else 0.0

    avg_dpo_raw = (
        db.query(func.avg(Supplier.payment_terms_days))
        .filter(
            Supplier.business_id == business_id,
            Supplier.is_active == "YES",
        )
        .scalar()
    )
    dpo_days = round(float(avg_dpo_raw), 1) if avg_dpo_raw is not None else 15.0
    ccc_days = round(dio_days + dso_days - dpo_days, 1)

    working_capital = WorkingCapitalOut(
        dio_days=dio_days,
        dso_days=dso_days,
        dpo_days=dpo_days,
        ccc_days=ccc_days,
        total_pending_khata=total_pending_khata,
        khata_overdue_30d=khata_overdue_30d,
        khata_ageing=khata_ageing,
    )

    # 6. GMROI & 4-Quadrant SKU Analysis
    annual_factor = 365.0 / period_days
    store_gmroi = (
        round(min(99.9, (cur_summary.gross_profit * annual_factor) / cur_summary.inventory_valuation), 2)
        if cur_summary.inventory_valuation > 0.01 and cur_summary.gross_profit > 0
        else 0.0
    )

    sku_sales_rows = (
        db.query(
            InvoiceItem.product_id,
            func.coalesce(func.sum(InvoiceItem.quantity), 0.0).label("units_sold"),
            func.coalesce(func.sum(InvoiceItem.total_amount - InvoiceItem.tax_amount), 0.0).label("revenue"),
            func.coalesce(func.sum(InvoiceItem.total_cost), 0.0).label("cost"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .filter(
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
            Invoice.created_at >= start_dt,
            Invoice.created_at <= end_dt,
        )
        .group_by(InvoiceItem.product_id)
        .all()
    )
    sales_by_pid: Dict[int, Tuple[float, float, float]] = {
        row.product_id: (float(row.units_sold or 0.0), float(row.revenue or 0.0), float(row.cost or 0.0))
        for row in sku_sales_rows
    }

    products_with_cat = (
        db.query(Product, Category.name.label("cat_name"))
        .outerjoin(Category, Category.id == Product.category_id)
        .filter(
            Product.business_id == business_id,
            Product.is_archived == False,  # noqa: E712
        )
        .all()
    )

    quadrant_counts = {"STAR": 0, "FAST_STAPLE": 0, "CASH_TRAP": 0, "MARGIN_LEAK": 0}
    gmroi_points: List[GmroiSkuPoint] = []

    for prod, cat_name in products_with_cat:
        units_sold, rev, cost = sales_by_pid.get(prod.id, (0.0, 0.0, 0.0))
        stock_val = round(max(0.0, float(prod.current_stock or 0.0)) * max(0.0, float(prod.purchase_cost or 0.0)), 2)

        if units_sold <= 0 and stock_val <= 0:
            continue

        gp = round(rev - cost, 2)
        margin_pct = round((gp / rev) * 100.0, 1) if rev > 0.01 else 0.0

        if stock_val > 0.01:
            gmroi = round(max(0.0, min(99.9, (gp * annual_factor) / stock_val)), 2)
        elif gp > 0:
            gmroi = 10.0  # Sold-out fast mover
        else:
            gmroi = 0.0

        if gp < 0 or (rev > 0 and margin_pct < 5.0):
            quadrant = "MARGIN_LEAK"
        elif gmroi >= 3.0 and margin_pct >= 15.0 and rev > 0:
            quadrant = "STAR"
        elif gmroi >= 1.5 and rev > 0:
            quadrant = "FAST_STAPLE"
        else:
            quadrant = "CASH_TRAP"

        quadrant_counts[quadrant] += 1
        gmroi_points.append(
            GmroiSkuPoint(
                product_id=prod.id,
                product_name=prod.name,
                category_name=cat_name or "General",
                units_sold=round(units_sold, 2),
                revenue=round(rev, 2),
                gross_profit=gp,
                margin_percent=margin_pct,
                stock_value=stock_val,
                gmroi=gmroi,
                quadrant=quadrant,
            )
        )

    # Sort so the most actionable SKUs surface first (Margin Leaks, high-value Cash Traps, then top Stars)
    priority_map = {"MARGIN_LEAK": 0, "CASH_TRAP": 1, "STAR": 2, "FAST_STAPLE": 3}
    gmroi_points.sort(
        key=lambda p: (
            priority_map.get(p.quadrant, 4),
            -(p.stock_value if p.quadrant == "CASH_TRAP" else abs(p.gross_profit) + p.revenue),
        )
    )
    gmroi_skus_top = gmroi_points[:15]

    # 7. Leakage Alerts & Bilingual Plain-Language Health Verdict
    alerts: List[FinancialAlertItem] = []
    action_tips_en: List[str] = []
    action_tips_kn: List[str] = []

    # Check rent ratio (Kirana norm: Rent > 25% of Gross Profit is a red flag)
    rent_total_raw = (
        db.query(func.coalesce(func.sum(Expense.amount), 0.0))
        .filter(
            Expense.business_id == business_id,
            Expense.category == ExpenseCategoryEnum.RENT,
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )
        .scalar()
    )
    rent_total = round(as_float(money(rent_total_raw)), 2)

    if cur_summary.operating_profit < 0:
        alerts.append(
            FinancialAlertItem(
                severity="CRITICAL",
                code="OPERATING_DEFICIT",
                title_en="Operating expenses exceed gross profit",
                title_kn="ಅಂಗಡಿ ವೆಚ್ಚವು ಒಟ್ಟು ಲಾಭಕ್ಕಿಂತ ಹೆಚ್ಚಾಗಿದೆ",
                detail_en=f"Operating profit is -₹{abs(cur_summary.operating_profit):,.0f}. Review overheads (₹{cur_summary.operating_expenses:,.0f}) or lift shelf margin.",
                detail_kn=f"ನಿವ್ವಳ ನಷ್ಟ -₹{abs(cur_summary.operating_profit):,.0f}. ಅಂಗಡಿ ವೆಚ್ಚ (₹{cur_summary.operating_expenses:,.0f}) ಅಥವಾ ಮಾರ್ಜಿನ್ ಪರಿಶೀಲಿಸಿ.",
            )
        )

    if cur_summary.gross_profit > 0 and (rent_total / cur_summary.gross_profit) > 0.25:
        rent_pct = round((rent_total / cur_summary.gross_profit) * 100.0, 1)
        alerts.append(
            FinancialAlertItem(
                severity="WARNING",
                code="HIGH_RENT_RATIO",
                title_en=f"Rent eats {rent_pct}% of gross profit",
                title_kn=f"ಬಾಡಿಗೆ ಒಟ್ಟು ಲಾಭದ {rent_pct}% ತಿನ್ನುತ್ತಿದೆ",
                detail_en="Kirana benchmark keeps rent under 25% of gross profit. Push higher-margin staples or fast-moving add-ons.",
                detail_kn="ಕಿರಾಣಿ ಅಂಗಡಿಯಲ್ಲಿ ಬಾಡಿಗೆ ಒಟ್ಟು ಲಾಭದ 25% ಒಳಗಿರಬೇಕು. ಹೆಚ್ಚಿನ ಲಾಭದ ವಸ್ತುಗಳ ಮಾರಾಟ ಹೆಚ್ಚಿಸಿ.",
            )
        )

    if cur_summary.gross_sales > 0 and (cur_summary.discounts / cur_summary.gross_sales) > 0.05:
        disc_pct = round((cur_summary.discounts / cur_summary.gross_sales) * 100.0, 1)
        alerts.append(
            FinancialAlertItem(
                severity="WARNING",
                code="DISCOUNT_LEAKAGE",
                title_en=f"Discounts took {disc_pct}% off gross sales",
                title_kn=f"ರಿಯಾಯಿತಿ ಒಟ್ಟು ಮಾರಾಟದ {disc_pct}% ಕಡಿತಗೊಳಿಸಿದೆ",
                detail_en=f"₹{cur_summary.discounts:,.0f} given as discounts. Even 1% extra discounting can cut net profit sharply.",
                detail_kn=f"₹{cur_summary.discounts:,.0f} ರಿಯಾಯಿತಿ ನೀಡಲಾಗಿದೆ. ಹೆಚ್ಚುವರಿ ರಿಯಾಯಿತಿ ನಿವ್ವಳ ಲಾಭವನ್ನು ಬೇಗ ಕಡಿಮೆ ಮಾಡುತ್ತದೆ.",
            )
        )

    if khata_overdue_30d > 0:
        alerts.append(
            FinancialAlertItem(
                severity="CRITICAL" if khata_overdue_30d > max(5000.0, cur_summary.net_sales * 0.2) else "WARNING",
                code="KHATA_OVERDUE_30D",
                title_en=f"₹{khata_overdue_30d:,.0f} Khata overdue 30+ days",
                title_kn=f"₹{khata_overdue_30d:,.0f} ಖಾತಾ ಬಾಕಿ 30+ ದಿನಗಳಿಂದ ಬಾಕಿಯಿದೆ",
                detail_en="Send WhatsApp/SMS payment reminders to customers in the 31–60d and 61–90d buckets before it turns bad debt.",
                detail_kn="31–60 ಮತ್ತು 61–90 ದಿನಗಳ ಬಾಕಿ ಗ್ರಾಹಕರಿಗೆ ತಕ್ಷಣ ಪಾವತಿ ಜ್ಞಾಪನೆ ಕಳುಹಿಸಿ.",
            )
        )

    if quadrant_counts["MARGIN_LEAK"] > 0:
        alerts.append(
            FinancialAlertItem(
                severity="WARNING",
                code="SKU_MARGIN_LEAK",
                title_en=f"{quadrant_counts['MARGIN_LEAK']} item(s) selling below 5% margin",
                title_kn=f"{quadrant_counts['MARGIN_LEAK']} ವಸ್ತುಗಳು 5% ಗಿಂತ ಕಡಿಮೆ ಲಾಭದಲ್ಲಿ ಮಾರಾಟವಾಗುತ್ತಿವೆ",
                detail_en="Check selling prices vs. latest wholesale purchase cost on Margin Leak items below.",
                detail_kn="ಕೆಳಗಿನ ಪಟ್ಟಿಯಲ್ಲಿ 'Margin Leak' ವಸ್ತುಗಳ ಮಾರಾಟ ದರ ಮತ್ತು ಖರೀದಿ ದರ ಪರಿಶೀಲಿಸಿ.",
            )
        )

    if ccc_days > 45.0:
        alerts.append(
            FinancialAlertItem(
                severity="WARNING",
                code="SLOW_CASH_CYCLE",
                title_en=f"Cash takes {ccc_days:.0f} days to come back",
                title_kn=f"ಹಣ ವಾಪಸ್ ಬರಲು {ccc_days:.0f} ದಿನ ಹಿಡಿಯುತ್ತಿದೆ",
                detail_en=f"Stock sits {dio_days:.0f}d + Khata takes {dso_days:.0f}d − Supplier credit {dpo_days:.0f}d. Clear slow stock or collect Khata faster.",
                detail_kn=f"ದಾಸ್ತಾನು {dio_days:.0f} ದಿನ + ಖಾತಾ {dso_days:.0f} ದಿನ − ಸಪ್ಲೈಯರ್ ಕ್ರೆಡಿಟ್ {dpo_days:.0f} ದಿನ. ನಿಧಾನ ವಸ್ತುಗಳನ್ನು ಬೇಗ ಮಾರಾಟ ಮಾಡಿ.",
            )
        )

    # Determine overall health status
    critical_count = sum(1 for a in alerts if a.severity == "CRITICAL")
    warning_count = sum(1 for a in alerts if a.severity == "WARNING")

    if critical_count > 0 or cur_summary.operating_profit < 0:
        health_status = "TIGHT"
        headline_en = "Cash & Profit Need Attention"
        headline_kn = "ನಗದು ಮತ್ತು ಲಾಭದ ಮೇಲೆ ತಕ್ಷಣ ಗಮನ ಬೇಕು"
        summary_en = (
            f"Operating profit is ₹{cur_summary.operating_profit:,.0f} ({cur_summary.gross_margin_percent:.1f}% gross margin) "
            f"with ₹{total_pending_khata:,.0f} open in Khata and ₹{gst_net_reserve:,.0f} to keep aside for GST."
        )
        summary_kn = (
            f"ನಿವ್ವಳ ಲಾಭ ₹{cur_summary.operating_profit:,.0f} ({cur_summary.gross_margin_percent:.1f}% ಒಟ್ಟು ಮಾರ್ಜಿನ್), "
            f"₹{total_pending_khata:,.0f} ಖಾತಾ ಬಾಕಿ ಮತ್ತು ₹{gst_net_reserve:,.0f} ಜಿಎಸ್‌ಟಿ ಮೀಸಲು ಇಡಬೇಕಾಗಿದೆ."
        )
    elif warning_count > 0 or (cur_summary.net_sales > 0 and cash_conversion_pct < 70.0):
        health_status = "WATCH"
        headline_en = "Profitable — Watch Cash & Margin Leaks"
        headline_kn = "ಲಾಭದಾಯಕ — ನಗದು ಮತ್ತು ಮಾರ್ಜಿನ್ ಸೋರಿಕೆ ಗಮನಿಸಿ"
        summary_en = (
            f"You earned ₹{cur_summary.operating_profit:,.0f} net profit on ₹{cur_summary.net_sales:,.0f} sales, "
            f"collecting {cash_conversion_pct:.0f}% upfront in cash/UPI. Keep ₹{gst_net_reserve:,.0f} aside for GST."
        )
        summary_kn = (
            f"₹{cur_summary.net_sales:,.0f} ಮಾರಾಟದಲ್ಲಿ ₹{cur_summary.operating_profit:,.0f} ನಿವ್ವಳ ಲಾಭ ಬಂದಿದೆ "
            f"({cash_conversion_pct:.0f}% ನಗದು/UPI). ಜಿಎಸ್‌ಟಿಗಾಗಿ ₹{gst_net_reserve:,.0f} ಪಕ್ಕಕ್ಕೆ ಇಡಿ."
        )
    else:
        health_status = "HEALTHY"
        headline_en = "Healthy Profit & Cash Flow"
        headline_kn = "ಆರೋಗ್ಯಕರ ಲಾಭ ಮತ್ತು ನಗದು ಹರಿವು"
        summary_en = (
            f"Strong period: ₹{cur_summary.operating_profit:,.0f} operating profit ({cur_summary.gross_margin_percent:.1f}% gross margin), "
            f"{cash_conversion_pct:.0f}% cash/UPI collection, and {store_gmroi:.1f}x annual stock return (GMROI)."
        )
        summary_kn = (
            f"ಉತ್ತಮ ಅವಧಿ: ₹{cur_summary.operating_profit:,.0f} ನಿವ್ವಳ ಲಾಭ ({cur_summary.gross_margin_percent:.1f}% ಮಾರ್ಜಿನ್), "
            f"{cash_conversion_pct:.0f}% ನಗದು/UPI ಸಂಗ್ರಹ ಮತ್ತು {store_gmroi:.1f}x ವಾರ್ಷಿಕ ದಾಸ್ತಾನು ಲಾಭ (GMROI)."
        )

    # Action tips (concise, concrete)
    if gst_net_reserve > 0:
        action_tips_en.append(f"Keep ₹{gst_net_reserve:,.0f} aside in your bank for net GST payable this period.")
        action_tips_kn.append(f"ಈ ಅವಧಿಯ ನಿವ್ವಳ ಜಿಎಸ್‌ಟಿ ಪಾವತಿಗಾಗಿ ಬ್ಯಾಂಕ್‌ನಲ್ಲಿ ₹{gst_net_reserve:,.0f} ಪಕ್ಕಕ್ಕೆ ಇಡಿ.")
    if khata_overdue_30d > 0:
        action_tips_en.append(f"Follow up on ₹{khata_overdue_30d:,.0f} Khata overdue past 30 days to free up cash.")
        action_tips_kn.append(f"30 ದಿನ ಮೀರಿದ ₹{khata_overdue_30d:,.0f} ಖಾತಾ ಬಾಕಿಯನ್ನು ವಸೂಲಿ ಮಾಡಿ.")
    if quadrant_counts["CASH_TRAP"] > 0:
        action_tips_en.append(f"Pause reordering {quadrant_counts['CASH_TRAP']} Cash Trap item(s) until existing shelf stock clears.")
        action_tips_kn.append(f"{quadrant_counts['CASH_TRAP']} ನಿಧಾನ ವಸ್ತುಗಳ (Cash Trap) ಹೊಸ ಆರ್ಡರ್ ನಿಲ್ಲಿಸಿ ಹಳೆಯ ದಾಸ್ತಾನು ಮಾರಾಟ ಮಾಡಿ.")
    if not action_tips_en:
        action_tips_en.append("Keep fast-moving Star items stocked and review GSTR-1/3B before the 11th/20th.")
        action_tips_kn.append("ವೇಗವಾಗಿ ಮಾರಾಟವಾಗುವ 'Star' ವಸ್ತುಗಳ ದಾಸ್ತಾನು ಕಾಪಾಡಿ ಮತ್ತು ಸಮಯಕ್ಕೆ GSTR-1/3B ಸಲ್ಲಿಸಿ.")

    return FinancialIntelligenceOut(
        engine_version=ENGINE_VERSION,
        start_date=start_date,
        end_date=end_date,
        period_days=period_days,
        prev_start_date=prev_start_date,
        prev_end_date=prev_end_date,
        health_status=health_status,
        headline_en=headline_en,
        headline_kn=headline_kn,
        summary_en=summary_en,
        summary_kn=summary_kn,
        action_tips_en=action_tips_en[:3],
        action_tips_kn=action_tips_kn[:3],
        alerts=alerts,
        revenue_delta=revenue_delta,
        gross_profit_delta=gross_profit_delta,
        operating_profit_delta=operating_profit_delta,
        gross_margin_delta_pp=gross_margin_delta_pp,
        waterfall=waterfall,
        total_billed_incl_gst=total_billed_incl_gst,
        cash_collected_from_sales=cash_collected_from_sales,
        khata_sales_in_period=khata_sales_in_period,
        khata_collections_in_period=khata_collections_in_period,
        net_cash_flow=net_cash_flow,
        cash_conversion_pct=cash_conversion_pct,
        payment_modes=payment_modes,
        gst_collected_output=gst_collected_output,
        gst_itc_input=gst_itc_input,
        gst_net_reserve=gst_net_reserve,
        gst_itc_credit_carryforward=gst_itc_credit_carryforward,
        working_capital=working_capital,
        store_gmroi=store_gmroi,
        gmroi_quadrant_counts=quadrant_counts,
        gmroi_skus=gmroi_skus_top,
    )
