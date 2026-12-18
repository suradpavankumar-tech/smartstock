from __future__ import annotations

import json
from typing import Any, Callable, Dict, List, Optional, Tuple
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.dependencies import TenantContext
from app.models.ai import AIDocument
from app.models.purchase import Supplier
from app.schemas.ai_ultra import AIActionShortcut, AIChartPoint, AIChartSpec, AIKpiMetric, AITableSpec
from app.services.recommendation_service import calculate_reorder_recommendations
from app.smartstock_ai.forecasting.predictive_service import get_comprehensive_predictive_snapshot
from app.smartstock_ai.handlers.shared import (
    TurnState,
    _L,
    approval_to_out,
    match_product_from_text,
    run_parallel_stage1,
    select_best_supplier_and_cost,
)
from app.smartstock_ai.monitoring.proactive_engine import build_daily_briefing
from app.smartstock_ai.multimodal.language_engine import localize_restriction_notice, translate_text
from app.smartstock_ai.security.guard import is_tool_allowed
from app.smartstock_ai.tools.read_tools import (
    tool_audit_and_anomalies,
    tool_cash_till_status,
    tool_expiring_batches,
    tool_financial_pnl,
    tool_gstr1_summary,
    tool_inventory_lookup,
    tool_khata_receivables,
    tool_margin_and_working_capital,
    tool_profit_drop_investigation,
    tool_sales_summary,
    tool_supplier_price_comparison,
)
from app.smartstock_ai.tools.write_tools import build_document_import_draft, build_purchase_order_approval_draft


def handle_multi_task_orchestration(state: TurnState) -> None:
    db = state.db
    ctx = state.ctx
    trace = state.trace
    role = state.role
    eff_lang = state.eff_lang
    bid = state.bid
    is_deep = state.is_deep
    compound_tasks = state.compound_tasks

    sections: List[str] = []
    denied_sections: List[str] = []
    pred_cache: Optional[Dict[str, Any]] = None
    sup_cache: Optional[Dict[str, Any]] = None
    inv_cache: Optional[Dict[str, Any]] = None

    clean_q_low = state.clean_query.lower()
    norm_q_low = state.normalized_q.lower()
    days = 7 if ("week" in norm_q_low and "next week" not in norm_q_low or "ವಾರ" in state.clean_query) else (1 if ("today" in clean_q_low or "ಇಂದು" in state.clean_query or "ಇಂದಿನ" in state.clean_query or "ಇವತ್ತು" in state.clean_query or "ivattu" in clean_q_low) else 30)
    is_compare = any(k in norm_q_low for k in ["yesterday", "compare", "prior day", "ನಿನ್ನೆ", "ನಿನ್ನೆಯ", "कल से"])
    s_period = "today" if (is_compare or any(w in clean_q_low for w in ["today", "ivattu", "evattu", "ಇಂದು", "ಇವತ್ತು", "ಇವತ್ತಿನ", "aaj", "आज"])) else ("week" if ("week" in norm_q_low and "next week" not in norm_q_low) else "month")
    s_explicit_prod = match_product_from_text(db, bid, state.clean_query)
    s_target_pid = s_explicit_prod.id if s_explicit_prod else (state.prev_ctx.get("last_product_id") if is_compare else None)

    stage1_specs: List[Tuple[str, str, str, str, Callable[[Session, TenantContext], Any], Dict[str, Any]]] = []
    if "profit_drop" in compound_tasks:
        stage1_specs.append(("profit_drop", "FinancialAnalysisAgent", "profit_drop_investigation", "Period-over-Period P&L Decomposition", lambda d, c: tool_profit_drop_investigation(d, c), {}))
    elif "financial_pnl" in compound_tasks:
        stage1_specs.append(("financial_pnl", "FinancialAnalysisAgent", "financial_pnl", "Financial P&L Summary", lambda d, c, dy=days: tool_financial_pnl(d, c, days=dy), {"days": days}))

    if "sales_summary" in compound_tasks:
        stage1_specs.append(("sales_summary", "SalesIntelligenceAgent", "sales_summary", "Sales & Top-Seller Analytics", lambda d, c, per=s_period, pd_id=s_target_pid: tool_sales_summary(d, c, period=per, product_id=pd_id), {"period": s_period, "product_id": s_target_pid}))

    if "working_capital" in compound_tasks:
        stage1_specs.append(("working_capital", "BusinessStrategyAgent", "working_capital_analysis", "Margins & Working Capital Audit", lambda d, c: tool_margin_and_working_capital(d, c), {}))

    if "replenishment_po" in compound_tasks:
        stage1_specs.extend([
            ("inventory_lookup", "InventoryIntelligenceAgent", "inventory_lookup", "Inventory Stock Inspection", lambda d, c: tool_inventory_lookup(d, c), {}),
            ("demand_forecasting", "ForecastingAgent", "demand_forecasting", "Sales Velocity & Stockout Forecast", lambda d, c: get_comprehensive_predictive_snapshot(d, c.business.id), {}),
            ("reorder_recommendations", "PurchaseManagementAgent", "reorder_recommendations", "Calculate Reorder Quantities", lambda d, c: calculate_reorder_recommendations(d, c.business.id, all_items=True), {}),
            ("supplier_price_comparison", "SupplierIntelligenceAgent", "supplier_price_comparison", "Check Suppliers & Lead Times", lambda d, c: tool_supplier_price_comparison(d, c), {}),
        ])
    else:
        if "supplier" in compound_tasks:
            stage1_specs.append(("supplier_price_comparison", "SupplierIntelligenceAgent", "supplier_price_comparison", "Supplier Cost Benchmark", lambda d, c: tool_supplier_price_comparison(d, c), {}))
        if "forecast" in compound_tasks:
            stage1_specs.append(("demand_forecasting", "ForecastingAgent", "demand_forecasting", "Forecasting", lambda d, c: get_comprehensive_predictive_snapshot(d, c.business.id), {}))
        if "inventory_lookup" in compound_tasks:
            stage1_specs.append(("inventory_lookup", "InventoryIntelligenceAgent", "inventory_lookup", "Catalog Lookup", lambda d, c, qt=state.clean_query: tool_inventory_lookup(d, c, query_text=qt), {"query": state.clean_query[:80]}))

    if "khata" in compound_tasks:
        stage1_specs.append(("khata", "CustomerIntelligenceAgent", "khata_receivables", "Inspect Customer Khata Ledger", lambda d, c: tool_khata_receivables(d, c), {}))
    if "expiry" in compound_tasks:
        stage1_specs.append(("expiry", "InventoryIntelligenceAgent", "expiring_batches", "Scan Batches", lambda d, c: tool_expiring_batches(d, c, days_ahead=30), {}))
    if "cash_till" in compound_tasks:
        stage1_specs.append(("cash_till", "FinancialAnalysisAgent", "cash_till_status", "Cash Register", lambda d, c: tool_cash_till_status(d, c), {}))
    if "gstr1" in compound_tasks:
        stage1_specs.append(("gstr1", "FinancialAnalysisAgent", "gstr1_summary", "GSTR-1 Summary", lambda d, c: tool_gstr1_summary(d, c), {}))
    if "audit" in compound_tasks:
        stage1_specs.append(("audit", "ReportingAgent", "audit_anomalies", "Audit Trail", lambda d, c: tool_audit_and_anomalies(d, c), {}))

    s1 = run_parallel_stage1(db, ctx, trace, role, stage1_specs, allow_parallel=state.allow_parallel_db)

    if "document" in compound_tasks:
        if not is_tool_allowed(role, "document_analysis"):
            trace.run_tool("DocumentIntelligenceAgent", "document_analysis", "Analyze Uploaded Document", role, lambda: None)
            denied_sections.append(_L(eff_lang, "Document Analysis & Supplier Bills", "ದಾಖಲೆ ವಿಶ್ಲೇಷಣೆ", "दस्तावेज़ विश्लेषण"))
        else:
            doc = db.query(AIDocument).filter(AIDocument.id == state.document_id, AIDocument.business_id == bid).first() if state.document_id else db.query(AIDocument).filter(AIDocument.business_id == bid).order_by(desc(AIDocument.created_at)).first()
            if doc:
                extracted = json.loads(doc.extracted_json or "{}")
                state.verified_dict["document"] = {"filename": doc.filename, "document_type": doc.document_type, "extracted": extracted}
                trace.add_agent("DocumentIntelligenceAgent", f"Parsed '{doc.filename}' ({extracted.get('items_count', 0)} line items).")
                sections.append(_L(
                    eff_lang,
                    f"**Document (`{doc.filename}`):** Parsed **{extracted.get('items_count', 0)}** item(s) ({extracted.get('matched_items_count', 0)} matched).",
                    f"**ದಾಖಲೆ (`{doc.filename}`):** **{extracted.get('items_count', 0)}** ವಸ್ತುಗಳು ({extracted.get('matched_items_count', 0)} ಹೊಂದಾಣಿಕೆ).",
                    f"**दस्तावेज़ (`{doc.filename}`):** **{extracted.get('items_count', 0)}** आइटम।",
                ))
                lines = extracted.get("line_items", [])
                if is_deep and lines:
                    state.tables.append(
                        AITableSpec(
                            table_id="multi_doc_items",
                            title=f"{_L(eff_lang, 'Extracted Items', 'ಫೈಲ್ ವಿವರ', 'आइटम')} — {doc.filename}",
                            columns=[_L(eff_lang, "Line Item", "ವಸ್ತು", "आइटम"), _L(eff_lang, "Qty", "ಪ್ರಮಾಣ", "मात्रा"), _L(eff_lang, "Unit Cost", "ದರ", "दर"), _L(eff_lang, "Matched SKU", "ಹೊಂದಾಣಿಕೆ", "मैच")],
                            rows=[[l.get("item_name", ""), str(l.get("quantity", 0)), f"₹{float(l.get('unit_cost', 0)):,.2f}", l.get("matched_product_name") or "Unmatched"] for l in lines[:8]],
                        )
                    )
                if ("import" in clean_q_low or state.mode == "AGENT") and is_tool_allowed(role, "IMPORT_DOCUMENT_ITEMS") and extracted.get("matched_items_count", 0) > 0:
                    appr = build_document_import_draft(db, ctx, document=doc, extracted=extracted, conversation_id=state.conv.id, task_id=state.task.id)
                    if appr:
                        state.approval_ids.append(appr.id)
                        state.verified_dict.setdefault("approvals", []).append(approval_to_out(appr).model_dump())

    if "profit_drop" in compound_tasks:
        ok, pnl_cmp = s1.get("profit_drop", (False, None))
        if not ok:
            denied_sections.append(_L(eff_lang, "Financial Profit & Margin Analysis", "ಲಾಭ ಮತ್ತು ಮಾರ್ಜಿನ್ ವಿಶ್ಲೇಷಣೆ", "मुनाफा विश्लेषण"))
        else:
            state.verified_dict["profit_comparison"] = pnl_cmp
            c, p, d = pnl_cmp["current"], pnl_cmp["previous"], pnl_cmp["deltas"]
            trace.add_agent("FinancialAnalysisAgent", f"Analyzed P&L across {pnl_cmp['comparison_label']}.")
            if is_deep:
                state.kpis.append(AIKpiMetric(label=_L(eff_lang, "Operating Profit", "ನಿವ್ವಳ ಲಾಭ", "शुद्ध मुनाफा"), value=f"₹{c['operating_profit']:,.2f}", delta=f"{d['operating_profit_delta']:+,.2f}", tone="positive" if d["operating_profit_delta"] >= 0 else "critical"))
                state.kpis.append(AIKpiMetric(label=_L(eff_lang, "Net Sales", "ನಿವ್ವಳ ಮಾರಾಟ", "कुल बिक्री"), value=f"₹{c['net_sales']:,.2f}", delta=f"{c['gross_margin_percent']:.1f}%", tone="info"))
                state.charts.append(
                    AIChartSpec(
                        chart_id="multi_pnl_compare",
                        title=_L(eff_lang, f"Revenue & Profit ({pnl_cmp['comparison_label']})", f"ಮಾರಾಟ ಮತ್ತು ಲಾಭ ({pnl_cmp['comparison_label']})", f"बिक्री और मुनाफा ({pnl_cmp['comparison_label']})"),
                        chart_type="bar",
                        unit_prefix="₹",
                        series_label=_L(eff_lang, "Current", "ಈಗಿನ", "वर्तमान"),
                        secondary_label=_L(eff_lang, "Previous", "ಹಿಂದಿನ", "पिछला"),
                        points=[
                            AIChartPoint(label=_L(eff_lang, "Net Sales", "ಮಾರಾಟ", "बिक्री"), value=c["net_sales"], secondary_value=p["net_sales"], color="#7DD3FC"),
                            AIChartPoint(label=_L(eff_lang, "OpEx", "ವೆಚ್ಚ", "खर्च"), value=c["operating_expenses"], secondary_value=p["operating_expenses"], color="#FBBF24"),
                            AIChartPoint(label=_L(eff_lang, "Op. Profit", "ಲಾಭ", "मुनाफा"), value=c["operating_profit"], secondary_value=p["operating_profit"], color="#5EEAD4"),
                        ],
                    )
                )
            top_drv = translate_text(pnl_cmp["drivers"][0], eff_lang) if pnl_cmp["drivers"] else ""
            sections.append(_L(
                eff_lang,
                f"**Profit Change:** Operating profit is **₹{c['operating_profit']:,.2f}** (**{d['operating_profit_delta']:+,.2f}** vs prior ₹{p['operating_profit']:,.2f}; {top_drv})",
                f"**ಲಾಭದ ಬದಲಾವಣೆ:** ನಿವ್ವಳ ಲಾಭ **₹{c['operating_profit']:,.2f}** (ಹಿಂದೆ ₹{p['operating_profit']:,.2f} · **{d['operating_profit_delta']:+,.2f}**; {top_drv})",
                f"**मुनाफा बदलाव:** शुद्ध मुनाफा **₹{c['operating_profit']:,.2f}** (**{d['operating_profit_delta']:+,.2f}**)।",
            ))
    elif "financial_pnl" in compound_tasks:
        ok, pnl = s1.get("financial_pnl", (False, None))
        if not ok:
            denied_sections.append(_L(eff_lang, "Sales & Operating Profit Summary", "ಮಾರಾಟ ಮತ್ತು ಲಾಭದ ವರದಿ", "बिक्री व मुनाफा"))
        else:
            state.verified_dict["financial_pnl"] = pnl
            trace.add_agent("FinancialAnalysisAgent", f"Computed P&L across {pnl['start_date']} to {pnl['end_date']}.")
            if is_deep:
                state.kpis.append(AIKpiMetric(label=_L(eff_lang, f"Net Sales ({days}d)", f"ಮಾರಾಟ ({days}ದಿನ)", f"बिक्री ({days}दिन)"), value=f"₹{pnl['net_sales']:,.2f}", delta=f"{pnl['invoices_count']} bills", tone="info"))
                state.kpis.append(AIKpiMetric(label=_L(eff_lang, "Operating Profit", "ನಿವ್ವಳ ಲಾಭ", "शुद्ध मुनाफा"), value=f"₹{pnl['operating_profit']:,.2f}", delta=f"{pnl['gross_margin_percent']:.1f}%", tone="positive" if pnl["operating_profit"] >= 0 else "critical"))
                if pnl["daily_trend"]:
                    state.charts.append(
                        AIChartSpec(
                            chart_id="multi_daily_sales",
                            title=_L(eff_lang, f"Daily Sales vs Gross Profit ({len(pnl['daily_trend'])}d)", f"ದೈನಂದಿನ ಮಾರಾಟ ಮತ್ತು ಲಾಭ ({len(pnl['daily_trend'])} ದಿನ)", f"दैनिक बिक्री और मुनाफा ({len(pnl['daily_trend'])} दिन)"),
                            chart_type="line",
                            unit_prefix="₹",
                            series_label=_L(eff_lang, "Net Sales", "ಮಾರಾಟ", "बिक्री"),
                            secondary_label=_L(eff_lang, "Gross Profit", "ಒಟ್ಟು ಲಾಭ", "मुनाफा"),
                            points=[AIChartPoint(label=pt["date"][5:], value=pt["sales"], secondary_value=pt["profit"]) for pt in pnl["daily_trend"][-14:]],
                        )
                    )
            sections.append(_L(
                eff_lang,
                f"**Sales & Profit ({days}d):** Net sales **₹{pnl['net_sales']:,.2f}** ({pnl['invoices_count']} bill(s)), gross profit **₹{pnl['gross_profit']:,.2f}**, expenses ₹{pnl['operating_expenses']:,.2f}, net profit **₹{pnl['operating_profit']:,.2f}**.",
                f"**ಮಾರಾಟ ಮತ್ತು ಲಾಭ ({days} ದಿನ):** ನಿವ್ವಳ ಮಾರಾಟ **₹{pnl['net_sales']:,.2f}** ({pnl['invoices_count']} ಬಿಲ್), ಒಟ್ಟು ಲಾಭ **₹{pnl['gross_profit']:,.2f}**, ವೆಚ್ಚ ₹{pnl['operating_expenses']:,.2f}, ನಿವ್ವಳ ಲಾಭ **₹{pnl['operating_profit']:,.2f}**.",
                f"**बिक्री व मुनाफा ({days} दिन):** कुल बिक्री **₹{pnl['net_sales']:,.2f}** ({pnl['invoices_count']} बिल), शुद्ध मुनाफा **₹{pnl['operating_profit']:,.2f}**।",
            ))

    if "sales_summary" in compound_tasks:
        ok_s, ss = s1.get("sales_summary", (False, None))
        if not ok_s:
            denied_sections.append(_L(eff_lang, "POS Sales Summary", "ಮಾರಾಟ ವರದಿ", "बिक्री सारांश"))
        else:
            state.verified_dict["sales_summary"] = ss
            t_info = ss["today"]
            top_t = ss["today_top_by_qty"]
            top_o = ss["overall_top_by_qty"]
            trace.add_agent("SalesIntelligenceAgent", f"Summarized POS sales (today ₹{t_info['net_sales']:,.2f}, {t_info['invoices_count']} bills).")
            lead = top_t[0] if (s_period == "today" and top_t) else (top_o[0] if top_o else None)
            lead_txt = f"; top seller **{lead['product_name']}** ({lead['units_sold']:g} {lead.get('unit', 'unit')})" if lead else ""
            lead_txt_kn = f"; ಅಗ್ರ ವಸ್ತು **{lead['product_name']}**" if lead else ""
            sections.append(_L(
                eff_lang,
                f"**POS Sales:** Today **₹{t_info['net_sales']:,.2f}** ({t_info['invoices_count']} bill(s)){lead_txt}.",
                f"**ಮಾರಾಟ ವಿವರ:** ಇಂದು **₹{t_info['net_sales']:,.2f}** ({t_info['invoices_count']} ಬಿಲ್){lead_txt_kn}.",
                f"**बिक्री:** आज **₹{t_info['net_sales']:,.2f}** ({t_info['invoices_count']} बिल)।",
            ))

    if "working_capital" in compound_tasks:
        ok_wc, wc = s1.get("working_capital", (False, None))
        if not ok_wc:
            denied_sections.append(_L(eff_lang, "Working Capital & Unit Margin Audit", "ದುಡಿಯುವ ಬಂಡವಾಳ", "कार्यशील पूंजी"))
        else:
            state.verified_dict["working_capital"] = wc
            trace.add_agent("BusinessStrategyAgent", f"Evaluated ₹{wc['total_working_capital_tied']:,.2f} working capital.")
            top_m = wc["highest_margin_catalog_skus"][0] if wc["highest_margin_catalog_skus"] else None
            if is_deep:
                state.kpis.append(AIKpiMetric(label=_L(eff_lang, "Working Capital Tied", "ದುಡಿಯುವ ಬಂಡವಾಳ", "फँसी पूंजी"), value=f"₹{wc['total_working_capital_tied']:,.2f}", tone="neutral"))
            sections.append(_L(
                eff_lang,
                f"**Margins & Working Capital:** Total tied capital **₹{wc['total_working_capital_tied']:,.2f}** (dead stock ₹{wc['dead_stock_value']:,.2f})" + (f"; top margin **{top_m['product_name']}** ({top_m['margin_percent']:.1f}%)." if top_m else "."),
                f"**ಮಾರ್ಜಿನ್ ಮತ್ತು ಬಂಡವಾಳ:** ಒಟ್ಟು ಬಂಡವಾಳ **₹{wc['total_working_capital_tied']:,.2f}** (ನಿಷ್ಕ್ರಿಯ ಸ್ಟಾಕ್ ₹{wc['dead_stock_value']:,.2f})" + (f"; ಗರಿಷ್ಠ ಮಾರ್ಜಿನ್ **{top_m['product_name']}** ({top_m['margin_percent']:.1f}%)." if top_m else "."),
                f"**मार्जिन व पूंजी:** कुल पूंजी **₹{wc['total_working_capital_tied']:,.2f}**।",
            ))

    if "replenishment_po" in compound_tasks:
        ok_inv, inv = s1.get("inventory_lookup", (False, None))
        ok_fc, pred = s1.get("demand_forecasting", (False, None))
        ok_rec, reorders = s1.get("reorder_recommendations", (False, None))
        ok_sup, sup = s1.get("supplier_price_comparison", (False, None))
        if ok_inv:
            inv_cache = inv
            state.verified_dict["inventory_lookup"] = inv
        if ok_fc and pred:
            pred_cache = pred
            state.verified_dict["demand_forecasting"] = pred
        if ok_sup and sup:
            sup_cache = sup
            state.verified_dict["supplier_comparison"] = sup

        wants_po = any(
            k in norm_q_low
            for k in [
                "prepare a purchase", "prepare purchase", "purchase draft", "draft purchase",
                "draft po", "create po", "create purchase order", "prepare po", "order them",
                "reorder draft", "place order", "restock draft",
            ]
        )

        if ok_inv and ok_rec:
            needs_reorder = [r for r in reorders if r.needs_reorder]
            default_sup = db.query(Supplier).filter(Supplier.business_id == bid).first()
            resolved_plan: List[Tuple[Any, Optional[int], str, float, float]] = []
            for r in needs_reorder:
                best_sid, best_sname, best_cost = select_best_supplier_and_cost(
                    r,
                    sup if ok_sup else None,
                    default_sup.id if default_sup else None,
                    default_sup.name if default_sup else "",
                )
                line_est = round(float(r.recommended_order_qty) * best_cost, 2)
                resolved_plan.append((r, best_sid, best_sname, best_cost, line_est))

            est_total_po = round(sum(x[4] for x in resolved_plan), 2)
            state.verified_dict["reorder_recommendations"] = [
                {
                    **r.model_dump(),
                    "selected_supplier_id": sid,
                    "selected_supplier_name": sname,
                    "selected_unit_cost": ucost,
                    "selected_estimated_cost": line_cost,
                }
                for r, sid, sname, ucost, line_cost in resolved_plan
            ]
            state.verified_dict["est_total_po"] = est_total_po

            trace.add_agent("InventoryIntelligenceAgent", f"Checked {inv['total_skus']} SKUs ({inv['low_stock_count']} low).")
            trace.add_agent("SalesIntelligenceAgent", "Calculated recent SKU daily sales velocity.")
            trace.add_agent("ForecastingAgent", f"Detected {pred['stockout_within_7d_count'] if pred else 0} <7d stockout risk SKU(s).")
            trace.add_agent("PurchaseManagementAgent", f"Computed order quantities for {len(needs_reorder)} SKU(s).")
            if sup:
                trace.add_agent("SupplierIntelligenceAgent", f"Mapped {sup['suppliers_count']} supplier(s) & best historical quotes.")

            if is_deep:
                state.kpis.append(AIKpiMetric(label=_L(eff_lang, "Low-Stock Items", "ಕಡಿಮೆ ಸ್ಟಾಕ್", "कम स्टॉक"), value=str(len(needs_reorder)), delta=f"₹{est_total_po:,.0f}", tone="warning" if needs_reorder else "positive"))
                if needs_reorder:
                    state.tables.append(
                        AITableSpec(
                            table_id="multi_reorder_plan",
                            title=_L(eff_lang, "Items Needing Restock", "ಮರುಖರೀದಿ ಬೇಕಾದ ವಸ್ತುಗಳು", "रीस्टॉक आइटम"),
                            columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Stock", "ಸ್ಟಾಕ್", "स्टॉक"), _L(eff_lang, "Velocity/d", "ದಿನದ ವೇಗ", "बिक्री/दिन"), _L(eff_lang, "Order Qty", "ಆರ್ಡರ್", "ऑर्डर"), _L(eff_lang, "Est. Cost", "ವೆಚ್ಚ", "लागत"), _L(eff_lang, "Supplier", "ಸರಬರಾಜುದಾರ", "सप्लायर")],
                            rows=[[r.product_name, f"{r.current_stock:g} {r.unit}", f"{r.avg_daily_demand:.1f}/d", f"{r.recommended_order_qty:g} {r.unit}", f"₹{line_cost:,.2f}", sname] for r, _, sname, _, line_cost in resolved_plan[:10]],
                        )
                    )

            created_count = 0
            chosen_suppliers: List[str] = []
            if (wants_po or state.mode == "AGENT") and needs_reorder:
                if not is_tool_allowed(role, "CREATE_PURCHASE_ORDER"):
                    trace.run_tool("PurchaseManagementAgent", "CREATE_PURCHASE_ORDER", "Create Purchase Draft", role, lambda: None, is_mutating=True)
                    denied_sections.append(_L(eff_lang, "Creating Purchase Order Drafts", "ಖರೀದಿ ಆರ್ಡರ್ ತಯಾರಿ", "Purchase Order बनाना"))
                else:
                    grouped: Dict[int, List[Dict[str, Any]]] = {}
                    for r, best_sid, best_sname, best_cost, _ in resolved_plan[:15]:
                        if best_sid:
                            if best_sname:
                                chosen_suppliers.append(best_sname)
                            grouped.setdefault(best_sid, []).append({
                                "product_id": r.product_id, "quantity_ordered": r.recommended_order_qty,
                                "unit_cost": best_cost, "tax_rate_percent": 0.0,
                            })
                    for sid, po_items in grouped.items():
                        ok_d, appr = trace.run_tool(
                            "PurchaseManagementAgent", "CREATE_PURCHASE_ORDER", f"Prepare PO Draft (Supplier #{sid})", role,
                            lambda s=sid, it=po_items: build_purchase_order_approval_draft(
                                db, ctx, supplier_id=s, items=it,
                                notes="Prepared by SmartStock AI multi-task orchestration",
                                conversation_id=state.conv.id, task_id=state.task.id,
                                language=eff_lang,
                            ),
                            args_preview={"supplier_id": sid, "items_count": len(po_items)}, is_mutating=True,
                        )
                        if ok_d and appr:
                            state.approval_ids.append(appr.id)
                            state.verified_dict.setdefault("approvals", []).append(approval_to_out(appr).model_dump())
                            created_count += 1

            if created_count > 0:
                sku_names = ", ".join(r.product_name for r in needs_reorder[:3])
                sup_names = ", ".join(dict.fromkeys(chosen_suppliers[:3]))
                via_en = f" via **{sup_names}**" if sup_names else ""
                via_kn = f" (**{sup_names}**)" if sup_names else ""
                sections.append(_L(
                    eff_lang,
                    f"**Low Stock & Purchase Draft:** Found **{len(needs_reorder)}** low-stock item(s) ({sku_names}) and prepared **{created_count} PO draft(s)**{via_en} totaling **₹{est_total_po:,.2f}** below.",
                    f"**ಕಡಿಮೆ ಸ್ಟಾಕ್ ಮತ್ತು ಖರೀದಿ ಡ್ರಾಫ್ಟ್:** **{len(needs_reorder)}** ವಸ್ತುಗಳಿಗೆ ({sku_names}){via_kn} ಒಟ್ಟು **₹{est_total_po:,.2f}** ಮೌಲ್ಯದ **{created_count} PO ಡ್ರಾಫ್ಟ್** ಸಿದ್ಧವಾಗಿದೆ.",
                    f"**कम स्टॉक व PO ड्राफ्ट:** **{len(needs_reorder)}** कम स्टॉक आइटम ({sku_names}) के लिए **₹{est_total_po:,.2f}** का **{created_count} PO ड्राफ्ट** तैयार है।",
                ))
            elif needs_reorder:
                sku_names = ", ".join(r.product_name for r in needs_reorder[:3])
                sections.append(_L(
                    eff_lang,
                    f"**Low Stock:** **{len(needs_reorder)}** SKU(s) need restock ({sku_names}; est. ₹{est_total_po:,.2f}).",
                    f"**ಕಡಿಮೆ ಸ್ಟಾಕ್:** **{len(needs_reorder)}** ವಸ್ತುಗಳಿಗೆ ({sku_names}) ಮರುಖರೀದಿ ಅಗತ್ಯ (ಅಂದಾಜು ₹{est_total_po:,.2f}).",
                    f"**कम स्टॉक:** **{len(needs_reorder)}** आइटम ({sku_names}) कम हैं (अनुमान ₹{est_total_po:,.2f})।",
                ))
                state.actions.append(AIActionShortcut(label=_L(eff_lang, "Prepare Purchase Draft", "ಖರೀದಿ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "PO ड्राफ्ट बनाओ"), prompt="Prepare a purchase draft for low stock products"))
            else:
                sections.append(_L(
                    eff_lang,
                    f"**Stock Health:** All **{inv['total_skus']}** SKUs are well stocked.",
                    f"**ಸ್ಟಾಕ್ ಸ್ಥಿತಿ:** ಎಲ್ಲಾ **{inv['total_skus']}** ವಸ್ತುಗಳು ಸರಿಯಾದ ಮಟ್ಟದಲ್ಲಿವೆ.",
                    f"**स्टॉक स्थिति:** सभी **{inv['total_skus']}** आइटम पर्याप्त हैं।",
                ))
            state.new_ctx["last_product_ids"] = [r.product_id for r in needs_reorder[:10]]
            if needs_reorder:
                state.new_ctx["last_product_id"] = needs_reorder[0].product_id
                state.new_ctx["last_product_name"] = needs_reorder[0].product_name
        else:
            denied_sections.append(_L(eff_lang, "Inventory & Replenishment", "ಸ್ಟಾಕ್ ಪರಿಶೀಲನೆ", "स्टॉक जाँच"))
            if (wants_po or state.mode == "AGENT") and not is_tool_allowed(role, "CREATE_PURCHASE_ORDER"):
                trace.run_tool("PurchaseManagementAgent", "CREATE_PURCHASE_ORDER", "Create Purchase Draft", role, lambda: None, is_mutating=True)
                denied_sections.append(_L(eff_lang, "Creating Purchase Order Drafts", "ಖರೀದಿ ಆರ್ಡರ್ ತಯಾರಿ", "Purchase Order बनाना"))

    if "supplier" in compound_tasks:
        if sup_cache is None:
            ok_s, sup_cache = s1.get("supplier_price_comparison", (False, None))
            if not ok_s:
                denied_sections.append(_L(eff_lang, "Supplier Comparison", "ಸರಬರಾಜುದಾರರ ಹೋಲಿಕೆ", "सप्लायर तुलना"))
                sup_cache = None
            else:
                trace.add_agent("SupplierIntelligenceAgent", f"Benchmarked {sup_cache['suppliers_count']} supplier(s).")
        if sup_cache:
            state.verified_dict["supplier_comparison"] = sup_cache
            if sup_cache["has_multi_supplier_quotes"]:
                bd = sup_cache["product_price_comparisons"][0]
                sections.append(_L(
                    eff_lang,
                    f"**Suppliers:** Best quote on **{bd['product_name']}** is **{bd['best_supplier']}** at ₹{bd['best_avg_unit_cost']:,.2f}/{bd['unit']}.",
                    f"**ಸರಬರಾಜುದಾರರು:** **{bd['product_name']}** ಗೆ **{bd['best_supplier']}** ಕಡಿಮೆ ದರ ₹{bd['best_avg_unit_cost']:,.2f} ನೀಡಿದ್ದಾರೆ.",
                    f"**सप्लायर:** **{bd['best_supplier']}** ने ₹{bd['best_avg_unit_cost']:,.2f} का सबसे अच्छा रेट दिया।",
                ))
            elif sup_cache["suppliers"]:
                fastest = min(sup_cache["suppliers"], key=lambda s: s["lead_time_days"])
                sections.append(_L(
                    eff_lang,
                    f"**Suppliers:** **{sup_cache['suppliers_count']}** vendor(s); fastest lead time is **{fastest['supplier_name']}** ({fastest['lead_time_days']}d).",
                    f"**ಸರಬರಾಜುದಾರರು:** **{sup_cache['suppliers_count']}** ವ್ಯಾಪಾರಿಗಳು; **{fastest['supplier_name']}** ವೇಗದ ಡೆಲಿವರಿ ({fastest['lead_time_days']} ದಿನ).",
                    f"**सप्लायर:** **{sup_cache['suppliers_count']}** वेंडर; सबसे तेज़ **{fastest['supplier_name']}**।",
                ))

    if "khata" in compound_tasks:
        ok_k, khata = s1.get("khata", (False, None))
        if not ok_k:
            denied_sections.append(_L(eff_lang, "Customer Khata Receivables", "ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ", "ग्राहक खाता बकाया"))
        else:
            state.verified_dict["khata"] = khata
            trace.add_agent("CustomerIntelligenceAgent", f"Reviewed {khata['total_customers']} customer(s); ₹{khata['total_receivable']:,.2f} due.")
            if is_deep:
                state.kpis.append(AIKpiMetric(label=_L(eff_lang, "Khata Receivable", "ಖಾತಾ ಬಾಕಿ", "खाता बकाया"), value=f"₹{khata['total_receivable']:,.2f}", delta=f"{khata['debtors_count']} accounts", tone="warning" if khata["total_receivable"] > 0 else "positive"))
                if khata["top_debtors"]:
                    state.tables.append(
                        AITableSpec(
                            table_id="multi_khata_table",
                            title=_L(eff_lang, "Pending Customer Khata Dues", "ಬಾಕಿ ಖಾತಾ ಪಟ್ಟಿ", "बकाया खाता सूची"),
                            columns=[_L(eff_lang, "Customer", "ಗ್ರಾಹಕ", "ग्राहक"), _L(eff_lang, "Phone", "ಫೋನ್", "फ़ोन"), _L(eff_lang, "Outstanding (₹)", "ಬಾಕಿ (₹)", "बकाया (₹)")],
                            rows=[[d["name"], d["phone"] or "—", f"₹{d['outstanding_balance']:,.2f}"] for d in khata["top_debtors"][:8]],
                        )
                    )
            sections.append(_L(
                eff_lang,
                f"**Customer Khata:** **₹{khata['total_receivable']:,.2f}** pending across **{khata['debtors_count']}** account(s).",
                f"**ಗ್ರಾಹಕರ ಖಾತಾ:** **{khata['debtors_count']}** ಗ್ರಾಹಕರಿಂದ **₹{khata['total_receivable']:,.2f}** ಬಾಕಿ ಬರಬೇಕಿದೆ.",
                f"**ग्राहक खाता:** **{khata['debtors_count']}** ग्राहकों पर **₹{khata['total_receivable']:,.2f}** बकाया है।",
            ))

    if "forecast" in compound_tasks:
        if pred_cache is None:
            ok_f, pred_cache = s1.get("demand_forecasting", (False, None))
            if not ok_f:
                denied_sections.append(_L(eff_lang, "Predictive Forecasting", "ಬೇಡಿಕೆ ಮುನ್ಸೂಚನೆ", "मांग पूर्वानुमान"))
            elif pred_cache:
                trace.add_agent("ForecastingAgent", "Computed 7d & 30d revenue forecast.")
        if pred_cache:
            state.verified_dict["demand_forecasting"] = pred_cache
            rev7 = pred_cache["revenue_forecast_7d"]
            sections.append(_L(
                eff_lang,
                f"**7-Day Forecast (Est.):** **₹{rev7['projected_revenue']:,.2f}**; **{pred_cache['stockout_within_7d_count']}** item(s) risk <7d stockout.",
                f"**7 ದಿನದ ಅಂದಾಜು ಮಾರಾಟ:** **₹{rev7['projected_revenue']:,.2f}**; **{pred_cache['stockout_within_7d_count']}** ವಸ್ತು 7 ದಿನದಲ್ಲಿ ಖಾಲಿಯಾಗಬಹುದು.",
                f"**7 दिन का अनुमान:** **₹{rev7['projected_revenue']:,.2f}**; **{pred_cache['stockout_within_7d_count']}** आइटम खत्म होने के कगार पर।",
            ))

    if "expiry" in compound_tasks:
        ok_x, exp = s1.get("expiry", (False, None))
        if ok_x and exp:
            state.verified_dict["expiry"] = exp
            trace.add_agent("InventoryIntelligenceAgent", f"Scanned FEFO batches: {exp['expiring_batches_count']} expiring.")
            sections.append(_L(
                eff_lang,
                f"**Expiry Watch:** **{exp['expiring_batches_count']}** batch(es) expiring within 30d (₹{exp['total_at_risk_value']:,.2f}).",
                f"**ಅವಧಿ ಮುಗಿಯುವ ಬ್ಯಾಚ್:** **{exp['expiring_batches_count']}** ಬ್ಯಾಚ್‌ಗಳು 30 ದಿನದಲ್ಲಿ ಮುಗಿಯಲಿವೆ (₹{exp['total_at_risk_value']:,.2f}).",
                f"**एक्सपायरी अलर्ट:** **{exp['expiring_batches_count']}** बैच 30 दिन में एक्सपायर होंगे।",
            ))

    if "cash_till" in compound_tasks:
        ok_c, till = s1.get("cash_till", (False, None))
        if ok_c and till:
            state.verified_dict["cash_till"] = till
            trace.add_agent("FinancialAnalysisAgent", "Checked live cash register drawer state.")
            if till["has_open_shift"] and till["open_shift"]:
                s = till["open_shift"]
                sections.append(_L(eff_lang, f"**Cash Drawer:** **OPEN**, expected ₹{s['expected_cash']:,.2f}.", f"**ಗಲ್ಲಾಪೆಟ್ಟಿಗೆ:** **ತೆರೆದಿದೆ**, ₹{s['expected_cash']:,.2f}.", f"**कैश ड्रॉअर:** **खुला**, ₹{s['expected_cash']:,.2f}।"))
            else:
                sections.append(_L(eff_lang, "**Cash Drawer:** Currently **CLOSED**.", "**ಗಲ್ಲಾಪೆಟ್ಟಿಗೆ:** ಸದ್ಯ **ಮುಚ್ಚಲಾಗಿದೆ**.", "**कैश ड्रॉअर:** **बंद** है।"))

    if "gstr1" in compound_tasks:
        ok_g, gst = s1.get("gstr1", (False, None))
        if not ok_g:
            denied_sections.append(_L(eff_lang, "GSTR-1 Tax Summary", "ಜಿಎಸ್‌ಟಿ ವರದಿ", "GST सारांश"))
        elif gst:
            state.verified_dict["gstr1_summary"] = gst
            s = gst["summary"]
            trace.add_agent("FinancialAnalysisAgent", "Compiled GSTR-1 summary.")
            sections.append(_L(eff_lang, f"**GST Summary:** Taxable ₹{s['total_taxable_value']:,.2f}, Tax **₹{s['total_tax']:,.2f}**.", f"**GST ಸಾರಾಂಶ:** ತೆರಿಗೆ ಅರ್ಹ ₹{s['total_taxable_value']:,.2f}, ಒಟ್ಟು GST **₹{s['total_tax']:,.2f}**.", f"**GST सारांश:** टैक्स **₹{s['total_tax']:,.2f}**।"))

    if "audit" in compound_tasks:
        ok_a, aud = s1.get("audit", (False, None))
        if not ok_a:
            denied_sections.append(_L(eff_lang, "Audit & Anomalies", "ಆಡಿಟ್ ವರದಿ", "ऑडिट रिपोर्ट"))
        elif aud:
            state.verified_dict["audit_anomalies"] = aud
            trace.add_agent("ReportingAgent", "Scanned anomalies & audit trail.")
            sections.append(_L(eff_lang, f"**Anomalies:** {len(aud['pending_system_anomalies'])} pending.", f"**ಅಸಹಜ ವಹಿವಾಟು:** {len(aud['pending_system_anomalies'])} ಬಾಕಿ.", f"**अनियमितता:** {len(aud['pending_system_anomalies'])} बकाया।"))

    if "briefing" in compound_tasks:
        ok_b, brief = trace.run_tool("ReportingAgent", "daily_briefing", "Proactive Risks", role, lambda: build_daily_briefing(db, ctx, commit=False))
        if not ok_b:
            denied_sections.append(_L(eff_lang, "Daily Executive Briefing", "ದೈನಂದಿನ ವರದಿ", "दैनिक रिपोर्ट"))
        elif brief:
            state.verified_dict["briefing"] = brief.model_dump()
            trace.add_agent("ReportingAgent", f"Compiled {len(brief.top_risks)} top risk(s).")
            sections.append(_L(eff_lang, f"**Alerts:** **{len(brief.top_risks)}** active store alert(s).", f"**ಎಚ್ಚರಿಕೆಗಳು:** **{len(brief.top_risks)}** ಸಕ್ರಿಯ ಅಂಗಡಿ ಎಚ್ಚರಿಕೆಗಳಿವೆ.", f"**अलर्ट:** **{len(brief.top_risks)}** सक्रिय चेतावनी।"))

    if "inventory_lookup" in compound_tasks and inv_cache is None:
        ok_i, inv = s1.get("inventory_lookup", (False, None))
        if ok_i and inv:
            state.verified_dict["inventory_lookup"] = inv
            trace.add_agent("InventoryIntelligenceAgent", f"Looked up {len(inv['items'])} SKU(s).")
            sections.append(_L(eff_lang, f"**Catalog:** **{inv['total_skus']}** SKUs ({inv['low_stock_count']} low).", f"**ಸರಕು ಪಟ್ಟಿ:** **{inv['total_skus']}** ವಸ್ತುಗಳು ({inv['low_stock_count']} ಕಡಿಮೆ).", f"**कैटलॉग:** **{inv['total_skus']}** आइटम।"))

    if denied_sections:
        state.verified_dict["rbac_restricted"] = True

    state.kpis = state.kpis[:4]
    uniq_denied = list(dict.fromkeys(denied_sections))
    if not sections and uniq_denied:
        state.reply_md = localize_restriction_notice(eff_lang, role, ", ".join(uniq_denied))
    else:
        bullet_body = "\n".join(f"- {s}" for s in sections)
        denied_note = (
            _L(
                eff_lang,
                f"\n\n*Note: {', '.join(uniq_denied)} is restricted for your role (`{role}`).*",
                f"\n\n*ಸೂಚನೆ: ನಿಮ್ಮ ಪಾತ್ರ (`{role}`) ಕ್ಕೆ {', '.join(uniq_denied)} ಅನುಮತಿ ಇಲ್ಲ.*",
                f"\n\n*नोट: आपकी भूमिका (`{role}`) के लिए {', '.join(uniq_denied)} प्रतिबंधित है।*",
            )
            if uniq_denied
            else ""
        )
        state.reply_md = _L(
            eff_lang,
            f"Here's everything across **{ctx.business.name}**:\n\n{bullet_body}{denied_note}",
            f"**{ctx.business.name}** ಅಂಗಡಿಯ ಸಂಪೂರ್ಣ ಮಾಹಿತಿ ಇಲ್ಲಿದೆ:\n\n{bullet_body}{denied_note}",
            f"**{ctx.business.name}** की पूरी जानकारी:\n\n{bullet_body}{denied_note}",
        )
        if state.approval_ids:
            state.reply_md += _L(
                eff_lang,
                "\n\nReview the draft card(s) below and click **Approve & Execute** to save.",
                "\n\nಕೆಳಗಿನ ಕಾರ್ಡ್‌ನಲ್ಲಿ ಪರಿಶೀಲಿಸಿ **ಅನುಮೋದಿಸಿ ಮತ್ತು ಕಾರ್ಯಗತಗೊಳಿಸಿ** ಒತ್ತಿ.",
                "\n\nनीचे ड्राफ्ट की समीक्षा करके **मंज़ूर करें** दबाएँ।",
            )
    state.follow_ups = [
        _L(eff_lang, "Why did profit change recently?", "ಇತ್ತೀಚೆಗೆ ಲಾಭ ಯಾಕೆ ಬದಲಾಗಿದೆ?", "हाल ही में मुनाफा क्यों बदला?"),
        _L(eff_lang, "Compare supplier purchasing prices", "ಸರಬರಾಜುದಾರರ ಬೆಲೆ ಹೋಲಿಸಿ", "सप्लायर रेट की तुलना करें"),
    ]
