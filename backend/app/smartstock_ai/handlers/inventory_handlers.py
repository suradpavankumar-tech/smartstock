from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from app.models.ai import AIApproval
from app.models.product import Product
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
from app.smartstock_ai.multimodal.language_engine import localize_restriction_notice
from app.smartstock_ai.security.guard import is_tool_allowed
from app.smartstock_ai.tools.read_tools import (
    tool_expiring_batches,
    tool_inventory_lookup,
    tool_supplier_price_comparison,
)
from app.smartstock_ai.tools.write_tools import (
    build_price_update_draft,
    build_purchase_order_approval_draft,
    build_stock_adjustment_draft,
)


def handle_supplier_comparison(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    db = state.db
    ctx = state.ctx
    prod_match = match_product_from_text(db, state.bid, state.clean_query)
    ok, sup = state.trace.run_tool(
        "SupplierIntelligenceAgent",
        "supplier_price_comparison",
        "Supplier Cost & Lead Time Benchmark",
        role,
        lambda: tool_supplier_price_comparison(db, ctx, product_query=prod_match.name if prod_match else None),
    )
    if not ok:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Supplier Purchasing Price Comparison", "ಸರಬರಾಜುದಾರರ ಬೆಲೆ ಹೋಲಿಕೆ", "सप्लायर रेट तुलना"))
        return

    state.verified_dict["supplier_comparison"] = sup
    state.trace.add_agent("SupplierIntelligenceAgent", f"Evaluated {sup['suppliers_count']} supplier(s) & PO unit cost records.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Active Suppliers", "ಸಕ್ರಿಯ ಸರಬರಾಜುದಾರರು", "सक्रिय सप्लायर"), value=str(sup["suppliers_count"]), tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Multi-Vendor Benchmarks", "ಬಹು-ವ್ಯಾಪಾರಿ ಹೋಲಿಕೆ", "तुलनात्मक कोट्स"), value=str(len([c for c in sup["product_price_comparisons"] if len(c["quotes"]) > 1])), tone="positive" if sup["has_multi_supplier_quotes"] else "neutral"),
        ]
        if sup["suppliers"]:
            state.tables.append(
                AITableSpec(
                    table_id="supplier_scorecard",
                    title=_L(eff_lang, "Supplier Scorecard (Lead Time, Terms & Spend)", "ಸರಬರಾಜುದಾರರ ವಿವರ ಮತ್ತು ಖರೀದಿ ಮೊತ್ತ", "सप्लायर स्कोरकार्ड"),
                    columns=[_L(eff_lang, "Supplier", "ಸರಬರಾಜುದಾರ", "सप्लायर"), _L(eff_lang, "Lead Time", "ಸಮಯ", "लीड टाइम"), _L(eff_lang, "Terms", "ನಿಯಮ", "शर्तें"), _L(eff_lang, "SKUs", "ವಸ್ತುಗಳು", "आइटम"), _L(eff_lang, "PO Spend (₹)", "ಒಟ್ಟು ಖರೀದಿ (₹)", "कुल खरीद (₹)")],
                    rows=[[s["supplier_name"], f"{s['lead_time_days']}d", f"{s['payment_terms_days']}d", str(s["skus_assigned"]), f"₹{s['total_spend']:,.2f}"] for s in sup["suppliers"][:10]],
                )
            )
        if sup["product_price_comparisons"]:
            comp_rows = []
            for c in sup["product_price_comparisons"][:10]:
                q_summary = " | ".join(f"{q['supplier_name']}: ₹{q['avg_unit_cost']:.2f}" for q in c["quotes"][:3])
                comp_rows.append([c["product_name"], c["best_supplier"], f"₹{c['best_avg_unit_cost']:.2f}", q_summary])
            state.tables.append(
                AITableSpec(
                    table_id="supplier_price_diff",
                    title=_L(eff_lang, "Historical Unit Cost Comparison by Product", "ಉತ್ಪನ್ನವಾರು ಸರಬರಾಜುದಾರರ ದರ ಹೋಲಿಕೆ", "प्रोडक्ट के अनुसार रेट तुलना"),
                    columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Lowest Cost Vendor", "ಕಡಿಮೆ ದರದ ವ್ಯಾಪಾರಿ", "सबसे सस्ता सप्लायर"), _L(eff_lang, "Best Avg Cost", "ಉತ್ತಮ ದರ", "सर्वोत्तम रेट"), _L(eff_lang, "All Vendor Quotes", "ಎಲ್ಲಾ ದರಗಳು", "सभी कोट्स")],
                    rows=comp_rows,
                )
            )

    if sup["has_multi_supplier_quotes"]:
        best_diff = sup["product_price_comparisons"][0]
        state.reply_md = _L(
            eff_lang,
            f"Across your historical Purchase Orders, **{best_diff['product_name']}** has the best pricing from **{best_diff['best_supplier']}** at **₹{best_diff['best_avg_unit_cost']:,.2f}/{best_diff['unit']}** — saving **₹{best_diff['unit_spread_savings']:,.2f}/unit** compared with higher quotes.",
            f"ನಿಮ್ಮ ಹಿಂದಿನ ಖರೀದಿ ಆದೇಶಗಳ ಪ್ರಕಾರ **{best_diff['product_name']}** ಗೆ **{best_diff['best_supplier']}** ಅತ್ಯುತ್ತಮ ದರ ನೀಡಿದ್ದಾರೆ (**₹{best_diff['best_avg_unit_cost']:,.2f}/{best_diff['unit']}** — ಪ್ರತಿ ಯೂನಿಟ್‌ಗೆ **₹{best_diff['unit_spread_savings']:,.2f}** ಉಳಿತಾಯ).",
            f"आपके पिछले ऑर्डर्स के अनुसार **{best_diff['product_name']}** के लिए **{best_diff['best_supplier']}** सबसे सस्ते रेट **₹{best_diff['best_avg_unit_cost']:,.2f}/{best_diff['unit']}** पर देते हैं (प्रति यूनिट **₹{best_diff['unit_spread_savings']:,.2f}** बचत)।",
        )
    elif sup["suppliers"]:
        fastest = min(sup["suppliers"], key=lambda s: s["lead_time_days"])
        state.reply_md = _L(
            eff_lang,
            f"You have **{sup['suppliers_count']}** supplier(s) registered. **{fastest['supplier_name']}** has the fastest lead time ({fastest['lead_time_days']} days). Most items currently only have quotes from one supplier — upload another quote to compare prices side-by-side.",
            f"ನಿಮ್ಮಲ್ಲಿ **{sup['suppliers_count']}** ಸರಬರಾಜುದಾರರಿದ್ದಾರೆ. **{fastest['supplier_name']}** ಅತ್ಯಂತ ವೇಗದ ಸರಬರಾಜು ಸಮಯ ({fastest['lead_time_days']} ದಿನ) ಹೊಂದಿದ್ದಾರೆ. ಬೆಲೆ ಹೋಲಿಕೆಗೆ ಹೆಚ್ಚಿನ ವ್ಯಾಪಾರಿಗಳ ಬಿಲ್/ದರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
            f"अभी **{sup['suppliers_count']}** सप्लायर पंजीकृत हैं, जिनमें **{fastest['supplier_name']}** सबसे तेज़ ({fastest['lead_time_days']} दिन) डिलीवरी देते हैं।",
        )
    else:
        state.reply_md = _L(eff_lang, "No suppliers registered yet. Add suppliers in Suppliers & Vendors.", "ಇನ್ನೂ ಯಾವುದೇ ಸರಬರಾಜುದಾರರನ್ನು ಸೇರಿಸಲಾಗಿಲ್ಲ.", "अभी कोई सप्लायर दर्ज नहीं है।")
    state.follow_ups = [_L(eff_lang, "Prepare a purchase draft for low stock", "ಕಡಿಮೆ ಸ್ಟಾಕ್‌ಗೆ ಖರೀದಿ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "कम स्टॉक के लिए PO ड्राफ्ट बनाओ")]


def handle_reorder_or_po(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    db = state.db
    ctx = state.ctx
    bid = state.bid
    trace = state.trace

    s1 = run_parallel_stage1(
        db,
        ctx,
        trace,
        role,
        [
            ("inv", "InventoryIntelligenceAgent", "inventory_lookup", "Inventory Stock Inspection", lambda d, c: tool_inventory_lookup(d, c), {}),
            ("pred", "ForecastingAgent", "demand_forecasting", "Sales Velocity & Stockout Forecast", lambda d, c: get_comprehensive_predictive_snapshot(d, c.business.id), {}),
            ("reorders", "PurchaseManagementAgent", "reorder_recommendations", "Calculate Target Order Quantities", lambda d, c: calculate_reorder_recommendations(d, c.business.id, all_items=True), {}),
            ("sup", "SupplierIntelligenceAgent", "supplier_price_comparison", "Check Available Suppliers & Lead Times", lambda d, c: tool_supplier_price_comparison(d, c), {}),
        ],
        allow_parallel=state.allow_parallel_db,
    )
    ok_inv, inv = s1.get("inv", (False, None))
    _ok_fc, pred = s1.get("pred", (False, None))
    ok_rec, reorders = s1.get("reorders", (False, None))
    ok_sup, sup = s1.get("sup", (False, None))

    if not (ok_inv and ok_rec):
        state.verified_dict["rbac_restricted"] = True
        if (state.intent == "AUTONOMOUS_REORDER_PO" or state.mode == "AGENT") and not is_tool_allowed(role, "CREATE_PURCHASE_ORDER"):
            trace.run_tool("PurchaseManagementAgent", "CREATE_PURCHASE_ORDER", "Create Purchase Draft", role, lambda: None, is_mutating=True)
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Replenishment Planning & PO Drafting", "ಮರುಖರೀದಿ ಮತ್ತು PO ಡ್ರಾಫ್ಟ್ ತಯಾರಿ", "खरीद ड्राफ्ट तैयार करना"))
        return

    needs_reorder = [r for r in reorders if r.needs_reorder]
    matched_prod = match_product_from_text(db, bid, state.clean_query)
    if matched_prod and not any(w in state.clean_query.lower() for w in ["all", "products that", "running out", "low stock", "ಕಡಿಮೆ", "ಎಲ್ಲಾ"]):
        target_items = [r for r in reorders if r.product_id == matched_prod.id] or needs_reorder
    else:
        target_items = needs_reorder

    default_sup = db.query(Supplier).filter(Supplier.business_id == bid).first()
    resolved_plan: List[Tuple[Any, Optional[int], str, float, float]] = []
    for r in target_items:
        best_sid, best_sname, best_cost = select_best_supplier_and_cost(
            r,
            sup if ok_sup else None,
            default_sup.id if default_sup else None,
            default_sup.name if default_sup else "",
        )
        line_est = round(float(r.recommended_order_qty) * best_cost, 2)
        resolved_plan.append((r, best_sid, best_sname, best_cost, line_est))

    est_total_po = round(sum(x[4] for x in resolved_plan), 2)
    state.verified_dict["inventory_lookup"] = inv
    if pred:
        state.verified_dict["demand_forecasting"] = pred
    if ok_sup and sup:
        state.verified_dict["supplier_comparison"] = sup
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

    trace.add_agent("InventoryIntelligenceAgent", f"Scanned {inv['total_skus']} SKUs: {inv['out_of_stock_count']} out-of-stock, {inv['low_stock_count']} at/below threshold.")
    trace.add_agent("SalesIntelligenceAgent", "Analyzed 30-day active operating-span POS velocity per SKU.")
    if pred:
        trace.add_agent("ForecastingAgent", f"Identified {pred['stockout_within_7d_count']} SKU(s) projected to stock out within 7 days.")
    trace.add_agent("PurchaseManagementAgent", f"Calculated MOQ-snapped reorder quantities for {len(target_items)} candidate SKU(s).")
    trace.add_agent("SupplierIntelligenceAgent", f"Mapped candidates across {sup['suppliers_count'] if sup else 0} active supplier(s) & best historical quotes.")

    if state.is_deep and target_items:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Low-Stock SKUs", "ಕಡಿಮೆ ಸ್ಟಾಕ್ ವಸ್ತುಗಳು", "कम स्टॉक आइटम"), value=str(len(target_items)), delta=f"{inv['out_of_stock_count']} zero stock", tone="warning"),
            AIKpiMetric(label=_L(eff_lang, "<7d Stockout Risk", "<7 ದಿನದಲ್ಲಿ ಖಾಲಿ", "7 दिन में खत्म होने वाले"), value=str(pred["stockout_within_7d_count"] if pred else 0), tone="critical" if (pred and pred["stockout_within_7d_count"] > 0) else "positive"),
            AIKpiMetric(label=_L(eff_lang, "Est. Order Total", "ಅಂದಾಜು ಖರೀದಿ ವೆಚ್ಚ", "अनुमानित लागत"), value=f"₹{est_total_po:,.2f}", tone="info"),
        ]
        state.charts.append(
            AIChartSpec(
                chart_id="reorder_qty_bar",
                title=_L(eff_lang, "Recommended Order Quantities", "ಶಿಫಾರಸು ಮಾಡಿದ ಆರ್ಡರ್ ಪ್ರಮಾಣ", "अनुशंसित ऑर्डर मात्रा"),
                chart_type="bar",
                series_label=_L(eff_lang, "Order Qty", "ಆರ್ಡರ್ ಪ್ರಮಾಣ", "ऑर्डर मात्रा"),
                secondary_label=_L(eff_lang, "Current Stock", "ಪ್ರಸ್ತುತ ಸ್ಟಾಕ್", "मौजूदा स्टॉक"),
                points=[AIChartPoint(label=r.product_name[:16], value=r.recommended_order_qty, secondary_value=r.current_stock, color="#FB7185" if r.urgency_level == "CRITICAL" else "#FBBF24") for r in target_items[:7]],
            )
        )
        state.tables.append(
            AITableSpec(
                table_id="reorder_plan_table",
                title=_L(eff_lang, "Replenishment Plan & Supplier Mapping", "ಮರುಖರೀದಿ ಯೋಜನೆ ಮತ್ತು ಸರಬರಾಜುದಾರರು", "रीस्टॉक योजना"),
                columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Stock", "ಸ್ಟಾಕ್", "स्टॉक"), _L(eff_lang, "Velocity/d", "ದಿನದ ಮಾರಾಟ", "दैनिक बिक्री"), _L(eff_lang, "Order Qty", "ಆರ್ಡರ್", "ऑर्डर"), _L(eff_lang, "Est. Cost", "ವೆಚ್ಚ", "लागत"), _L(eff_lang, "Supplier", "ಸರಬರಾಜುದಾರ", "सप्लायर")],
                rows=[[r.product_name, f"{r.current_stock:g} {r.unit}", f"{r.avg_daily_demand:.1f}/d", f"{r.recommended_order_qty:g} {r.unit}", f"₹{line_cost:,.2f}", sname] for r, _, sname, _, line_cost in resolved_plan[:12]],
            )
        )

    should_draft = state.intent == "AUTONOMOUS_REORDER_PO" or state.mode == "AGENT"
    created_drafts: List[AIApproval] = []
    chosen_supplier_names: List[str] = []
    if should_draft and target_items:
        if not is_tool_allowed(role, "CREATE_PURCHASE_ORDER"):
            state.verified_dict["rbac_restricted"] = True
            trace.run_tool("PurchaseManagementAgent", "CREATE_PURCHASE_ORDER", "Create Purchase Draft", role, lambda: None, is_mutating=True)
            state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Preparing & Creating Purchase Orders", "ಖರೀದಿ ಆದೇಶ ತಯಾರಿ", "Purchase Order बनाना"))
        else:
            grouped: Dict[int, List[Dict[str, Any]]] = {}
            for r, best_sid, best_sname, best_cost, _ in resolved_plan[:15]:
                if best_sid:
                    if best_sname:
                        chosen_supplier_names.append(best_sname)
                    grouped.setdefault(best_sid, []).append({
                        "product_id": r.product_id,
                        "quantity_ordered": r.recommended_order_qty,
                        "unit_cost": best_cost,
                        "tax_rate_percent": 0.0,
                    })
            for sid, po_items in grouped.items():
                ok_d, appr = trace.run_tool(
                    "PurchaseManagementAgent",
                    "CREATE_PURCHASE_ORDER",
                    f"Prepare PO Draft (Supplier #{sid})",
                    role,
                    lambda s=sid, it=po_items: build_purchase_order_approval_draft(
                        db, ctx, supplier_id=s, items=it,
                        notes="Prepared by SmartStock AI",
                        conversation_id=state.conv.id, task_id=state.task.id,
                        language=eff_lang,
                    ),
                    args_preview={"supplier_id": sid, "items_count": len(po_items)},
                    is_mutating=True,
                )
                if ok_d and appr:
                    created_drafts.append(appr)
                    state.approval_ids.append(appr.id)

    if created_drafts:
        state.verified_dict["approvals"] = [approval_to_out(a).model_dump() for a in created_drafts]

    if not state.reply_md:
        if created_drafts:
            top_names = ", ".join(r.product_name for r in target_items[:4])
            sup_names = ", ".join(dict.fromkeys(chosen_supplier_names[:3]))
            sup_note_en = f" via **{sup_names}**" if sup_names else ""
            sup_note_kn = f" (**{sup_names}** ಮೂಲಕ)" if sup_names else ""
            sup_note_hi = f" (**{sup_names}** द्वारा)" if sup_names else ""
            state.reply_md = _L(
                eff_lang,
                f"I checked **{len(target_items)}** low-stock item(s) ({top_names}{'...' if len(target_items) > 4 else ''}) and prepared **{len(created_drafts)} Purchase Order draft(s)**{sup_note_en} totaling **₹{est_total_po:,.2f}**.\n\nReview the card below and click **Approve & Execute** whenever you're ready — nothing changes until you confirm.",
                f"**{len(target_items)}** ಕಡಿಮೆ ಸ್ಟಾಕ್ ವಸ್ತುಗಳನ್ನು ({top_names}{'...' if len(target_items) > 4 else ''}) ಪರಿಶೀಲಿಸಿ{sup_note_kn} ಒಟ್ಟು **₹{est_total_po:,.2f}** ಮೌಲ್ಯದ **{len(created_drafts)} ಖರೀದಿ ಆರ್ಡರ್ (PO) ಡ್ರಾಫ್ಟ್** ಸಿದ್ಧಪಡಿಸಿದ್ದೇನೆ.\n\nಕೆಳಗಿನ ಕಾರ್ಡ್‌ನಲ್ಲಿ ವಿವರ ನೋಡಿ **ಅನುಮೋದಿಸಿ ಮತ್ತು ಕಾರ್ಯಗತಗೊಳಿಸಿ** ಒತ್ತಿದ ನಂತರವೇ ಆರ್ಡರ್ ದೃಢವಾಗುತ್ತದೆ.",
                f"मैंने **{len(target_items)}** कम स्टॉक आइटम ({top_names}){sup_note_hi} देखकर कुल **₹{est_total_po:,.2f}** का **{len(created_drafts)} परचेज़ ऑर्डर ड्राफ्ट** तैयार कर दिया है। नीचे देखकर **मंज़ूर करें** दबाएँ।",
            )
        elif target_items and should_draft:
            state.reply_md = _L(
                eff_lang,
                f"Found **{len(target_items)}** low-stock item(s), but there's no Supplier added yet to assign a PO draft. Add a supplier first and ask again!",
                f"**{len(target_items)}** ಕಡಿಮೆ ಸ್ಟಾಕ್ ವಸ್ತುಗಳಿವೆ, ಆದರೆ ಇನ್ನೂ ಸರಬರಾಜುದಾರರನ್ನು (Supplier) ಸೇರಿಸಿಲ್ಲ. ಮೊದಲು Suppliers ವಿಭಾಗದಲ್ಲಿ ಒಬ್ಬ ಸರಬರಾಜುದಾರರನ್ನು ಸೇರಿಸಿ.",
                f"**{len(target_items)}** कम स्टॉक आइटम हैं, लेकिन अभी कोई सप्लायर पंजीकृत नहीं है।",
            )
            state.actions.append(AIActionShortcut(label=_L(eff_lang, "Add Supplier", "ಸರಬರಾಜುದಾರರನ್ನು ಸೇರಿಸಿ", "सप्लायर जोड़ें"), target_tab="suppliers"))
        elif target_items:
            if eff_lang == "kn":
                item_list = "\n".join(
                    f"- **{r.product_name}**: ಬಾಕಿ {r.current_stock:g} {r.unit} → **{r.recommended_order_qty:g} {r.unit}** ಆರ್ಡರ್ ಸಲಹೆ (~₹{line_cost:,.2f})"
                    for r, _, _, _, line_cost in resolved_plan[:5]
                )
            elif eff_lang == "hi":
                item_list = "\n".join(
                    f"- **{r.product_name}**: बचा {r.current_stock:g} {r.unit} → **{r.recommended_order_qty:g} {r.unit}** ऑर्डर सुझाव (~₹{line_cost:,.2f})"
                    for r, _, _, _, line_cost in resolved_plan[:5]
                )
            else:
                item_list = "\n".join(
                    f"- **{r.product_name}**: {r.current_stock:g} {r.unit} left → suggest ordering **{r.recommended_order_qty:g} {r.unit}** (~₹{line_cost:,.2f})"
                    for r, _, _, _, line_cost in resolved_plan[:5]
                )
            state.reply_md = _L(
                eff_lang,
                f"**{len(target_items)}** item(s) are low on stock (est. restock **₹{est_total_po:,.2f}**):\n\n{item_list}\n\nWant me to prepare a supplier PO draft for these?",
                f"ಸದ್ಯ **{len(target_items)}** ವಸ್ತುಗಳು ಕಡಿಮೆ ಸ್ಟಾಕ್‌ನಲ್ಲಿವೆ (ಅಂದಾಜು ವೆಚ್ಚ **₹{est_total_po:,.2f}**):\n\n{item_list}\n\nಇವುಗಳಿಗೆ ಖರೀದಿ ಆರ್ಡರ್ (PO) ಡ್ರಾಫ್ಟ್ ತಯಾರಿಸಲೇ?",
                f"अभी **{len(target_items)}** सामान कम स्टॉक पर हैं (अनुमानित लागत **₹{est_total_po:,.2f}**):\n\n{item_list}\n\nक्या मैं इनका PO ड्राफ्ट बना दूँ?",
            )
            state.actions.append(AIActionShortcut(label=_L(eff_lang, "Prepare Purchase Draft", "ಖರೀದಿ ಡ್ರಾಫ್ಟ್ ಸಿದ್ಧಪಡಿಸಿ", "PO ड्राफ्ट बनाएँ"), prompt="Prepare a purchase draft for low stock products"))
        else:
            state.reply_md = _L(
                eff_lang,
                f"Good news — all **{inv['total_skus']}** products in your store currently have healthy stock levels.",
                f"ಒಳ್ಳೆಯ ಸುದ್ದಿ — ನಿಮ್ಮ ಅಂಗಡಿಯ ಎಲ್ಲಾ **{inv['total_skus']}** ವಸ್ತುಗಳು ಸದ್ಯ ಆರೋಗ್ಯಕರ ಸ್ಟಾಕ್ ಮಟ್ಟದಲ್ಲಿವೆ.",
                f"अच्छी खबर — आपके सभी **{inv['total_skus']}** प्रोडक्ट्स का स्टॉक पर्याप्त है।",
            )
    state.new_ctx["last_product_ids"] = [r.product_id for r in target_items[:10]]
    if target_items:
        state.new_ctx["last_product_id"] = target_items[0].product_id
        state.new_ctx["last_product_name"] = target_items[0].product_name
    state.follow_ups = [
        _L(eff_lang, "Compare supplier purchasing prices", "ಸರಬರಾಜುದಾರರ ಬೆಲೆಗಳನ್ನು ಹೋಲಿಸಿ", "सप्लायर रेट तुलना दिखाओ"),
        _L(eff_lang, "Simulate a 5-day supplier delay", "ಸರಬರಾಜು 5 ದಿನ ತಡವಾದರೆ ಏನಾಗುತ್ತದೆ?", "सप्लायर 5 दिन लेट हो तो क्या होगा?"),
    ]


def handle_propose_stock_adjustment(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    db = state.db
    prod = match_product_from_text(db, state.bid, state.clean_query)
    nums = re.findall(r"([+-]?\d+(?:\.\d+)?)", state.clean_query)
    qty_delta = float(nums[-1]) if nums else None
    if qty_delta is not None and any(w in state.clean_query.lower() for w in ["reduce", "deduct", "remove", "damage", "minus", "ಕಡಿಮೆ", "ಕಳೆ"]):
        qty_delta = -abs(qty_delta)
    if not prod or qty_delta is None or qty_delta == 0:
        state.reply_md = _L(eff_lang, "Specify product name and quantity (e.g., *Adjust stock of Milk 1L by -2 reason damaged*).", "ದಯವಿಟ್ಟು ಉತ್ಪನ್ನದ ಹೆಸರು ಮತ್ತು ಪ್ರಮಾಣ ತಿಳಿಸಿ (ಉದಾ: *Milk 1L ಸ್ಟಾಕ್ -2 ಸರಿಪಡಿಸಿ*).", "कृपया प्रोडक्ट का नाम और मात्रा बताएँ।")
        return
    if not is_tool_allowed(role, "ADJUST_STOCK"):
        state.verified_dict["rbac_restricted"] = True
        state.trace.run_tool("InventoryIntelligenceAgent", "ADJUST_STOCK", "Propose Stock Adjustment", role, lambda: None, is_mutating=True)
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Adjusting Inventory Stock", "ಸ್ಟಾಕ್ ತಿದ್ದುಪಡಿ", "स्टॉक सुधार"))
        return

    reason_m = re.search(r"(?i)(?:reason|because|for)\s+(.+)$", state.clean_query)
    reason = reason_m.group(1).strip() if reason_m else "AI-assisted inventory adjustment"
    ok_a, appr = state.trace.run_tool(
        "InventoryIntelligenceAgent", "ADJUST_STOCK", f"Draft Stock Adjustment: {prod.name}", role,
        lambda: build_stock_adjustment_draft(db, state.ctx, product_id=prod.id, quantity_delta=qty_delta, reason=reason, conversation_id=state.conv.id, task_id=state.task.id, language=eff_lang),
        is_mutating=True,
    )
    if ok_a and appr:
        state.approval_ids.append(appr.id)
        state.verified_dict["stock_adjustment"] = {"product_name": prod.name, "current_stock": float(prod.current_stock), "qty_delta": qty_delta, "new_stock": round(float(prod.current_stock) + qty_delta, 2)}
        state.verified_dict["approvals"] = [approval_to_out(appr).model_dump()]
        state.trace.add_agent("InventoryIntelligenceAgent", f"Prepared stock adjustment preview for {prod.name}: {qty_delta:+.2f} {prod.unit}.")
        state.reply_md = _L(
            eff_lang,
            f"Prepared a stock adjustment draft for **{prod.name}** (`{prod.current_stock} → {prod.current_stock + qty_delta:.2f} {prod.unit}`). Approve below to apply.",
            f"**{prod.name}** ಸ್ಟಾಕ್ ತಿದ್ದುಪಡಿ ಡ್ರಾಫ್ಟ್ ಸಿದ್ಧವಾಗಿದೆ (`{prod.current_stock} → {prod.current_stock + qty_delta:.2f} {prod.unit}`). ದೃಢೀಕರಿಸಲು ಕೆಳಗೆ ಅನುಮೋದಿಸಿ.",
            f"**{prod.name}** के लिए स्टॉक सुधार ड्राफ्ट तैयार है (`{prod.current_stock} → {prod.current_stock + qty_delta:.2f} {prod.unit}`)। नीचे से मंज़ूर करें।",
        )


def handle_propose_price_update(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    db = state.db
    prod = match_product_from_text(db, state.bid, state.clean_query)
    nums = re.findall(r"(?:to|₹|rs\.?|ಕ್ಕೆ)\s*(\d+(?:\.\d+)?)", state.clean_query, flags=re.IGNORECASE)
    new_price = float(nums[-1]) if nums else None
    if not prod or new_price is None:
        state.reply_md = _L(eff_lang, "Specify the product and target selling price (e.g., *Update price of Basmati Rice 1kg to 125*).", "ಉತ್ಪನ್ನದ ಹೆಸರು ಮತ್ತು ಹೊಸ ಮಾರಾಟ ಬೆಲೆ ತಿಳಿಸಿ.", "कृपया प्रोडक्ट और नया विक्रय मूल्य लिखें।")
        return
    if not is_tool_allowed(role, "UPDATE_PRODUCT_PRICE"):
        state.verified_dict["rbac_restricted"] = True
        state.trace.run_tool("FinancialAnalysisAgent", "UPDATE_PRODUCT_PRICE", "Propose Price Change", role, lambda: None, is_mutating=True)
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Updating Product Prices", "ಬೆಲೆ ಬದಲಾವಣೆ", "कीमत अपडेट"))
        return

    ok_p, appr = state.trace.run_tool(
        "BusinessStrategyAgent", "UPDATE_PRODUCT_PRICE", f"Draft Price Update: {prod.name}", role,
        lambda: build_price_update_draft(db, state.ctx, product_id=prod.id, new_selling_price=new_price, conversation_id=state.conv.id, task_id=state.task.id, language=eff_lang),
        is_mutating=True,
    )
    if ok_p and appr:
        state.approval_ids.append(appr.id)
        state.verified_dict["price_update"] = {"product_name": prod.name, "old_price": float(prod.selling_price), "new_price": new_price}
        state.verified_dict["approvals"] = [approval_to_out(appr).model_dump()]
        state.trace.add_agent("BusinessStrategyAgent", f"Prepared price change preview for {prod.name}.")
        state.reply_md = _L(
            eff_lang,
            f"Prepared a selling price update for **{prod.name}** (₹{prod.selling_price:,.2f} → ₹{new_price:,.2f}). Approve below to apply.",
            f"**{prod.name}** ಮಾರಾಟ ಬೆಲೆ ಬದಲಾವಣೆ ಡ್ರಾಫ್ಟ್ ಸಿದ್ಧವಾಗಿದೆ (₹{prod.selling_price:,.2f} → ₹{new_price:,.2f}). ಕೆಳಗೆ ಅನುಮೋದಿಸಿ.",
            f"**{prod.name}** की नई कीमत का ड्राफ्ट तैयार है (₹{prod.selling_price:,.2f} → ₹{new_price:,.2f})।",
        )


def handle_demand_forecast(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok_f, pred = state.trace.run_tool("ForecastingAgent", "demand_forecasting", "Store & SKU Statistical Forecasting", state.role, lambda: get_comprehensive_predictive_snapshot(state.db, state.bid))
    if not ok_f:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Predictive Revenue & Demand Forecasting", "ಬೇಡಿಕೆ ಮತ್ತು ಮಾರಾಟ ಮುನ್ಸೂಚನೆ", "बिक्री और मांग पूर्वानुमान"))
        return

    state.verified_dict["demand_forecasting"] = pred
    rev7 = pred["revenue_forecast_7d"]
    rev30 = pred["revenue_forecast_30d"]
    state.data_quality = rev7.get("confidence_level", "BASELINE")
    state.assumptions = list(rev7.get("assumptions", []))
    state.trace.add_agent("ForecastingAgent", f"Evaluated revenue trend ({rev7['method']}) and {pred['stockout_within_7d_count']} <7d stockout SKU(s).")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "7-Day Forecast", "7 ದಿನದ ಅಂದಾಜು ಮಾರಾಟ", "7 दिन का अनुमान"), value=f"₹{rev7['projected_revenue']:,.2f}", delta=f"₹{rev7['lower_bound']:,.0f}-₹{rev7['upper_bound']:,.0f}", tone="info", data_type="FORECAST"),
            AIKpiMetric(label=_L(eff_lang, "30-Day Forecast", "30 ದಿನದ ಅಂದಾಜು ಮಾರಾಟ", "30 दिन का अनुमान"), value=f"₹{rev30['projected_revenue']:,.2f}", delta=rev7["confidence_level"], tone="neutral", data_type="FORECAST"),
            AIKpiMetric(label=_L(eff_lang, "<7d Stockout Risks", "<7 ದಿನದಲ್ಲಿ ಖಾಲಿ", "7 दिन में स्टॉकआउट"), value=str(pred["stockout_within_7d_count"]), tone="critical" if pred["stockout_within_7d_count"] > 0 else "positive"),
        ]
        if rev7.get("daily_series"):
            state.charts.append(
                AIChartSpec(
                    chart_id="rev_forecast_7d",
                    title=_L(eff_lang, "Projected Daily Revenue (Next 7 Days — Estimate)", "ಮುಂದಿನ 7 ದಿನಗಳ ಅಂದಾಜು ಮಾರಾಟ", "अगले 7 दिनों की अनुमानित बिक्री"),
                    chart_type="line",
                    unit_prefix="₹",
                    data_type="FORECAST",
                    series_label=_L(eff_lang, "Expected Sales", "ಅಂದಾಜು ಮಾರಾಟ", "अनुमानित बिक्री"),
                    secondary_label=_L(eff_lang, "Upper Bound", "ಗರಿಷ್ಠ ಅಂದಾಜು", "ऊपरी सीमा"),
                    points=[AIChartPoint(label=pt["day"], value=pt["projected_sales"], secondary_value=pt["upper_bound"]) for pt in rev7["daily_series"]],
                )
            )
        if pred["stockouts_within_7d"]:
            state.tables.append(
                AITableSpec(
                    table_id="stockouts_7d_table",
                    title=_L(eff_lang, "SKUs Projected to Stock Out Within 7 Days", "7 ದಿನಗಳಲ್ಲಿ ಖಾಲಿಯಾಗಬಹುದಾದ ವಸ್ತುಗಳು", "7 दिनों में खत्म होने वाले आइटम"),
                    columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Stock", "ಸ್ಟಾಕ್", "स्टॉक"), _L(eff_lang, "Daily Burn", "ದಿನದ ಮಾರಾಟ", "दैनिक बिक्री"), _L(eff_lang, "Days Left", "ಬಾಕಿ ದಿನ", "बचे दिन"), _L(eff_lang, "Order Qty", "ಆರ್ಡರ್ ಪ್ರಮಾಣ", "ऑर्डर मात्रा")],
                    rows=[[s["product_name"], f"{s['current_stock']:g} {s['unit']}", f"{s['daily_demand']:.1f}/d", f"{s['days_left']:.1f}d", f"{s['recommended_order_qty']:g}"] for s in pred["stockouts_within_7d"][:8]],
                )
            )
    state.reply_md = _L(
        eff_lang,
        f"Over the next **7 days**, projected sales are **₹{rev7['projected_revenue']:,.2f}** (estimate range ₹{rev7['lower_bound']:,.0f}–₹{rev7['upper_bound']:,.0f}; 30-day projection **₹{rev30['projected_revenue']:,.2f}**). **{pred['stockout_within_7d_count']}** product(s) may run out within 7 days *(Forecast: {rev7['confidence_level']} confidence)*.",
        f"ಮುಂದಿನ **7 ದಿನಗಳಲ್ಲಿ** ಅಂದಾಜು ಮಾರಾಟ **₹{rev7['projected_revenue']:,.2f}** (ವ್ಯಾಪ್ತಿ ₹{rev7['lower_bound']:,.0f} – ₹{rev7['upper_bound']:,.0f}; 30 ದಿನಗಳ ಅಂದಾಜು **₹{rev30['projected_revenue']:,.2f}**). **{pred['stockout_within_7d_count']}** ವಸ್ತುಗಳು 7 ದಿನಗಳಲ್ಲಿ ಖಾಲಿಯಾಗಬಹುದು.",
        f"अगले **7 दिनों** में अनुमानित बिक्री **₹{rev7['projected_revenue']:,.2f}** है (30 दिनों का अनुमान **₹{rev30['projected_revenue']:,.2f}**)। **{pred['stockout_within_7d_count']}** प्रोडक्ट्स 7 दिनों में खत्म हो सकते हैं।",
    )
    state.follow_ups = [_L(eff_lang, "Prepare purchase draft for <7d stockout items", "7 ದಿನದಲ್ಲಿ ಖಾಲಿಯಾಗುವ ವಸ್ತುಗಳಿಗೆ PO ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "7 दिन में खत्म होने वाले सामान का PO ड्राफ्ट बनाओ")]


def handle_expiry_risk(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok_x, exp = state.trace.run_tool("InventoryIntelligenceAgent", "expiring_batches", "Scan Product Batches for Expiry Risk", state.role, lambda: tool_expiring_batches(state.db, state.ctx, days_ahead=30))
    if not ok_x:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Expiring Batch Inspection", "ಅವಧಿ ಮುಗಿಯುವ ಬ್ಯಾಚ್ ಪರಿಶೀಲನೆ", "एक्सपायरी बैच जाँच"))
        return

    state.verified_dict["expiry"] = exp
    state.trace.add_agent("InventoryIntelligenceAgent", f"Scanned FEFO batches expiring in 30d: {exp['expiring_batches_count']} found.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Expiring Batches (30d)", "ಅವಧಿ ಮುಗಿಯುವ ಬ್ಯಾಚ್‌ಗಳು", "एक्सपायर होने वाले बैच"), value=str(exp["expiring_batches_count"]), tone="warning" if exp["expiring_batches_count"] > 0 else "positive"),
            AIKpiMetric(label=_L(eff_lang, "At-Risk Stock Value", "ಅಪಾಯದಲ್ಲಿರುವ ಮೌಲ್ಯ", "जोखिम वाला मूल्य"), value=f"₹{exp['total_at_risk_value']:,.2f}", tone="critical" if exp["total_at_risk_value"] > 0 else "neutral"),
        ]
        if exp["batches"]:
            state.tables.append(
                AITableSpec(
                    table_id="expiry_table",
                    title=_L(eff_lang, "Expiring / Expired Inventory Batches", "ಅವಧಿ ಮುಗಿಯುವ ಬ್ಯಾಚ್ ಪಟ್ಟಿ", "एक्सपायरी बैच सूची"),
                    columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Batch #", "ಬ್ಯಾಚ್", "बैच"), _L(eff_lang, "Qty", "ಪ್ರಮಾಣ", "मात्रा"), _L(eff_lang, "Expiry Date", "ಅವಧಿ ದಿನಾಂಕ", "तारीख"), _L(eff_lang, "Days Left", "ಬಾಕಿ ದಿನ", "बचे दिन")],
                    rows=[[b["product_name"], b["batch_number"], f"{b['quantity']:g} {b['unit']}", b["expiry_date"], f"{b['days_remaining']}d"] for b in exp["batches"]],
                )
            )
    if exp["batches"]:
        b_list = "\n".join(f"- **{b['product_name']}** (`{b['batch_number']}`): {b['quantity']:g} {b['unit']}, expires {b['expiry_date']} ({b['days_remaining']}d)" for b in exp["batches"][:5])
        state.reply_md = _L(
            eff_lang,
            f"Found **{exp['expiring_batches_count']}** batch(es) expiring within 30 days (**₹{exp['total_at_risk_value']:,.2f}** stock value):\n\n{b_list}",
            f"ಮುಂದಿನ 30 ದಿನಗಳಲ್ಲಿ ಅವಧಿ ಮುಗಿಯಲಿರುವ **{exp['expiring_batches_count']}** ಬ್ಯಾಚ್‌ಗಳಿವೆ (**₹{exp['total_at_risk_value']:,.2f}** ಮೌಲ್ಯ):\n\n{b_list}",
            f"अगले 30 दिनों में **{exp['expiring_batches_count']}** बैच एक्सपायर हो रहे हैं (**₹{exp['total_at_risk_value']:,.2f}**):\n\n{b_list}",
        )
    else:
        state.reply_md = _L(eff_lang, "No batches expiring in the next 30 days.", "ಮುಂದಿನ 30 ದಿನಗಳಲ್ಲಿ ಯಾವುದೇ ಬ್ಯಾಚ್‌ಗಳ ಅವಧಿ ಮುಗಿಯುತ್ತಿಲ್ಲ.", "अगले 30 दिनों में कोई बैच एक्सपायर नहीं हो रहा है।")


def handle_inventory_lookup(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    db = state.db
    bid = state.bid
    pronouns = {"it", "its", "that", "this", "those", "them", "ಅದರ", "ಇದರ", "ಅದು", "ಇದು", "adara", "idara", "adu", "उसका", "इसकी", "उसकी", "यह", "वह"}
    q_tokens_low = set(re.findall(r"[\w\u0C80-\u0CFF\u0900-\u097F]+", state.clean_query.lower()))
    explicit_prod = match_product_from_text(db, bid, state.clean_query)
    target_prod = explicit_prod
    if target_prod is None and state.prev_ctx.get("last_product_id") and (q_tokens_low & pronouns):
        target_prod = db.query(Product).filter(Product.id == state.prev_ctx["last_product_id"], Product.business_id == bid).first()
    lookup_text = target_prod.name if target_prod else state.clean_query

    ok_i, inv = state.trace.run_tool(
        "InventoryIntelligenceAgent",
        "inventory_lookup",
        "Search Product Catalog & Stock Levels",
        role,
        lambda: tool_inventory_lookup(db, state.ctx, query_text=lookup_text),
        args_preview={"query": lookup_text[:80]},
    )
    if not ok_i:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Inventory & Stock Lookup", "ದಾಸ್ತಾನು ಪರಿಶೀಲನೆ", "स्टॉक जाँच"))
        return

    state.verified_dict["inventory_lookup"] = inv
    state.trace.add_agent("InventoryIntelligenceAgent", f"Inspected {len(inv['items'])} matched product(s) out of {inv['total_skus']} total SKUs.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Total Active SKUs", "ಒಟ್ಟು ಸಕ್ರಿಯ ವಸ್ತುಗಳು", "कुल सक्रिय आइटम"), value=str(inv["total_skus"]), tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Low / Out of Stock", "ಕಡಿಮೆ / ಖಾಲಿ ಸ್ಟಾಕ್", "कम / खत्म स्टॉक"), value=f"{inv['low_stock_count']} / {inv['out_of_stock_count']}", tone="warning" if inv["low_stock_count"] > 0 else "positive"),
        ]
        if is_tool_allowed(role, "financial_pnl"):
            state.kpis.append(AIKpiMetric(label=_L(eff_lang, "Catalog Valuation", "ಒಟ್ಟು ದಾಸ್ತಾನು ಮೌಲ್ಯ", "स्टॉक मूल्य"), value=f"₹{inv['total_inventory_valuation']:,.2f}", tone="neutral"))
        if inv["items"]:
            state.tables.append(
                AITableSpec(
                    table_id="inv_lookup_table",
                    title=_L(eff_lang, "Inventory Lookup Results", "ಸ್ಟಾಕ್ ಪರಿಶೀಲನೆ ಪಟ್ಟಿ", "स्टॉक विवरण"),
                    columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Stock", "ಸ್ಟಾಕ್", "स्टॉक"), _L(eff_lang, "Sell Price", "ಮಾರಾಟ ಬೆಲೆ", "बिक्री मूल्य"), _L(eff_lang, "Days Left", "ಬಾಕಿ ದಿನ", "बचे दिन"), _L(eff_lang, "Urgency", "ಸ್ಥಿತಿ", "स्थिति")],
                    rows=[[it["name"], f"{it['current_stock']:g} {it['unit']}", f"₹{it['selling_price']:,.2f}", f"{it['days_left']}d" if it["days_left"] is not None else "—", it["urgency"]] for it in inv["items"][:10]],
                )
            )

    if not inv["items"]:
        state.reply_md = _L(
            eff_lang,
            f"No matching product was found in your catalog ({inv['total_skus']} active SKU(s) checked). Double-check the product name or open **Products & Categories** to add it.",
            f"ನಿಮ್ಮ ಅಂಗಡಿ ಪಟ್ಟಿಯಲ್ಲಿ ({inv['total_skus']} ವಸ್ತುಗಳಲ್ಲಿ) ಇದಕ್ಕೆ ಹೊಂದಾಣಿಕೆಯಾಗುವ ಯಾವುದೇ ಉತ್ಪನ್ನ ಕಂಡುಬಂದಿಲ್ಲ.",
            f"आपके स्टोर कैटलॉग ({inv['total_skus']} आइटम) में ऐसा कोई मिलता-जुलता प्रोडक्ट नहीं मिला।",
        )
        return

    it0 = inv["items"][0]
    state.new_ctx["last_product_id"] = it0["product_id"]
    state.new_ctx["last_product_name"] = it0["name"]
    norm_low = state.normalized_q.lower()
    is_runway_q = any(w in norm_low for w in ["enough", "next week", "runway", "last a week", "ಸಾಕಾಗುತ್ತದೆಯೇ", "ಮುಂದಿನ ವಾರ"])

    if is_runway_q:
        daily = float(it0.get("daily_demand") or 0.0)
        weekly_need = round(daily * 7.0, 2)
        curr = float(it0["current_stock"])
        d_left = it0.get("days_left")
        enough = bool(curr > 0 and (d_left is None or float(d_left) >= 7.0) and (weekly_need <= 0 or curr >= weekly_need))
        rec_qty = float(it0.get("recommended_order_qty") or 0.0)
        state.verified_dict["inventory_lookup"]["runway_check"] = {
            "product_name": it0["name"],
            "current_stock": curr,
            "daily_demand": daily,
            "weekly_need": weekly_need,
            "days_left": d_left,
            "enough": enough,
            "recommended_order_qty": rec_qty,
        }
        days_txt_en = f"~{d_left:.1f} day(s)" if d_left is not None else "limited runway"
        days_txt_kn = f"{float(d_left):.1f}" if d_left is not None else "0.0"
        if enough:
            state.reply_md = _L(
                eff_lang,
                f"Yes — **{it0['name']}** has **{curr:g} {it0['unit']}** in stock, which covers next week's estimated demand (~{weekly_need:g} {it0['unit']} at {daily:.1f} {it0['unit']}/day).",
                f"ಹೌದು — **{it0['name']}** ಸದ್ಯ **{curr:g} {it0['unit']}** ಸ್ಟಾಕ್ ಇದೆ; ಇದು ಮುಂದಿನ ವಾರದ ಬೇಡಿಕೆಗೆ (~{weekly_need:g}) ಸಾಕಾಗುತ್ತದೆ.",
                f"हाँ — **{it0['name']}** का स्टॉक **{curr:g} {it0['unit']}** है जो अगले हफ्ते के लिए पर्याप्त है।",
            )
        else:
            order_note_en = f" I recommend ordering **{rec_qty:g} {it0['unit']}** soon." if rec_qty > 0 else " Consider restocking soon."
            order_note_kn = f" ಬೇಗನೆ **{rec_qty:g} {it0['unit']}** ಮರುಖರೀದಿ ಮಾಡುವುದು ಉತ್ತಮ." if rec_qty > 0 else ""
            state.reply_md = _L(
                eff_lang,
                f"No — **{it0['name']}** only has **{curr:g} {it0['unit']}** left ({days_txt_en} at ~{daily:.1f} {it0['unit']}/day vs ~{weekly_need:g} {it0['unit']} needed next week).{order_note_en}",
                f"ಇಲ್ಲ — **{it0['name']}** ಸದ್ಯ ಕೇವಲ **{curr:g} {it0['unit']}** ಮಾತ್ರ ಉಳಿದಿದೆ (ವಾರದ ಅಂದಾಜು ಬೇಡಿಕೆ ~{weekly_need:g}; ಸುಮಾರು {days_txt_kn} ದಿನ ಮಾತ್ರ ಸಾಕಾಗುತ್ತದೆ).{order_note_kn}",
                f"नहीं — **{it0['name']}** का स्टॉक केवल **{curr:g} {it0['unit']}** बचा है जबकि अगले हफ्ते लगभग ~{weekly_need:g} की मांग हो सकती है।",
            )
        state.follow_ups = [
            _L(eff_lang, f"Prepare a purchase draft for {it0['name']}", f"{it0['name']} ಗೆ ಖರೀದಿ ಆರ್ಡರ್ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", f"{it0['name']} का PO ड्राफ्ट बनाओ"),
        ]
    else:
        if eff_lang == "kn":
            def _kn_status(u: str, qty: float) -> str:
                if qty <= 0 or u == "OUT_OF_STOCK":
                    return "ಖಾಲಿಯಾಗಿದೆ"
                if u in ("CRITICAL", "LOW", "REORDER"):
                    return "ಕಡಿಮೆ ಸ್ಟಾಕ್ ಇದೆ"
                return "ಲಭ್ಯವಿದೆ"
            top_items = "\n".join(
                f"- **{it['name']}**: **{it['current_stock']:g} {it['unit']}** ({_kn_status(it['urgency'], it['current_stock'])}, ಬೆಲೆ ₹{it['selling_price']:,.2f})"
                for it in inv["items"][:6]
            )
        elif eff_lang == "hi":
            top_items = "\n".join(
                f"- **{it['name']}**: **{it['current_stock']:g} {it['unit']}** (कीमत ₹{it['selling_price']:,.2f})"
                for it in inv["items"][:6]
            )
        else:
            top_items = "\n".join(f"- **{it['name']}**: {it['current_stock']:g} {it['unit']} · ₹{it['selling_price']:,.2f}" for it in inv["items"][:6])
        state.reply_md = _L(
            eff_lang,
            f"Tracking **{inv['total_skus']}** active SKU(s) (**{inv['low_stock_count']}** low on stock):\n\n{top_items}",
            f"ಅಂಗಡಿಯಲ್ಲಿ ಒಟ್ಟು **{inv['total_skus']}** ವಸ್ತುಗಳಿವೆ (**{inv['low_stock_count']}** ಕಡಿಮೆ ಸ್ಟಾಕ್):\n\n{top_items}",
            f"स्टोर में **{inv['total_skus']}** सक्रिय प्रोडक्ट्स हैं (**{inv['low_stock_count']}** कम स्टॉक):\n\n{top_items}",
        )
