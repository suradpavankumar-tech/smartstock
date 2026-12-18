import io
import csv
from decimal import Decimal
from sqlalchemy.orm import Session
from sqlalchemy import func, and_, or_, distinct, cast, Date
from datetime import datetime, date, timedelta
from typing import Dict, Any, List, Optional

from app.utils.money import HUNDRED, ZERO_MONEY, ZERO_QTY, as_float, money, qty, to_decimal

from app.models.invoice import Invoice, InvoiceItem, SalesReturn, InvoiceStatusEnum
from app.models.expense import Expense
from app.models.product import Product, Category
from app.models.customer import Customer
from app.models.inventory import StockMovement, MovementTypeEnum
from app.schemas.analytics import (
    FinancialSummaryOut,
    DailySalesPoint,
    ProductPerformancePoint,
    CategoryPerformancePoint,
    StockAgeingCohort,
    StockAgeingProduct,
    StockAgeingReportOut,
    Gstr1ReportOut,
    Gstr1Summary,
    Gstr1B2bItem,
    Gstr1B2csItem,
    Gstr1HsnItem
)

def get_financial_summary(
    db: Session,
    business_id: int,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None
) -> FinancialSummaryOut:
    if not end_date:
        end_date = date.today()
    if not start_date:
        start_date = end_date - timedelta(days=30)

    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())

    # 1. Invoice totals
    invoices_q = db.query(
        func.count(Invoice.id).label("inv_count"),
        func.coalesce(func.sum(Invoice.subtotal), 0.0).label("gross_sales"),
        func.coalesce(func.sum(Invoice.discount_amount), 0.0).label("discounts"),
        func.coalesce(func.sum(Invoice.total_cost), 0.0).label("cogs"),
        func.coalesce(func.sum(Invoice.total_amount), 0.0).label("total_billed")
    ).filter(
        Invoice.business_id == business_id,
        Invoice.status == InvoiceStatusEnum.COMPLETED,
        Invoice.created_at >= start_dt,
        Invoice.created_at <= end_dt
    ).first()

    inv_count = invoices_q.inv_count or 0
    gross_sales = money(invoices_q.gross_sales)
    discounts = money(invoices_q.discounts)
    cogs = money(invoices_q.cogs)

    # 2. Partial Sales Returns on still-COMPLETED invoices ONLY
    # Full returns flip Invoice.status to REFUNDED (excluded above), so subtracting their
    # SalesReturn rows would double-subtract them from other completed invoices.
    completed_returns = (
        db.query(SalesReturn)
        .join(Invoice, Invoice.id == SalesReturn.invoice_id)
        .filter(
            SalesReturn.business_id == business_id,
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
            SalesReturn.created_at >= start_dt,
            SalesReturn.created_at <= end_dt,
        )
        .all()
    )
    returns_pretax = Decimal("0")
    returned_cogs = Decimal("0")
    for sr in completed_returns:
        inv = sr.invoice
        inv_items = inv.items if inv else []
        by_pid: Dict[int, List[InvoiceItem]] = {}
        for ii in inv_items:
            by_pid.setdefault(ii.product_id, []).append(ii)

        raw_sr_pretax = Decimal("0")
        raw_sr_subtotal_sum = ZERO_MONEY
        sr_cogs = Decimal("0")
        for ri in sr.items:
            matched = by_pid.get(ri.product_id, [])
            qty_sum = sum((qty(m.quantity) for m in matched), ZERO_QTY)
            if inv and money(inv.tax_amount) <= ZERO_MONEY:
                eff_tax_rate = Decimal("0")
            elif matched and qty_sum > ZERO_QTY:
                eff_tax_rate = sum(
                    (to_decimal(m.tax_rate_percent) * to_decimal(m.quantity) for m in matched),
                    Decimal("0"),
                ) / qty_sum
            else:
                eff_tax_rate = Decimal("0")

            sub = money(ri.refund_subtotal)
            raw_sr_subtotal_sum = money(raw_sr_subtotal_sum + sub)
            divisor = Decimal("1") + (eff_tax_rate / HUNDRED)
            raw_sr_pretax += (sub / divisor) if divisor > Decimal("0") else sub

            if matched and qty_sum > ZERO_QTY:
                avg_unit_cost = sum((to_decimal(m.total_cost) for m in matched), Decimal("0")) / qty_sum
                sr_cogs += to_decimal(ri.quantity) * avg_unit_cost

        sr_refund_dec = money(sr.refund_amount)
        if not sr.items:
            inv_taxable = max(ZERO_MONEY, money(to_decimal(inv.subtotal) - to_decimal(inv.discount_amount))) if inv else ZERO_MONEY
            eff_inv_rate = (to_decimal(inv.tax_amount) / inv_taxable) if (inv and inv_taxable > ZERO_MONEY) else Decimal("0")
            raw_sr_pretax = sr_refund_dec / (Decimal("1") + eff_inv_rate)
        elif raw_sr_subtotal_sum > ZERO_MONEY and sr_refund_dec < raw_sr_subtotal_sum:
            raw_sr_pretax *= sr_refund_dec / raw_sr_subtotal_sum

        if inv and sr_cogs > to_decimal(inv.total_cost):
            sr_cogs = to_decimal(inv.total_cost)

        returns_pretax += raw_sr_pretax
        returned_cogs += sr_cogs

    returns = money(returns_pretax)
    cogs = max(ZERO_MONEY, money(cogs - money(returned_cogs)))

    net_sales = max(ZERO_MONEY, money(gross_sales - discounts - returns))
    gross_profit = money(net_sales - cogs)
    gross_margin_percent = money((gross_profit / net_sales) * HUNDRED) if net_sales > ZERO_MONEY else ZERO_MONEY
    avg_order_val = money(net_sales / Decimal(inv_count)) if inv_count > 0 else ZERO_MONEY

    # 3. Operating Expenses
    expenses_sum = db.query(
        func.coalesce(func.sum(Expense.amount), 0.0)
    ).filter(
        Expense.business_id == business_id,
        Expense.expense_date >= start_date,
        Expense.expense_date <= end_date
    ).scalar() or 0.0
    operating_expenses = money(expenses_sum)
    operating_profit = money(gross_profit - operating_expenses)

    # 4. Inventory Valuation & Units
    products = db.query(Product).filter(
        Product.business_id == business_id,
        Product.is_archived == False
    ).all()

    inventory_valuation = ZERO_MONEY
    total_stock_units = ZERO_QTY
    low_stock_count = 0

    for p in products:
        units = max(ZERO_QTY, qty(p.current_stock))
        total_stock_units += units
        inventory_valuation += units * to_decimal(p.purchase_cost)
        if p.current_stock <= p.reorder_threshold:
            low_stock_count += 1

    return FinancialSummaryOut(
        start_date=start_date,
        end_date=end_date,
        gross_sales=as_float(gross_sales),
        discounts=as_float(discounts),
        returns=as_float(returns),
        net_sales=as_float(net_sales),
        cost_of_goods_sold=as_float(cogs),
        gross_profit=as_float(gross_profit),
        gross_margin_percent=as_float(gross_margin_percent),
        operating_expenses=as_float(operating_expenses),
        operating_profit=as_float(operating_profit),
        total_invoices_count=inv_count,
        average_order_value=as_float(avg_order_val),
        inventory_valuation=as_float(inventory_valuation),
        total_stock_units=as_float(total_stock_units),
        low_stock_products_count=low_stock_count
    )

def get_daily_sales_trend(
    db: Session,
    business_id: int,
    days: int = 14
) -> List[DailySalesPoint]:
    end_date = date.today()
    start_date = end_date - timedelta(days=days - 1)
    start_dt = datetime.combine(start_date, datetime.min.time())

    invoices = db.query(Invoice).filter(
        Invoice.business_id == business_id,
        Invoice.status == InvoiceStatusEnum.COMPLETED,
        Invoice.created_at >= start_dt
    ).all()

    # Aggregate by date
    daily_map: Dict[str, Dict[str, Any]] = {}
    curr = start_date
    while curr <= end_date:
        d_str = curr.strftime("%Y-%m-%d")
        daily_map[d_str] = {"sales": ZERO_MONEY, "cost": ZERO_MONEY, "profit": ZERO_MONEY, "invoices": 0}
        curr += timedelta(days=1)

    for inv in invoices:
        d_str = inv.created_at.strftime("%Y-%m-%d")
        if d_str in daily_map:
            net_inv = money(to_decimal(inv.subtotal) - to_decimal(inv.discount_amount))
            inv_cost = money(inv.total_cost)
            daily_map[d_str]["sales"] += net_inv
            daily_map[d_str]["cost"] += inv_cost
            daily_map[d_str]["profit"] += (net_inv - inv_cost)
            daily_map[d_str]["invoices"] += 1

    result = []
    for d_str, data in sorted(daily_map.items()):
        result.append(DailySalesPoint(
            date=d_str,
            sales=as_float(data["sales"]),
            cost=as_float(data["cost"]),
            profit=as_float(data["profit"]),
            invoices=data["invoices"]
        ))
    return result

def get_product_performance(
    db: Session,
    business_id: int,
    limit: int = 10,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    sort_by: str = "revenue",
) -> List[ProductPerformancePoint]:
    q = (
        db.query(
            InvoiceItem.product_id,
            InvoiceItem.product_name,
            func.sum(InvoiceItem.quantity).label("units_sold"),
            func.sum(InvoiceItem.total_amount).label("revenue"),
            func.sum(InvoiceItem.total_cost).label("cost"),
        )
        .join(Invoice, Invoice.id == InvoiceItem.invoice_id)
        .filter(
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
        )
    )
    if start_date is not None:
        q = q.filter(Invoice.created_at >= datetime.combine(start_date, datetime.min.time()))
    if end_date is not None:
        q = q.filter(Invoice.created_at <= datetime.combine(end_date, datetime.max.time()))

    order_expr = (
        func.sum(InvoiceItem.quantity).desc()
        if sort_by == "units_sold"
        else func.sum(InvoiceItem.total_amount).desc()
    )
    items = (
        q.group_by(InvoiceItem.product_id, InvoiceItem.product_name)
        .order_by(order_expr, func.sum(InvoiceItem.total_amount).desc())
        .limit(limit)
        .all()
    )

    results = []
    for item in items:
        rev = round(float(item.revenue or 0.0), 2)
        cst = round(float(item.cost or 0.0), 2)
        profit = round(rev - cst, 2)
        margin = round((profit / rev * 100.0), 2) if rev > 0 else 0.0
        results.append(ProductPerformancePoint(
            product_id=item.product_id,
            product_name=item.product_name,
            units_sold=round(float(item.units_sold or 0.0), 2),
            revenue=rev,
            cost=cst,
            gross_profit=profit,
            margin_percent=margin
        ))
    return results

def get_category_performance(
    db: Session,
    business_id: int
) -> List[CategoryPerformancePoint]:
    categories = db.query(Category).filter(
        Category.business_id == business_id
    ).all()

    cat_map = {c.id: c.name for c in categories}
    cat_map[None] = "Uncategorized"

    # Query items grouped by product's category_id
    rows = db.query(
        Product.category_id,
        func.sum(InvoiceItem.quantity).label("units_sold"),
        func.sum(InvoiceItem.total_amount).label("revenue")
    ).join(InvoiceItem, InvoiceItem.product_id == Product.id)\
     .join(Invoice, Invoice.id == InvoiceItem.invoice_id)\
     .filter(
        Invoice.business_id == business_id,
        Invoice.status == InvoiceStatusEnum.COMPLETED
    ).group_by(Product.category_id).all()

    total_revenue = sum(float(r.revenue or 0.0) for r in rows)
    results = []
    for r in rows:
        rev = round(float(r.revenue or 0.0), 2)
        pct = round((rev / total_revenue * 100.0), 2) if total_revenue > 0 else 0.0
        results.append(CategoryPerformancePoint(
            category_id=r.category_id,
            category_name=cat_map.get(r.category_id, "General"),
            units_sold=round(float(r.units_sold or 0.0), 2),
            revenue=rev,
            revenue_percentage=pct
        ))
    return results

def get_stock_ageing_report(
    db: Session,
    business_id: int
) -> StockAgeingReportOut:
    today = date.today()
    products = db.query(Product).filter(
        Product.business_id == business_id,
        Product.is_archived == False
    ).all()

    # Pre-fetch latest sale date per product
    latest_sales = db.query(
        InvoiceItem.product_id,
        func.max(Invoice.created_at).label("last_sale")
    ).join(Invoice, Invoice.id == InvoiceItem.invoice_id).filter(
        Invoice.business_id == business_id,
        Invoice.status == InvoiceStatusEnum.COMPLETED
    ).group_by(InvoiceItem.product_id).all()

    last_sale_map = {r.product_id: r.last_sale.date() for r in latest_sales if r.last_sale}

    cohorts_dict = {
        "0-30 Days (Active)": {"count": 0, "units": 0.0, "value": 0.0},
        "31-60 Days (Slow)": {"count": 0, "units": 0.0, "value": 0.0},
        "61-90 Days (Dormant)": {"count": 0, "units": 0.0, "value": 0.0},
        "90+ Days (Dead Stock)": {"count": 0, "units": 0.0, "value": 0.0}
    }

    slow_dead_products = []
    total_dead_stock_value = 0.0

    for p in products:
        units = max(0.0, p.current_stock)
        val = round(units * p.purchase_cost, 2)
        
        last_date = last_sale_map.get(p.id)
        if last_date:
            days_inactive = (today - last_date).days
        else:
            days_inactive = (today - p.created_at.date()).days

        if days_inactive <= 30:
            cohort_key = "0-30 Days (Active)"
            status_str = "ACTIVE"
        elif days_inactive <= 60:
            cohort_key = "31-60 Days (Slow)"
            status_str = "SLOW"
        elif days_inactive <= 90:
            cohort_key = "61-90 Days (Dormant)"
            status_str = "DORMANT"
        else:
            cohort_key = "90+ Days (Dead Stock)"
            status_str = "DEAD"
            total_dead_stock_value += val

        cohorts_dict[cohort_key]["count"] += 1
        cohorts_dict[cohort_key]["units"] += units
        cohorts_dict[cohort_key]["value"] += val

        if status_str in ("SLOW", "DORMANT", "DEAD") and units > 0:
            slow_dead_products.append(StockAgeingProduct(
                product_id=p.id,
                product_name=p.name,
                current_stock=units,
                unit_cost=p.purchase_cost,
                inventory_value=val,
                days_since_last_sale=days_inactive,
                status=status_str
            ))

    cohort_list = [
        StockAgeingCohort(
            cohort_name=k,
            product_count=v["count"],
            total_units=round(v["units"], 2),
            total_tied_up_capital=round(v["value"], 2)
        )
        for k, v in cohorts_dict.items()
    ]

    # Sort slow products by tied up capital descending
    slow_dead_products.sort(key=lambda x: x.inventory_value, reverse=True)

    return StockAgeingReportOut(
        cohorts=cohort_list,
        slow_and_dead_products=slow_dead_products,
        total_dead_stock_value=round(total_dead_stock_value, 2)
    )

def get_gstr1_report(
    db: Session,
    business_id: int,
    start_date: Optional[date] = None,
    end_date: Optional[date] = None
) -> Gstr1ReportOut:
    if not end_date:
        end_date = date.today()
    if not start_date:
        # Default to first day of current month
        start_date = end_date.replace(day=1)

    start_dt = datetime.combine(start_date, datetime.min.time())
    end_dt = datetime.combine(end_date, datetime.max.time())

    # All invoices in this date window
    all_invoices = db.query(Invoice).filter(
        Invoice.business_id == business_id,
        Invoice.created_at >= start_dt,
        Invoice.created_at <= end_dt
    ).order_by(Invoice.id.asc()).all()

    completed_invoices = [inv for inv in all_invoices if inv.status == InvoiceStatusEnum.COMPLETED]
    cancelled_count = sum(1 for inv in all_invoices if inv.status == InvoiceStatusEnum.CANCELLED)

    b2b_list: List[Gstr1B2bItem] = []
    b2cs_dict: Dict[float, Dict[str, Any]] = {}
    hsn_dict: Dict[str, Dict[str, Any]] = {}

    tot_taxable = ZERO_MONEY
    tot_cgst = ZERO_MONEY
    tot_sgst = ZERO_MONEY
    tot_igst = ZERO_MONEY
    tot_tax = ZERO_MONEY
    grand_total = ZERO_MONEY

    first_inv = completed_invoices[0].invoice_number if completed_invoices else None
    last_inv = completed_invoices[-1].invoice_number if completed_invoices else None

    # Load customers strictly within the active business workspace
    cust_ids = [inv.customer_id for inv in completed_invoices if inv.customer_id]
    customers_map = {}
    if cust_ids:
        custs = (
            db.query(Customer)
            .filter(Customer.business_id == business_id, Customer.id.in_(cust_ids))
            .all()
        )
        customers_map = {c.id: c for c in custs}

    for inv in completed_invoices:
        cust = customers_map.get(inv.customer_id) if inv.customer_id else None
        cust_gstin = (cust.gstin.strip() if cust and cust.gstin else None)
        is_b2b = bool(cust_gstin and len(cust_gstin) >= 10)

        inv_taxable = money(to_decimal(inv.subtotal) - to_decimal(inv.discount_amount))
        inv_cgst = money(inv.cgst_amount)
        inv_sgst = money(inv.sgst_amount)
        inv_igst = money(inv.igst_amount)
        inv_total = money(inv.total_amount)

        tot_taxable += inv_taxable
        tot_cgst += inv_cgst
        tot_sgst += inv_sgst
        tot_igst += inv_igst
        tot_tax += money(inv.tax_amount)
        grand_total += inv_total

        if is_b2b:
            b2b_list.append(Gstr1B2bItem(
                invoice_number=inv.invoice_number,
                invoice_date=inv.created_at.strftime("%Y-%m-%d"),
                customer_name=inv.customer_name or (cust.name if cust else None) or "Unknown Customer",
                customer_gstin=cust_gstin,
                taxable_value=as_float(inv_taxable),
                cgst_amount=as_float(inv_cgst),
                sgst_amount=as_float(inv_sgst),
                igst_amount=as_float(inv_igst),
                total_amount=as_float(inv_total)
            ))

        # Process invoice items for B2CS and HSN
        items = db.query(InvoiceItem).filter(InvoiceItem.invoice_id == inv.id).all()
        raw_items_taxable_sum = sum((money(to_decimal(it.total_amount) - to_decimal(it.tax_amount)) for it in items), ZERO_MONEY)
        taxable_scale = (
            (inv_taxable / raw_items_taxable_sum)
            if (raw_items_taxable_sum > ZERO_MONEY and abs(raw_items_taxable_sum - inv_taxable) > Decimal("0.02"))
            else Decimal("1")
        )
        raw_items_total_sum = sum((money(it.total_amount) for it in items), ZERO_MONEY)
        total_scale = (
            (inv_total / raw_items_total_sum)
            if (raw_items_total_sum > ZERO_MONEY and abs(raw_items_total_sum - inv_total) > Decimal("0.02"))
            else Decimal("1")
        )
        for it in items:
            rate = round(float(it.tax_rate_percent or 0.0), 1)
            it_tax = money(it.tax_amount)
            it_tot = money(it.total_amount)
            item_taxable = money((it_tot - it_tax) * taxable_scale)
            item_cgst = money(it_tax / Decimal("2"))
            item_sgst = money(it_tax - item_cgst)
            item_total = money(it_tot * total_scale)

            # B2CS (if not B2B)
            if not is_b2b:
                if rate not in b2cs_dict:
                    b2cs_dict[rate] = {
                        "tax_rate": rate,
                        "taxable_value": ZERO_MONEY,
                        "cgst_amount": ZERO_MONEY,
                        "sgst_amount": ZERO_MONEY,
                        "total_amount": ZERO_MONEY,
                        "invoices": set()
                    }
                b2cs_dict[rate]["taxable_value"] += item_taxable
                b2cs_dict[rate]["cgst_amount"] += item_cgst
                b2cs_dict[rate]["sgst_amount"] += item_sgst
                b2cs_dict[rate]["total_amount"] += item_total
                b2cs_dict[rate]["invoices"].add(inv.id)

            # HSN / Item summary
            item_key = it.product_name.strip()
            if item_key not in hsn_dict:
                hsn_dict[item_key] = {
                    "product_name": it.product_name,
                    "unit": it.unit or "piece",
                    "total_quantity": ZERO_QTY,
                    "tax_rate": rate,
                    "taxable_value": ZERO_MONEY,
                    "cgst_amount": ZERO_MONEY,
                    "sgst_amount": ZERO_MONEY,
                    "total_amount": ZERO_MONEY
                }
            hsn_dict[item_key]["total_quantity"] += qty(it.quantity)
            hsn_dict[item_key]["taxable_value"] += item_taxable
            hsn_dict[item_key]["cgst_amount"] += item_cgst
            hsn_dict[item_key]["sgst_amount"] += item_sgst
            hsn_dict[item_key]["total_amount"] += item_total

    b2cs_list = [
        Gstr1B2csItem(
            tax_rate=v["tax_rate"],
            taxable_value=as_float(v["taxable_value"]),
            cgst_amount=as_float(v["cgst_amount"]),
            sgst_amount=as_float(v["sgst_amount"]),
            total_amount=as_float(v["total_amount"]),
            invoice_count=len(v["invoices"])
        )
        for _, v in sorted(b2cs_dict.items(), key=lambda x: x[0])
    ]

    hsn_list = [
        Gstr1HsnItem(
            product_name=v["product_name"],
            unit=v["unit"],
            total_quantity=as_float(v["total_quantity"], 2),
            tax_rate=v["tax_rate"],
            taxable_value=as_float(v["taxable_value"]),
            cgst_amount=as_float(v["cgst_amount"]),
            sgst_amount=as_float(v["sgst_amount"]),
            total_amount=as_float(v["total_amount"])
        )
        for _, v in sorted(hsn_dict.items(), key=lambda x: x[1]["total_amount"], reverse=True)
    ]

    summary = Gstr1Summary(
        start_date=start_date.strftime("%Y-%m-%d"),
        end_date=end_date.strftime("%Y-%m-%d"),
        total_invoices=len(all_invoices),
        cancelled_invoices=cancelled_count,
        net_invoices=len(completed_invoices),
        first_invoice_number=first_inv,
        last_invoice_number=last_inv,
        total_taxable_value=as_float(tot_taxable),
        total_cgst=as_float(tot_cgst),
        total_sgst=as_float(tot_sgst),
        total_igst=as_float(tot_igst),
        total_tax=as_float(tot_tax),
        grand_total=as_float(grand_total)
    )

    return Gstr1ReportOut(
        summary=summary,
        b2b=b2b_list,
        b2cs=b2cs_list,
        hsn_summary=hsn_list
    )

def export_gstr1_csv_string(report: Gstr1ReportOut, shop_name: str, gstin: Optional[str] = None) -> str:
    output = io.StringIO()
    writer = csv.writer(output)

    # 1. Header Information
    writer.writerow(["GSTR-1 SALES RETURN STATEMENT"])
    writer.writerow(["Legal Entity / Shop Name", shop_name])
    writer.writerow(["GSTIN", gstin or "URP (Unregistered Dealer)"])
    writer.writerow(["Period", f"{report.summary.start_date} to {report.summary.end_date}"])
    writer.writerow([])

    # 2. Executive Summary
    writer.writerow(["=== 1. EXECUTIVE SUMMARY ==="])
    writer.writerow(["Metric", "Value"])
    writer.writerow(["Total Invoices Issued", report.summary.total_invoices])
    writer.writerow(["Cancelled Invoices", report.summary.cancelled_invoices])
    writer.writerow(["Net Valid Invoices", report.summary.net_invoices])
    writer.writerow(["Invoice Range", f"{report.summary.first_invoice_number or 'N/A'} - {report.summary.last_invoice_number or 'N/A'}"])
    writer.writerow(["Total Taxable Value (INR)", f"{report.summary.total_taxable_value:.2f}"])
    writer.writerow(["Total Central Tax CGST (INR)", f"{report.summary.total_cgst:.2f}"])
    writer.writerow(["Total State Tax SGST (INR)", f"{report.summary.total_sgst:.2f}"])
    writer.writerow(["Total Integrated Tax IGST (INR)", f"{report.summary.total_igst:.2f}"])
    writer.writerow(["Total Tax Amount (INR)", f"{report.summary.total_tax:.2f}"])
    writer.writerow(["Grand Total Invoiced (INR)", f"{report.summary.grand_total:.2f}"])
    writer.writerow([])

    # 3. B2CS (Retail Consumer Sales by Tax Rate)
    writer.writerow(["=== 2. B2CS - RETAIL CONSUMER SALES (BY RATE) ==="])
    writer.writerow(["GST Rate (%)", "Taxable Value (INR)", "CGST (INR)", "SGST (INR)", "Total Invoiced (INR)", "Invoice Count"])
    if report.b2cs:
        for r in report.b2cs:
            writer.writerow([
                f"{r.tax_rate}%",
                f"{r.taxable_value:.2f}",
                f"{r.cgst_amount:.2f}",
                f"{r.sgst_amount:.2f}",
                f"{r.total_amount:.2f}",
                r.invoice_count
            ])
    else:
        writer.writerow(["No B2CS sales recorded in this period", "-", "-", "-", "-", "-"])
    writer.writerow([])

    # 4. B2B (Registered Invoices)
    writer.writerow(["=== 3. B2B - REGISTERED BUSINESS INVOICES ==="])
    writer.writerow(["Invoice Number", "Invoice Date", "Customer Name", "Customer GSTIN", "Taxable Value (INR)", "CGST (INR)", "SGST (INR)", "IGST (INR)", "Total Amount (INR)"])
    if report.b2b:
        for b in report.b2b:
            writer.writerow([
                b.invoice_number,
                b.invoice_date,
                b.customer_name,
                b.customer_gstin,
                f"{b.taxable_value:.2f}",
                f"{b.cgst_amount:.2f}",
                f"{b.sgst_amount:.2f}",
                f"{b.igst_amount:.2f}",
                f"{b.total_amount:.2f}"
            ])
    else:
        writer.writerow(["No B2B registered dealer sales recorded in this period", "-", "-", "-", "-", "-", "-", "-", "-"])
    writer.writerow([])

    # 5. HSN / Product-Level Breakdown
    writer.writerow(["=== 4. HSN / PRODUCT-WISE SUMMARY ==="])
    writer.writerow(["Product Name", "Unit", "Qty Sold", "Tax Rate (%)", "Taxable Value (INR)", "CGST (INR)", "SGST (INR)", "Total Amount (INR)"])
    for h in report.hsn_summary:
        writer.writerow([
            h.product_name,
            h.unit,
            f"{h.total_quantity:.2f}",
            f"{h.tax_rate}%",
            f"{h.taxable_value:.2f}",
            f"{h.cgst_amount:.2f}",
            f"{h.sgst_amount:.2f}",
            f"{h.total_amount:.2f}"
        ])
    writer.writerow([])
    writer.writerow(["Generated via SmartStock Retail Platform", datetime.now().strftime("%Y-%m-%d %H:%M:%S")])

    return output.getvalue()


from app.services.gst_report_service import get_gstr3b_report, export_gstr3b_csv_string  # noqa: E402, F401
