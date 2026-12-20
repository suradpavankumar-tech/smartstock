import calendar
import csv
import io
import re
from datetime import date, datetime, time, timedelta
from app.utils_time import utc_now
from decimal import Decimal
from typing import Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session, selectinload

from app.models.invoice import Invoice, InvoiceStatusEnum, SalesReturn, SalesReturnItem
from app.models.purchase import POStatusEnum, PurchaseOrder, PurchaseReceipt
from app.schemas.analytics import Gstr3bItcSummary, Gstr3bOutwardSupplyRow, Gstr3bReportOut
from app.utils.money import HUNDRED, ZERO_MONEY, ZERO_QTY, as_float, money, to_decimal

MONTH_PATTERN = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")


def _parse_gstr3b_month(month_str: Optional[str]) -> tuple[str, date, date]:
    if not month_str or not month_str.strip():
        today = utc_now().date()
        normalized = today.strftime("%Y-%m")
        year, month = today.year, today.month
    else:
        normalized = month_str.strip()
        match = MONTH_PATTERN.fullmatch(normalized)
        if not match:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid month format. Expected YYYY-MM (e.g. 2026-04).",
            )
        year = int(match.group(1))
        month = int(match.group(2))

    last_day = calendar.monthrange(year, month)[1]
    return normalized, date(year, month, 1), date(year, month, last_day)


def get_gstr3b_report(
    db: Session,
    business_id: int,
    month_str: Optional[str] = None,
) -> Gstr3bReportOut:
    """
    Compiles GST GSTR-3B Monthly Summary:
    - Table 3.1: Outward taxable & nil/exempt supplies (net of partial returns on completed invoices)
    - Table 4: Eligible Input Tax Credit (ITC) from received Purchase Orders / GRN receipts
    - Net GST Payable & ITC carry-forward using Decimal ROUND_HALF_UP precision.
    """
    month_label, start_date, end_date = _parse_gstr3b_month(month_str)
    start_dt = datetime.combine(start_date, time.min)
    end_dt = datetime.combine(end_date + timedelta(days=1), time.min)

    invoices = (
        db.query(Invoice)
        .options(selectinload(Invoice.items))
        .filter(
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
            Invoice.created_at >= start_dt,
            Invoice.created_at < end_dt,
        )
        .all()
    )

    taxable_supply_val = ZERO_MONEY
    exempt_supply_val = ZERO_MONEY
    out_cgst = ZERO_MONEY
    out_sgst = ZERO_MONEY
    out_igst = ZERO_MONEY
    taxable_inv_ids: set[int] = set()
    exempt_inv_ids: set[int] = set()

    for inv in invoices:
        items = list(inv.items or [])
        if not items:
            continue

        inv_taxable_target = max(
            ZERO_MONEY,
            money(to_decimal(inv.subtotal) - to_decimal(inv.discount_amount)),
        )
        raw_item_bases = [
            max(
                ZERO_MONEY,
                money(to_decimal(it.quantity) * to_decimal(it.unit_price) - to_decimal(it.discount_amount)),
            )
            for it in items
        ]
        raw_sum = sum(raw_item_bases, ZERO_MONEY)

        inv_igst_total = money(inv.igst_amount)
        inv_cgst_total = money(inv.cgst_amount)
        inv_sgst_total = money(inv.sgst_amount)
        is_igst = inv_igst_total > ZERO_MONEY and inv_cgst_total == ZERO_MONEY

        allocated_running = ZERO_MONEY
        for idx, it in enumerate(items):
            if idx == len(items) - 1:
                line_net = max(ZERO_MONEY, money(inv_taxable_target - allocated_running))
            elif raw_sum > ZERO_MONEY:
                line_net = money(inv_taxable_target * (raw_item_bases[idx] / raw_sum))
                allocated_running = money(allocated_running + line_net)
            else:
                line_net = ZERO_MONEY

            line_tax = money(it.tax_amount)
            line_rate = to_decimal(it.tax_rate_percent)
            if line_tax > ZERO_MONEY or line_rate > ZERO_QTY:
                taxable_supply_val = money(taxable_supply_val + line_net)
                taxable_inv_ids.add(inv.id)
                if is_igst:
                    out_igst = money(out_igst + line_tax)
                else:
                    c_part = money(line_tax / Decimal("2"))
                    s_part = money(line_tax - c_part)
                    out_cgst = money(out_cgst + c_part)
                    out_sgst = money(out_sgst + s_part)
            else:
                exempt_supply_val = money(exempt_supply_val + line_net)
                exempt_inv_ids.add(inv.id)

        # Keep IGST/CGST/SGST aligned if header carried small rounding adjustment
        header_tax_diff = money(
            (inv_cgst_total + inv_sgst_total + inv_igst_total)
            - sum((money(it.tax_amount) for it in items), ZERO_MONEY)
        )
        if header_tax_diff != ZERO_MONEY:
            if is_igst:
                out_igst = money(out_igst + header_tax_diff)
            else:
                c_adj = money(header_tax_diff / Decimal("2"))
                out_cgst = money(out_cgst + c_adj)
                out_sgst = money(out_sgst + (header_tax_diff - c_adj))

    # Deduct partial sales returns on COMPLETED invoices within the month
    returns = (
        db.query(SalesReturn)
        .options(selectinload(SalesReturn.items))
        .join(Invoice, Invoice.id == SalesReturn.invoice_id)
        .filter(
            SalesReturn.business_id == business_id,
            Invoice.business_id == business_id,
            Invoice.status == InvoiceStatusEnum.COMPLETED,
            SalesReturn.created_at >= start_dt,
            SalesReturn.created_at < end_dt,
        )
        .all()
    )

    ret_inv_ids = {r.invoice_id for r in returns if r.invoice_id}
    inv_map: Dict[int, Invoice] = {}
    if ret_inv_ids:
        ret_invoices = (
            db.query(Invoice)
            .options(selectinload(Invoice.items))
            .filter(Invoice.id.in_(ret_inv_ids), Invoice.business_id == business_id)
            .all()
        )
        inv_map = {i.id: i for i in ret_invoices}

    ret_taxable_reduction = ZERO_MONEY
    ret_exempt_reduction = ZERO_MONEY
    ret_cgst_reduction = ZERO_MONEY
    ret_sgst_reduction = ZERO_MONEY
    ret_igst_reduction = ZERO_MONEY

    for sr in returns:
        parent_inv = inv_map.get(sr.invoice_id)
        sr_refund = money(sr.refund_amount)
        if sr_refund <= ZERO_MONEY or not parent_inv:
            continue

        rate_by_prod = {
            it.product_id: to_decimal(it.tax_rate_percent) for it in (parent_inv.items or [])
        }
        sr_items: List[SalesReturnItem] = list(sr.items or [])
        parent_is_igst = (
            money(parent_inv.igst_amount) > ZERO_MONEY
            and money(parent_inv.cgst_amount) == ZERO_MONEY
        )

        # Split return refund proportionally across returned items weighted by item subtotal*(1+rate/100)
        weighted_totals = []
        for sri in sr_items:
            r_pct = rate_by_prod.get(sri.product_id, Decimal("0"))
            gross_est = to_decimal(sri.refund_subtotal) * (Decimal("1") + r_pct / HUNDRED)
            weighted_totals.append((sri, r_pct, max(ZERO_MONEY, gross_est)))

        weight_sum = sum((w[2] for w in weighted_totals), Decimal("0"))
        if weight_sum <= Decimal("0"):
            ret_exempt_reduction = money(ret_exempt_reduction + sr_refund)
            continue

        allocated_ret = ZERO_MONEY
        for idx, (sri, r_pct, wt) in enumerate(weighted_totals):
            if idx == len(weighted_totals) - 1:
                gross_part = max(ZERO_MONEY, money(sr_refund - allocated_ret))
            else:
                gross_part = money(sr_refund * (wt / weight_sum))
                allocated_ret = money(allocated_ret + gross_part)

            divisor = Decimal("1") + (r_pct / HUNDRED)
            taxable_part = money(gross_part / divisor) if divisor > Decimal("0") else gross_part
            tax_part = max(ZERO_MONEY, money(gross_part - taxable_part))
            if r_pct > Decimal("0") and tax_part > ZERO_MONEY:
                ret_taxable_reduction = money(ret_taxable_reduction + taxable_part)
                if parent_is_igst:
                    ret_igst_reduction = money(ret_igst_reduction + tax_part)
                else:
                    c_part = money(tax_part / Decimal("2"))
                    ret_cgst_reduction = money(ret_cgst_reduction + c_part)
                    ret_sgst_reduction = money(ret_sgst_reduction + (tax_part - c_part))
            else:
                ret_exempt_reduction = money(ret_exempt_reduction + taxable_part)

    net_taxable_supply = max(ZERO_MONEY, money(taxable_supply_val - ret_taxable_reduction))
    net_exempt_supply = max(ZERO_MONEY, money(exempt_supply_val - ret_exempt_reduction))
    net_out_cgst = max(ZERO_MONEY, money(out_cgst - ret_cgst_reduction))
    net_out_sgst = max(ZERO_MONEY, money(out_sgst - ret_sgst_reduction))
    net_out_igst = max(ZERO_MONEY, money(out_igst - ret_igst_reduction))
    total_outward_tax = money(net_out_cgst + net_out_sgst + net_out_igst)
    total_outward_value = money(net_taxable_supply + net_exempt_supply)

    # Table 4: Eligible ITC from Purchase Receipts received within the month
    purchase_orders = (
        db.query(PurchaseOrder)
        .options(
            selectinload(PurchaseOrder.items),
            selectinload(PurchaseOrder.receipts).selectinload(PurchaseReceipt.items),
        )
        .filter(
            PurchaseOrder.business_id == business_id,
            PurchaseOrder.status != POStatusEnum.CANCELLED,
        )
        .all()
    )

    eligible_purchase_value = ZERO_MONEY
    cgst_itc = ZERO_MONEY
    sgst_itc = ZERO_MONEY
    igst_itc = ZERO_MONEY
    receipts_count = 0

    for po in purchase_orders:
        po_item_map = {poi.id: poi for poi in (po.items or [])}
        receipts = list(po.receipts or [])
        if receipts:
            for rec in receipts:
                eff_date = rec.received_date or (rec.created_at.date() if rec.created_at else None)
                if not eff_date or eff_date < start_date or eff_date > end_date:
                    continue
                receipts_count += 1
                for ri in rec.items or []:
                    poi = po_item_map.get(ri.purchase_order_item_id)
                    tax_rate = to_decimal(poi.tax_rate_percent) if poi else Decimal("0")
                    line_val = money(to_decimal(ri.quantity_received) * to_decimal(ri.unit_cost))
                    eligible_purchase_value = money(eligible_purchase_value + line_val)
                    if tax_rate > Decimal("0") and line_val > ZERO_MONEY:
                        line_tax = money(line_val * tax_rate / HUNDRED)
                        c_part = money(line_tax / Decimal("2"))
                        s_part = money(line_tax - c_part)
                        cgst_itc = money(cgst_itc + c_part)
                        sgst_itc = money(sgst_itc + s_part)
        elif po.status in (POStatusEnum.COMPLETED, POStatusEnum.PARTIALLY_RECEIVED):
            # Legacy PO received without PurchaseReceipt records
            eff_date = po.received_date or po.order_date
            if eff_date and start_date <= eff_date <= end_date:
                has_qty = False
                for poi in po.items or []:
                    qty_rec = to_decimal(poi.quantity_received)
                    if qty_rec <= Decimal("0"):
                        continue
                    has_qty = True
                    tax_rate = to_decimal(poi.tax_rate_percent)
                    line_val = money(qty_rec * to_decimal(poi.unit_cost))
                    eligible_purchase_value = money(eligible_purchase_value + line_val)
                    if tax_rate > Decimal("0") and line_val > ZERO_MONEY:
                        line_tax = money(line_val * tax_rate / HUNDRED)
                        c_part = money(line_tax / Decimal("2"))
                        s_part = money(line_tax - c_part)
                        cgst_itc = money(cgst_itc + c_part)
                        sgst_itc = money(sgst_itc + s_part)
                if has_qty:
                    receipts_count += 1

    total_itc = money(cgst_itc + sgst_itc + igst_itc)

    net_cgst_payable = max(ZERO_MONEY, money(net_out_cgst - cgst_itc))
    net_sgst_payable = max(ZERO_MONEY, money(net_out_sgst - sgst_itc))
    net_igst_payable = max(ZERO_MONEY, money(net_out_igst - igst_itc))
    net_cash_tax_payable = money(net_cgst_payable + net_sgst_payable + net_igst_payable)
    itc_carry_forward = money(
        max(ZERO_MONEY, cgst_itc - net_out_cgst)
        + max(ZERO_MONEY, sgst_itc - net_out_sgst)
        + max(ZERO_MONEY, igst_itc - net_out_igst)
    )

    table_rows = [
        Gstr3bOutwardSupplyRow(
            section="3.1(a) Outward taxable supplies",
            taxable_value=as_float(net_taxable_supply),
            cgst_amount=as_float(net_out_cgst),
            sgst_amount=as_float(net_out_sgst),
            igst_amount=as_float(net_out_igst),
            total_tax=as_float(total_outward_tax),
            invoice_count=len(taxable_inv_ids),
        ),
        Gstr3bOutwardSupplyRow(
            section="3.1(c) Nil rated / exempted supplies",
            taxable_value=as_float(net_exempt_supply),
            cgst_amount=0.0,
            sgst_amount=0.0,
            igst_amount=0.0,
            total_tax=0.0,
            invoice_count=len(exempt_inv_ids),
        ),
    ]

    return Gstr3bReportOut(
        month=month_label,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        table_3_1_outward=table_rows,
        outward_taxable_value=as_float(total_outward_value),
        outward_cgst=as_float(net_out_cgst),
        outward_sgst=as_float(net_out_sgst),
        outward_igst=as_float(net_out_igst),
        total_outward_tax=as_float(total_outward_tax),
        table_4_itc=Gstr3bItcSummary(
            eligible_purchase_value=as_float(eligible_purchase_value),
            cgst_itc=as_float(cgst_itc),
            sgst_itc=as_float(sgst_itc),
            igst_itc=as_float(igst_itc),
            total_itc=as_float(total_itc),
            purchase_receipts_count=receipts_count,
        ),
        net_cgst_payable=as_float(net_cgst_payable),
        net_sgst_payable=as_float(net_sgst_payable),
        net_igst_payable=as_float(net_igst_payable),
        net_cash_tax_payable=as_float(net_cash_tax_payable),
        itc_carry_forward=as_float(itc_carry_forward),
        notes="Outward GST net of partial returns; ITC derived from received PO goods (GRNs) in the selected month.",
    )


def export_gstr3b_csv_string(
    report: Gstr3bReportOut,
    shop_name: str,
    gstin: Optional[str] = None,
) -> str:
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow(["SMARTSTOCK GSTR-3B MONTHLY TAX SUMMARY"])
    writer.writerow(["Business Name", shop_name])
    writer.writerow(["GSTIN", gstin or "UNREGISTERED / RETAIL"])
    writer.writerow(["Return Period (Month)", report.month])
    writer.writerow(["Date Range", f"{report.start_date} to {report.end_date}"])
    writer.writerow([])

    writer.writerow(["TABLE 3.1 - OUTWARD SUPPLIES (NET OF RETURNS)"])
    writer.writerow(["Nature of Supplies", "Taxable Value (INR)", "CGST (INR)", "SGST (INR)", "IGST (INR)", "Total Tax (INR)", "Invoices"])
    for row in report.table_3_1_outward:
        writer.writerow([
            row.section,
            f"{row.taxable_value:.2f}",
            f"{row.cgst_amount:.2f}",
            f"{row.sgst_amount:.2f}",
            f"{row.igst_amount:.2f}",
            f"{row.total_tax:.2f}",
            row.invoice_count,
        ])
    writer.writerow([
        "Total Outward Supplies",
        f"{report.outward_taxable_value:.2f}",
        f"{report.outward_cgst:.2f}",
        f"{report.outward_sgst:.2f}",
        f"{report.outward_igst:.2f}",
        f"{report.total_outward_tax:.2f}",
        "",
    ])
    writer.writerow([])

    writer.writerow(["TABLE 4 - ELIGIBLE INPUT TAX CREDIT (ITC)"])
    writer.writerow(["Purchase Receipts Count", report.table_4_itc.purchase_receipts_count])
    writer.writerow(["Eligible Purchase Value (INR)", f"{report.table_4_itc.eligible_purchase_value:.2f}"])
    writer.writerow(["CGST ITC (INR)", f"{report.table_4_itc.cgst_itc:.2f}"])
    writer.writerow(["SGST ITC (INR)", f"{report.table_4_itc.sgst_itc:.2f}"])
    writer.writerow(["IGST ITC (INR)", f"{report.table_4_itc.igst_itc:.2f}"])
    writer.writerow(["Total Eligible ITC (INR)", f"{report.table_4_itc.total_itc:.2f}"])
    writer.writerow([])

    writer.writerow(["TABLE 6 - NET TAX PAYABLE IN CASH"])
    writer.writerow(["Net CGST Payable (INR)", f"{report.net_cgst_payable:.2f}"])
    writer.writerow(["Net SGST Payable (INR)", f"{report.net_sgst_payable:.2f}"])
    writer.writerow(["Net IGST Payable (INR)", f"{report.net_igst_payable:.2f}"])
    writer.writerow(["Total Net Cash Tax Payable (INR)", f"{report.net_cash_tax_payable:.2f}"])
    writer.writerow(["Excess ITC Carry-Forward (INR)", f"{report.itc_carry_forward:.2f}"])

    return output.getvalue()
