from __future__ import annotations

import re

from app.schemas.ai_ultra import AIActionShortcut, AIChartPoint, AIChartSpec, AIEvidenceItem, AIKpiMetric, AITableSpec
from app.smartstock_ai.handlers.shared import (
    TurnState,
    _L,
    approval_to_out,
    format_inr,
    match_customer_from_text,
    match_product_from_text,
)
from app.smartstock_ai.multimodal.language_engine import localize_restriction_notice, translate_text
from app.smartstock_ai.security.guard import is_tool_allowed
from app.smartstock_ai.tools.read_tools import (
    tool_cash_till_status,
    tool_financial_intelligence,
    tool_financial_pnl,
    tool_gstr1_summary,
    tool_khata_receivables,
    tool_margin_and_working_capital,
    tool_profit_drop_investigation,
    tool_sales_summary,
    tool_what_if_scenario,
)
from app.smartstock_ai.tools.write_tools import build_expense_approval_draft, build_khata_payment_draft


def handle_sales_summary(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    db = state.db
    clean_q_low = state.clean_query.lower()
    norm_q_low = state.normalized_q.lower()
    is_compare = any(
        k in norm_q_low
        for k in ["yesterday", "compare", "prior day", "previous day", "ನಿನ್ನೆ", "ನಿನ್ನೆಯ", "कल से", "कल की"]
    )
    explicit_today = any(
        w in clean_q_low
        for w in ["today", "ivattu", "evattu", "ivattina", "ಇಂದು", "ಇವತ್ತು", "ಇವತ್ತಿನ", "ಇಂದಿನ", "aaj", "आज"]
    )
    explicit_week = ("week" in norm_q_low or "ವಾರ" in clean_q_low) and "next week" not in norm_q_low
    if is_compare or explicit_today:
        period = "today"
    elif "yesterday" in norm_q_low or "ನಿನ್ನೆ" in clean_q_low:
        period = "yesterday"
    elif explicit_week:
        period = "week"
    else:
        period = "month"

    explicit_prod = match_product_from_text(db, state.bid, state.clean_query)
    target_pid = explicit_prod.id if explicit_prod else (state.prev_ctx.get("last_product_id") if is_compare else None)

    ok_s, ss = state.trace.run_tool(
        "SalesIntelligenceAgent",
        "sales_summary",
        "Sales & Top-Seller Analytics",
        role,
        lambda: tool_sales_summary(db, state.ctx, period=period, product_id=target_pid),
        args_preview={"period": period, "product_id": target_pid},
    )
    if not ok_s:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "POS Sales & Top-Seller Analytics", "ಮಾರಾಟ ಮತ್ತು ಅಗ್ರ ಉತ್ಪನ್ನಗಳ ವಿಶ್ಲೇಷಣೆ", "बिक्री और टॉप प्रोडक्ट रिपोर्ट"))
        return

    state.verified_dict["sales_summary"] = ss
    t_info = ss["today"]
    y_info = ss["yesterday"]
    sel_info = ss["selected_period"]
    top_today = ss["today_top_by_qty"]
    top_overall = ss["overall_top_by_qty"]
    pc = ss.get("product_comparison")

    has_top_seller_q = any(
        k in norm_q_low or k in clean_q_low
        for k in [
            "sold the most", "most sold", "most-sold", "top selling", "top-selling",
            "best selling", "best-selling", "highest selling", "highest-selling",
            "which product", "top seller", "top-seller", "most sale", "fastest selling",
            "fastest-selling", "ಜಾಸ್ತಿ", "ಹೆಚ್ಚು", "ಯಾವ ಪ್ರಾಡಕ್ಟ್",
        ]
    ) or any(w in clean_q_low for w in ["which product", "most", "top", "best", "jasti", "jaasti", "hechhu", "hechu", "ಯಾವ", "ಹೆಚ್ಚು", "ಜಾಸ್ತಿ"])
    is_audit_explain = any(
        k in clean_q_low
        for k in [
            "exact number", "time range", "date range", "how did you calculate",
            "used to calculate", "show calculation", "formula", "records scanned", "explain the exact",
        ]
    )

    if pc:
        state.new_ctx["last_product_id"] = pc["product_id"]
        state.new_ctx["last_product_name"] = pc["product_name"]
    elif top_today:
        state.new_ctx["last_product_id"] = top_today[0]["product_id"]
        state.new_ctx["last_product_name"] = top_today[0]["product_name"]
    elif top_overall:
        state.new_ctx["last_product_id"] = top_overall[0]["product_id"]
        state.new_ctx["last_product_name"] = top_overall[0]["product_name"]

    state.trace.add_agent(
        "SalesIntelligenceAgent",
        f"Analyzed POS sales for period '{period}' ({sel_info['invoices_count']} bills, ₹{sel_info['net_sales']:,.2f}).",
    )

    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, f"Sales ({period})", f"ಮಾರಾಟ ({period})", f"बिक्री ({period})"), value=f"₹{sel_info['net_sales']:,.2f}", delta=f"{sel_info['invoices_count']} bills", tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Today Sales", "ಇಂದಿನ ಮಾರಾಟ", "आज की बिक्री"), value=f"₹{t_info['net_sales']:,.2f}", delta=f"vs ₹{y_info['net_sales']:,.0f} yest", tone="positive" if ss["today_vs_yesterday_sales_delta"] >= 0 else "warning"),
            AIKpiMetric(label=_L(eff_lang, "Gross Profit", "ಒಟ್ಟು ಲಾಭ", "ग्रॉस मुनाफा"), value=f"₹{sel_info['gross_profit']:,.2f}", tone="positive" if sel_info["gross_profit"] > 0 else "neutral"),
        ]
        rank_rows = top_today if period == "today" and top_today else top_overall
        if rank_rows:
            state.charts.append(
                AIChartSpec(
                    chart_id="top_sellers_bar",
                    title=_L(eff_lang, "Top Selling Products (Units)", "ಹೆಚ್ಚು ಮಾರಾಟವಾದ ಉತ್ಪನ್ನಗಳು", "सबसे ज़्यादा बिकने वाले प्रोडक्ट्स"),
                    chart_type="bar",
                    points=[AIChartPoint(label=r["product_name"][:18], value=r["units_sold"], color="#6EE7B7") for r in rank_rows[:6]],
                )
            )
            state.tables.append(
                AITableSpec(
                    table_id="top_sellers_table",
                    title=_L(eff_lang, "Product Sales Leaderboard", "ಮಾರಾಟವಾದ ಉತ್ಪನ್ನಗಳ ಪಟ್ಟಿ", "उत्पाद बिक्री सूची"),
                    columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Units", "ಪ್ರಮಾಣ", "मात्रा"), _L(eff_lang, "Revenue (₹)", "ಮಾರಾಟ (₹)", "बिक्री (₹)"), _L(eff_lang, "Profit (₹)", "ಲಾಭ (₹)", "मुनाफा (₹)")],
                    rows=[[r["product_name"], f"{r['units_sold']:g} {r.get('unit', 'unit')}", f"₹{r['revenue']:,.2f}", f"₹{r.get('gross_profit', r.get('profit', 0.0)):,.2f}"] for r in rank_rows[:8]],
                )
            )

    if is_compare and pc:
        qty_sign = "+" if pc["qty_delta"] >= 0 else ""
        rev_sign = "+" if pc["revenue_delta"] >= 0 else ""
        state.reply_md = _L(
            eff_lang,
            f"For **{pc['product_name']}**:\n\n"
            f"- **Today ({ss['today_date']}):** **{pc['today_qty']:g} {pc['unit']}** sold (**₹{pc['today_revenue']:,.2f}**)\n"
            f"- **Yesterday ({ss['yesterday_date']}):** **{pc['yesterday_qty']:g} {pc['unit']}** sold (**₹{pc['yesterday_revenue']:,.2f}**)\n"
            f"- **Change:** **{qty_sign}{pc['qty_delta']:g} {pc['unit']}** ({rev_sign}₹{pc['revenue_delta']:,.2f}) · Overall store sales today **₹{t_info['net_sales']:,.2f}** vs yesterday **₹{y_info['net_sales']:,.2f}**.",
            f"**{pc['product_name']}** ಹೋಲಿಕೆ ವಿವರ:\n\n"
            f"- **ಇಂದು:** **{pc['today_qty']:g} {pc['unit']}** ಮಾರಾಟ (**₹{pc['today_revenue']:,.2f}**)\n"
            f"- **ನಿನ್ನೆ:** **{pc['yesterday_qty']:g} {pc['unit']}** ಮಾರಾಟ (**₹{pc['yesterday_revenue']:,.2f}**)\n"
            f"- **ವ್ಯತ್ಯಾಸ:** **{qty_sign}{pc['qty_delta']:g} {pc['unit']}** · ಒಟ್ಟು ಅಂಗಡಿ ಮಾರಾಟ ಇಂದು **₹{t_info['net_sales']:,.2f}** (ನಿನ್ನೆ ₹{y_info['net_sales']:,.2f}).",
            f"**{pc['product_name']}** की तुलना:\n\n"
            f"- **आज:** **{pc['today_qty']:g} {pc['unit']}** (**₹{pc['today_revenue']:,.2f}**)\n"
            f"- **कल:** **{pc['yesterday_qty']:g} {pc['unit']}** (**₹{pc['yesterday_revenue']:,.2f}**)\n"
            f"- **बदलाव:** **{qty_sign}{pc['qty_delta']:g} {pc['unit']}**।",
        )
        state.follow_ups = [_L(eff_lang, "Is its stock enough for next week?", "ಮುಂದಿನ ವಾರಕ್ಕೆ ಇದರ ಸ್ಟಾಕ್ ಸಾಕಾಗುತ್ತದೆಯೇ?", "क्या इसका स्टॉक अगले हफ्ते के लिए काफी है?")]
    elif has_top_seller_q:
        meta = ss.get("_meta") or {}
        date_range = meta.get("date_range_used", f"{sel_info['start_date']} to {sel_info['end_date']}")
        tz = meta.get("timezone", "IST (UTC+5:30)")
        formula = meta.get("formula_used", "Net Sales = Gross Billings - Discounts - Partial Returns (COMPLETED invoices)")
        active_list = top_today if (period == "today" and top_today) else top_overall
        if is_audit_explain:
            if active_list:
                top0 = active_list[0]
                u0 = top0.get("unit", "unit")
                gp0 = float(top0.get("gross_profit", top0.get("profit", 0.0)) or 0.0)
                runner_line = (
                    f"\n- **Runner-Up (#2):** **{active_list[1]['product_name']}** — **{active_list[1]['units_sold']:g} {active_list[1].get('unit', 'unit')}** (**₹{active_list[1]['revenue']:,.2f}**)"
                    if len(active_list) > 1
                    else ""
                )
                state.reply_md = (
                    f"Here is the exact calculation and time range used for your top-selling item in **{state.ctx.business.name}**:\n\n"
                    f"- **Top-Selling Item (#1 by units sold):** **{top0['product_name']}** — **{top0['units_sold']:g} {u0}** sold, **₹{top0['revenue']:,.2f}** revenue, **₹{gp0:,.2f}** gross profit{runner_line}\n"
                    f"- **Time Range Used:** `{date_range}` ({tz})\n"
                    f"- **Records Scanned:** **{sel_info['invoices_count']}** `COMPLETED` invoice(s) totaling **₹{sel_info['net_sales']:,.2f}** in net sales (gross profit **₹{sel_info['gross_profit']:,.2f}**)\n"
                    f"- **Ranking & Formula:** Ranked by `SUM(InvoiceItem.quantity)` across `COMPLETED` invoices · {formula}"
                )
            else:
                state.reply_md = (
                    f"No `COMPLETED` sales invoices were found for **{state.ctx.business.name}** in `{date_range}` ({tz}) "
                    f"(**0** records scanned), so there is no top-selling item yet for this period."
                )
        elif period == "today" and top_today:
            t0 = top_today[0]
            t0_u = t0.get("unit", "unit")
            runner_up = f", followed by **{top_today[1]['product_name']}** ({top_today[1]['units_sold']:g} {top_today[1].get('unit', 'unit')})" if len(top_today) > 1 else ""
            state.reply_md = _L(
                eff_lang,
                f"Today's top-selling product is **{t0['product_name']}** with **{t0['units_sold']:g} {t0_u}** sold (**₹{t0['revenue']:,.2f}**){runner_up}. Total sales today are **₹{t_info['net_sales']:,.2f}** across **{t_info['invoices_count']}** bill(s).",
                f"ಇಂದು ನಿಮ್ಮ ಅಂಗಡಿಯಲ್ಲಿ ಅತಿ ಹೆಚ್ಚು ಮಾರಾಟವಾದ ವಸ್ತು **{t0['product_name']}** ಆಗಿದೆ — ಒಟ್ಟು **{t0['units_sold']:g}** ಪ್ರಮಾಣ (**₹{t0['revenue']:,.2f}**) ಮಾರಾಟವಾಗಿದೆ. ಇಂದಿನ ಒಟ್ಟು ಮಾರಾಟ **₹{t_info['net_sales']:,.2f}** (**{t_info['invoices_count']}** ಬಿಲ್‌ಗಳು).",
                f"आज सबसे ज़्यादा बिकने वाला प्रोडक्ट **{t0['product_name']}** है — **{t0['units_sold']:g} {t0_u}** (**₹{t0['revenue']:,.2f}**)। आज की कुल बिक्री **₹{t_info['net_sales']:,.2f}** रही।",
            )
        elif top_overall:
            o0 = top_overall[0]
            o0_u = o0.get("unit", "unit")
            today_extra_en = f" Today specifically, **{top_today[0]['product_name']}** leads with **{top_today[0]['units_sold']:g} {top_today[0].get('unit', 'unit')}** (₹{top_today[0]['revenue']:,.2f})." if top_today else ""
            today_extra_kn = f" ಇಂದಿನ ಮಾರಾಟದಲ್ಲಿ **{top_today[0]['product_name']}** (**{top_today[0]['units_sold']:g}**) ಮುಂದಿದೆ." if top_today else ""
            today_extra_hi = f" आज की बिक्री में **{top_today[0]['product_name']}** ({top_today[0]['units_sold']:g}) सबसे आगे है।" if top_today else ""
            state.reply_md = _L(
                eff_lang,
                f"Your top-selling product over the recent period (`{date_range}`) is **{o0['product_name']}** with **{o0['units_sold']:g} {o0_u}** sold (**₹{o0['revenue']:,.2f}**).{today_extra_en}",
                f"ನಿಮ್ಮ ಅಂಗಡಿಯಲ್ಲಿ ಅತಿ ಹೆಚ್ಚು ಮಾರಾಟವಾದ ವಸ್ತು **{o0['product_name']}** (**{o0['units_sold']:g}** ಪ್ರಮಾಣ, **₹{o0['revenue']:,.2f}**).{today_extra_kn}",
                f"हाल की अवधि में सबसे ज़्यादा बिकने वाला प्रोडक्ट **{o0['product_name']}** है (**{o0['units_sold']:g} {o0_u}**, **₹{o0['revenue']:,.2f}**)।{today_extra_hi}",
            )
        else:
            state.reply_md = _L(
                eff_lang,
                f"No product sales invoices have been recorded for this period in **{state.ctx.business.name}** yet.",
                f"ಈ ಅವಧಿಯಲ್ಲಿ **{state.ctx.business.name}** ಅಂಗಡಿಯಲ್ಲಿ ಇನ್ನೂ ಯಾವುದೇ ಮಾರಾಟ ದಾಖಲಾಗಿಲ್ಲ.",
                f"इस अवधि में **{state.ctx.business.name}** में अभी कोई बिक्री दर्ज नहीं हुई है।",
            )
        state.follow_ups = [
            _L(eff_lang, "How does that compare to yesterday?", "ನಿನ್ನೆಗೆ ಹೋಲಿಸಿದರೆ ಮಾರಾಟ ಹೇಗಿದೆ?", "कल की तुलना में बिक्री कैसी रही?"),
            _L(eff_lang, "Is its stock enough for next week?", "ಮುಂದಿನ ವಾರಕ್ಕೆ ಸ್ಟಾಕ್ ಸಾಕಾಗುತ್ತದೆಯೇ?", "क्या इसका स्टॉक अगले हफ्ते के लिए पर्याप्त है?"),
        ]
    else:
        if period == "today":
            asks_focus = any(
                k in clean_q_low
                for k in ["focus on", "what should i do", "summarize", "zero sales", "no sales", "priority", "priorities", "next step"]
            )
            if t_info["invoices_count"] == 0 and asks_focus:
                low_stock_cnt = 0
                oos_cnt = 0
                open_po_cnt = 0
                try:
                    from app.smartstock_ai.tools.read_tools import tool_workspace_overview

                    ws = tool_workspace_overview(db, state.ctx)
                    low_stock_cnt = int(ws.get("low_stock_skus", 0) or 0)
                    oos_cnt = int(ws.get("out_of_stock_skus", 0) or 0)
                    open_po_cnt = int(ws.get("open_purchase_orders", 0) or 0)
                    state.verified_dict["workspace_focus_snapshot"] = {
                        "low_stock_skus": low_stock_cnt,
                        "out_of_stock_skus": oos_cnt,
                        "open_purchase_orders": open_po_cnt,
                    }
                except Exception:
                    pass
                yest_top = ss.get("yesterday_top_by_qty") or []
                yest_top_str = (
                    f"**{yest_top[0]['product_name']}** ({yest_top[0]['units_sold']:g} {yest_top[0].get('unit', 'unit')})"
                    if yest_top
                    else "your fast-moving daily essentials"
                )
                state.reply_md = (
                    f"Today (`{t_info['date']}`), **{state.ctx.business.name}** has **₹0.00** in sales across **0** bills "
                    f"(yesterday: **₹{y_info['net_sales']:,.2f}** across **{y_info['invoices_count']}** bill(s)). "
                    f"Here is what to focus on right now:\n\n"
                    f"1. **Restock & Shelf Readiness:** You currently have **{oos_cnt}** out-of-stock and **{low_stock_cnt}** low-stock SKU(s) "
                    f"(**{open_po_cnt}** open POs)—replenish critical items before peak footfall.\n"
                    f"2. **Drive Walk-In & WhatsApp Orders:** Promote yesterday's top mover ({yest_top_str}) with a quick morning WhatsApp broadcast to regular customers.\n"
                    f"3. **Collect Pending Khata Dues:** Use the quiet window to follow up on overdue customer credit balances and improve today's cash flow.\n"
                    f"4. **Clear Ageing / Expiring Stock:** Review near-expiry batches under **Stock Ageing** and run a quick combo or bundle offer at the POS counter."
                )
            else:
                top_note_en = f" Top item today: **{top_today[0]['product_name']}** ({top_today[0]['units_sold']:g} {top_today[0].get('unit', 'unit')})." if top_today else ""
                top_note_kn = f" ಇಂದಿನ ಪ್ರಮುಖ ಮಾರಾಟ: **{top_today[0]['product_name']}** (**{top_today[0]['units_sold']:g}** ಪ್ರಮಾಣ)." if top_today else ""
                top_note_hi = f" आज का मुख्य प्रोडक्ट: **{top_today[0]['product_name']}** ({top_today[0]['units_sold']:g})।" if top_today else ""
                state.reply_md = _L(
                    eff_lang,
                    f"Today (`{t_info['date']}`), **{state.ctx.business.name}** recorded **₹{t_info['net_sales']:,.2f}** in net sales across **{t_info['invoices_count']}** bill(s) (yesterday: ₹{y_info['net_sales']:,.2f}).{top_note_en}",
                    f"ಇಂದು (`{t_info['date']}`) ನಿಮ್ಮ **{state.ctx.business.name}** ಅಂಗಡಿಯಲ್ಲಿ **{t_info['invoices_count']}** ಬಿಲ್‌ಗಳಿಂದ ಒಟ್ಟು **₹{t_info['net_sales']:,.2f}** ಮಾರಾಟವಾಗಿದೆ (ನಿನ್ನೆ ₹{y_info['net_sales']:,.2f}).{top_note_kn}",
                    f"आज (`{t_info['date']}`) **{state.ctx.business.name}** में **{t_info['invoices_count']}** बिल से कुल **₹{t_info['net_sales']:,.2f}** की बिक्री हुई (कल ₹{y_info['net_sales']:,.2f})।{top_note_hi}",
                )
        elif period == "yesterday":
            state.reply_md = _L(
                eff_lang,
                f"Yesterday (`{y_info['date']}`), **{state.ctx.business.name}** recorded **₹{y_info['net_sales']:,.2f}** in sales across **{y_info['invoices_count']}** bill(s).",
                f"ನಿನ್ನೆ (`{y_info['date']}`) ನಿಮ್ಮ ಅಂಗಡಿಯಲ್ಲಿ **{y_info['invoices_count']}** ಬಿಲ್‌ಗಳಿಂದ **₹{y_info['net_sales']:,.2f}** ಮಾರಾಟವಾಗಿದೆ.",
                f"कल (`{y_info['date']}`) कुल बिक्री **₹{y_info['net_sales']:,.2f}** (**{y_info['invoices_count']}** बिल) रही।",
            )
        else:
            state.reply_md = _L(
                eff_lang,
                f"Total net sales from `{sel_info['start_date']}` to `{sel_info['end_date']}` are **₹{sel_info['net_sales']:,.2f}** across **{sel_info['invoices_count']}** bill(s) (gross profit **₹{sel_info['gross_profit']:,.2f}**).",
                f"`{sel_info['start_date']}` ರಿಂದ `{sel_info['end_date']}` ರವರೆಗೆ **{sel_info['invoices_count']}** ಬಿಲ್‌ಗಳಿಂದ ಒಟ್ಟು **₹{sel_info['net_sales']:,.2f}** ಮಾರಾಟವಾಗಿದೆ.",
                f"`{sel_info['start_date']}` से `{sel_info['end_date']}` तक कुल बिक्री **₹{sel_info['net_sales']:,.2f}** (**{sel_info['invoices_count']}** बिल) रही।",
            )
        state.follow_ups = [
            _L(eff_lang, "Which product sold the most today?", "ಇಂದು ಯಾವ ಪ್ರಾಡಕ್ಟ್ ಹೆಚ್ಚು ಮಾರಾಟವಾಗಿದೆ?", "आज कौन सा प्रोडक्ट सबसे ज़्यादा बिका?"),
            _L(eff_lang, "How much profit did I make this month?", "ಈ ತಿಂಗಳ ಲಾಭ ಎಷ್ಟು?", "इस महीने का मुनाफा बताओ"),
        ]


def handle_profit_drop(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok, pnl_cmp = state.trace.run_tool(
        "FinancialAnalysisAgent",
        "profit_drop_investigation",
        "Period-over-Period P&L Decomposition",
        state.role,
        lambda: tool_profit_drop_investigation(state.db, state.ctx),
    )
    if not ok:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Financial Profit & Margin Decomposition", "ಲಾಭ ಮತ್ತು ಮಾರ್ಜಿನ್ ವಿಶ್ಲೇಷಣೆ", "मुनाफा और मार्जिन विश्लेषण"))
        return

    state.verified_dict["profit_comparison"] = pnl_cmp
    c = pnl_cmp["current"]
    p = pnl_cmp["previous"]
    d = pnl_cmp["deltas"]
    state.trace.add_agent("FinancialAnalysisAgent", f"Decomposed net sales, COGS, discounts, and operating expenses across {pnl_cmp['comparison_label']}.")
    state.trace.add_agent("SalesIntelligenceAgent", f"Identified {len(pnl_cmp['top_profit_draggers'])} SKU profit dragger(s) and {len(pnl_cmp['top_profit_gainers'])} gainer(s).")

    loc_drivers = [translate_text(drv, eff_lang) if eff_lang in ("kn", "hi") else drv for drv in pnl_cmp["drivers"]]
    driver_bullets = "\n".join(f"- {drv}" for drv in loc_drivers)

    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Current Operating Profit", "ಪ್ರಸ್ತುತ ನಿವ್ವಳ ಲಾಭ", "वर्तमान शुद्ध मुनाफा"), value=f"₹{c['operating_profit']:,.2f}", delta=f"{d['operating_profit_delta']:+,.2f}", tone="positive" if d["operating_profit_delta"] >= 0 else "critical"),
            AIKpiMetric(label=_L(eff_lang, "Current Net Sales", "ಪ್ರಸ್ತುತ ನಿವ್ವಳ ಮಾರಾಟ", "वर्तमान कुल बिक्री"), value=f"₹{c['net_sales']:,.2f}", delta=f"{d['net_sales_delta']:+,.2f}", tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Gross Margin %", "ಒಟ್ಟು ಮಾರ್ಜಿನ್ %", "ग्रॉस मार्जिन %"), value=f"{c['gross_margin_percent']:.1f}%", delta=f"{d['margin_pct_delta']:+.1f} pp", tone="positive" if d["margin_pct_delta"] >= 0 else "warning"),
            AIKpiMetric(label=_L(eff_lang, "Operating Expenses", "ಅಂಗಡಿ ವೆಚ್ಚಗಳು", "कुल खर्च"), value=f"₹{c['operating_expenses']:,.2f}", delta=f"{d['operating_expenses_delta']:+,.2f}", tone="warning" if d["operating_expenses_delta"] > 0 else "neutral"),
        ]
        state.charts.append(
            AIChartSpec(
                chart_id="pnl_period_compare",
                title=_L(eff_lang, f"Profit & Revenue Comparison ({pnl_cmp['comparison_label']})", f"ಲಾಭ ಮತ್ತು ಮಾರಾಟ ಹೋಲಿಕೆ ({pnl_cmp['comparison_label']})", f"मुनाफा और बिक्री तुलना ({pnl_cmp['comparison_label']})"),
                chart_type="bar",
                unit_prefix="₹",
                series_label=_L(eff_lang, "Current Period", "ಪ್ರಸ್ತುತ ಅವಧಿ", "वर्तमान अवधि"),
                secondary_label=_L(eff_lang, "Previous Period", "ಹಿಂದಿನ ಅವಧಿ", "पिछली अवधि"),
                points=[
                    AIChartPoint(label=_L(eff_lang, "Net Sales", "ಮಾರಾಟ", "बिक्री"), value=c["net_sales"], secondary_value=p["net_sales"], color="#7DD3FC"),
                    AIChartPoint(label=_L(eff_lang, "COGS", "ಸರಕು ವೆಚ್ಚ", "लागत"), value=c["cogs"], secondary_value=p["cogs"], color="#A78BFA"),
                    AIChartPoint(label=_L(eff_lang, "Gross Profit", "ಒಟ್ಟು ಲಾಭ", "ग्रॉस मुनाफा"), value=c["gross_profit"], secondary_value=p["gross_profit"], color="#6EE7B7"),
                    AIChartPoint(label=_L(eff_lang, "OpEx", "ಅಂಗಡಿ ವೆಚ್ಚ", "खर्च"), value=c["operating_expenses"], secondary_value=p["operating_expenses"], color="#FBBF24"),
                    AIChartPoint(label=_L(eff_lang, "Op. Profit", "ನಿವ್ವಳ ಲಾಭ", "शुद्ध मुनाफा"), value=c["operating_profit"], secondary_value=p["operating_profit"], color="#5EEAD4"),
                ],
            )
        )
        if pnl_cmp["expense_deltas"]:
            state.tables.append(
                AITableSpec(
                    table_id="expense_bridge",
                    title=_L(eff_lang, "Operating Expense Comparison by Category", "ವರ್ಗಾವಾರು ಅಂಗಡಿ ವೆಚ್ಚ ಹೋಲಿಕೆ", "खर्च श्रेणी तुलना"),
                    columns=[_L(eff_lang, "Category", "ವರ್ಗ", "श्रेणी"), _L(eff_lang, "Current (₹)", "ಪ್ರಸ್ತುತ (₹)", "वर्तमान (₹)"), _L(eff_lang, "Previous (₹)", "ಹಿಂದೆ (₹)", "पिछला (₹)"), _L(eff_lang, "Delta (₹)", "ವ್ಯತ್ಯಾಸ (₹)", "अंतर (₹)")],
                    rows=[[e["category"], f"₹{e['current']:,.2f}", f"₹{e['previous']:,.2f}", f"{e['delta']:+,.2f}"] for e in pnl_cmp["expense_deltas"]],
                )
            )
        if pnl_cmp["top_profit_draggers"]:
            state.tables.append(
                AITableSpec(
                    table_id="sku_draggers",
                    title=_L(eff_lang, "Top SKUs Pulling Profit Down", "ಲಾಭ ಕಡಿಮೆಯಾಗಲು ಕಾರಣವಾದ ಪ್ರಮುಖ ವಸ್ತುಗಳು", "मुनाफा घटाने वाले मुख्य प्रोडक्ट्स"),
                    columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Curr Profit", "ಈಗಿನ ಲಾಭ", "वर्तमान मुनाफा"), _L(eff_lang, "Prev Profit", "ಹಿಂದಿನ ಲಾಭ", "पिछला मुनाफा"), _L(eff_lang, "Delta", "ವ್ಯತ್ಯಾಸ", "अंतर")],
                    rows=[[x["product_name"], f"₹{x['current_profit']:,.2f}", f"₹{x['previous_profit']:,.2f}", f"{x['profit_delta']:+,.2f}"] for x in pnl_cmp["top_profit_draggers"]],
                )
            )
        state.evidence = [
            AIEvidenceItem(source=_L(eff_lang, "Invoices & Expenses", "ಬಿಲ್‌ಗಳು ಮತ್ತು ವೆಚ್ಚಗಳು", "बिल और खर्च"), label=pnl_cmp["comparison_label"], value=f"{c['invoices_count']} vs {p['invoices_count']} bills", record_count=c["invoices_count"] + p["invoices_count"]),
            AIEvidenceItem(source=_L(eff_lang, "Margin Leakage", "ರಿಯಾಯಿತಿ ಮತ್ತು ವಾಪಸಾತಿ", "छूट और वापसी"), label=_L(eff_lang, "Discounts & Returns", "ರಿಯಾಯಿತಿ / ಹಿಂಪಡೆಯುವಿಕೆ", "छूट व वापसी"), value=f"₹{c['discounts']:,.2f} · ₹{c['returns']:,.2f}"),
        ]
        state.recommendations = [
            _L(eff_lang, "Audit highest-delta expense categories before overhead compresses net margin further.", "ಹೆಚ್ಚಾಗಿರುವ ವೆಚ್ಚದ ವರ್ಗಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ಅನಾವಶ್ಯಕ ಖರ್ಚನ್ನು ನಿಯಂತ್ರಿಸಿ.", "बढ़े हुए खर्च वाली श्रेणियों की समीक्षा करें।"),
            _L(eff_lang, "Prioritize high-margin SKUs and review discounts on slower lines.", "ಹೆಚ್ಚು ಮಾರ್ಜಿನ್ ಇರುವ ವಸ್ತುಗಳ ಮಾರಾಟಕ್ಕೆ ಆದ್ಯತೆ ನೀಡಿ ಮತ್ತು ಹೆಚ್ಚಿನ ರಿಯಾಯಿತಿ ತಡೆಯಿರಿ.", "अधिक मार्जिन वाले सामान पर ध्यान दें।"),
        ]
        state.reply_md = _L(
            eff_lang,
            f"### Root-Cause Profit Analysis ({pnl_cmp['comparison_label']})\n\n- **Operating Profit:** **₹{c['operating_profit']:,.2f}** (vs ₹{p['operating_profit']:,.2f} prior · **{d['operating_profit_delta']:+,.2f}**)\n- **Net Sales:** **₹{c['net_sales']:,.2f}** (COGS ₹{c['cogs']:,.2f} · Gross Margin **{c['gross_margin_percent']:.1f}%**)\n\n**Key Drivers Identified:**\n{driver_bullets}",
            f"### ಲಾಭದ ಬದಲಾವಣೆಯ ಆಳವಾದ ವಿಶ್ಲೇಷಣೆ ({pnl_cmp['comparison_label']})\n\n- **ನಿವ್ವಳ ನಿರ್ವಹಣಾ ಲಾಭ:** **₹{c['operating_profit']:,.2f}** (ಹಿಂದೆ ₹{p['operating_profit']:,.2f} · ವ್ಯತ್ಯಾಸ **{d['operating_profit_delta']:+,.2f}**)\n- **ನಿವ್ವಳ ಮಾರಾಟ:** **₹{c['net_sales']:,.2f}** (ಸರಕು ವೆಚ್ಚ ₹{c['cogs']:,.2f} · ಒಟ್ಟು ಮಾರ್ಜಿನ್ **{c['gross_margin_percent']:.1f}%**)\n\n**ಪ್ರಮುಖ ಕಾರಣಗಳು:**\n{driver_bullets}",
            f"### मुनाफे में बदलाव का विश्लेषण ({pnl_cmp['comparison_label']})\n\n- **शुद्ध मुनाफा:** **₹{c['operating_profit']:,.2f}** (पहले ₹{p['operating_profit']:,.2f} · बदलाव **{d['operating_profit_delta']:+,.2f}**)\n- **कुल बिक्री:** **₹{c['net_sales']:,.2f}** (मार्जिन **{c['gross_margin_percent']:.1f}%**)\n\n**मुख्य कारण:**\n{driver_bullets}",
        )
    else:
        state.reply_md = _L(
            eff_lang,
            f"Operating profit is **₹{c['operating_profit']:,.2f}** compared to **₹{p['operating_profit']:,.2f}** in the prior period (**{d['operating_profit_delta']:+,.2f}**), on net sales of **₹{c['net_sales']:,.2f}** ({c['gross_margin_percent']:.1f}% gross margin).\n\n{driver_bullets}",
            f"ಪ್ರಸ್ತುತ ನಿವ್ವಳ ಲಾಭ **₹{c['operating_profit']:,.2f}** ಆಗಿದ್ದು, ಹಿಂದಿನ ಅವಧಿಗೆ (₹{p['operating_profit']:,.2f}) ಹೋಲಿಸಿದರೆ **{d['operating_profit_delta']:+,.2f}** ವ್ಯತ್ಯಾಸವಿದೆ (ನಿವ್ವಳ ಮಾರಾಟ **₹{c['net_sales']:,.2f}**, ಮಾರ್ಜಿನ್ **{c['gross_margin_percent']:.1f}%**).\n\n{driver_bullets}",
            f"आपका शुद्ध मुनाफा **₹{c['operating_profit']:,.2f}** है (पिछली अवधि में ₹{p['operating_profit']:,.2f}, अंतर **{d['operating_profit_delta']:+,.2f}**), कुल बिक्री **₹{c['net_sales']:,.2f}** रही।\n\n{driver_bullets}",
        )
    state.follow_ups = [
        _L(eff_lang, "Which products generate the highest margins?", "ಅತಿ ಹೆಚ್ಚು ಮಾರ್ಜಿನ್ ನೀಡುವ ವಸ್ತುಗಳು ಯಾವುವು?", "सबसे ज़्यादा मार्जिन वाले प्रोडक्ट्स कौन से हैं?"),
        _L(eff_lang, "Which products lock up working capital?", "ದುಡಿಯುವ ಬಂಡವಾಳ ಎಲ್ಲಿ ನಿಂತಿದೆ?", "स्टॉक और खाते में कितना पैसा फँसा है?"),
    ]


def handle_financial_pnl(state: TurnState) -> None:
    eff_lang = state.eff_lang
    days = 7 if ("week" in state.normalized_q.lower() or "ವಾರ" in state.clean_query) else (1 if ("today" in state.normalized_q.lower() or "ಇಂದು" in state.clean_query or "ಇಂದಿನ" in state.clean_query) else 30)
    ok, pnl = state.trace.run_tool("FinancialAnalysisAgent", "financial_pnl", "Financial P&L Summary", state.role, lambda: tool_financial_pnl(state.db, state.ctx, days=days))
    if not ok:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Financial Profit & Expense Reporting", "ಹಣಕಾಸು ಲಾಭ ಮತ್ತು ವೆಚ್ಚ ವರದಿ", "मुनाफा और खर्च रिपोर्टिंग"))
        return

    ok_intel, intel = state.trace.run_tool(
        "FinancialAnalysisAgent",
        "financial_intelligence",
        "Financial Analytics v3 (Cash, GST Reserve, CCC & GMROI)",
        state.role,
        lambda: tool_financial_intelligence(state.db, state.ctx, days=days),
    )
    state.verified_dict["financial_pnl"] = pnl
    if ok_intel and isinstance(intel, dict):
        state.verified_dict["financial_intelligence"] = intel
    state.trace.add_agent("FinancialAnalysisAgent", f"Computed verified P&L & v3 CFO telemetry from {pnl['start_date']} to {pnl['end_date']}.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, f"Net Sales ({days}d)", f"ನಿವ್ವಳ ಮಾರಾಟ ({days} ದಿನ)", f"बिक्री ({days} दिन)"), value=format_inr(pnl["net_sales"]), delta=f"{pnl['invoices_count']} bills", tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Gross Profit", "ಒಟ್ಟು ಲಾಭ", "ग्रॉस मुनाफा"), value=format_inr(pnl["gross_profit"]), delta=f"{pnl['gross_margin_percent']:.1f}%", tone="positive" if pnl["gross_profit"] > 0 else "neutral"),
            AIKpiMetric(label=_L(eff_lang, "Operating Expenses", "ಅಂಗಡಿ ವೆಚ್ಚ", "दुकान खर्च"), value=format_inr(pnl["operating_expenses"]), tone="warning" if pnl["operating_expenses"] > 0 else "neutral"),
            AIKpiMetric(label=_L(eff_lang, "Operating Profit", "ನಿವ್ವಳ ಲಾಭ", "शुद्ध मुनाफा"), value=format_inr(pnl["operating_profit"]), delta=f"{pnl['net_margin_percent']:.1f}% net", tone="positive" if pnl["operating_profit"] >= 0 else "critical"),
        ]
        if pnl["daily_trend"]:
            state.charts.append(
                AIChartSpec(
                    chart_id="daily_sales_line",
                    title=_L(eff_lang, f"Daily Sales vs Gross Profit (Last {len(pnl['daily_trend'])}d)", f"ದೈನಂದಿನ ಮಾರಾಟ ಮತ್ತು ಲಾಭ (ಕಳೆದ {len(pnl['daily_trend'])} ದಿನ)", f"दैनिक बिक्री बनाम मुनाफा ({len(pnl['daily_trend'])} दिन)"),
                    chart_type="line",
                    unit_prefix="₹",
                    series_label=_L(eff_lang, "Net Sales", "ಮಾರಾಟ", "बिक्री"),
                    secondary_label=_L(eff_lang, "Gross Profit", "ಒಟ್ಟು ಲಾಭ", "मुनाफा"),
                    points=[AIChartPoint(label=pt["date"][5:], value=pt["sales"], secondary_value=pt["profit"]) for pt in pnl["daily_trend"][-14:]],
                )
            )
        if pnl["expense_breakdown"]:
            state.tables.append(
                AITableSpec(
                    table_id="pnl_expenses",
                    title=_L(eff_lang, "Operating Expense Breakdown", "ವೆಚ್ಚಗಳ ವಿವರ", "खर्च का विवरण"),
                    columns=[_L(eff_lang, "Category", "ವರ್ಗ", "श्रेणी"), _L(eff_lang, "Amount (₹)", "ಮೊತ್ತ (₹)", "राशि (₹)")],
                    rows=[[e["category"], f"₹{e['amount']:,.2f}"] for e in pnl["expense_breakdown"]],
                )
            )
        state.evidence = [
            AIEvidenceItem(source=_L(eff_lang, "Invoices & COGS", "ಬಿಲ್‌ಗಳು ಮತ್ತು COGS", "बिल व लागत"), label=f"{pnl['start_date']} → {pnl['end_date']}", value=f"{pnl['invoices_count']} bills", record_count=pnl["invoices_count"]),
            AIEvidenceItem(source=_L(eff_lang, "Stock Valuation", "ದಾಸ್ತಾನು ಮೌಲ್ಯ", "स्टॉक मूल्य"), label=_L(eff_lang, "Closing Value", "ಪ್ರಸ್ತುತ ಮೌಲ್ಯ", "कुल मूल्य"), value=f"₹{pnl['inventory_valuation']:,.2f}"),
        ]
        state.reply_md = _L(
            eff_lang,
            f"### Financial P&L Summary ({pnl['start_date']} to {pnl['end_date']})\n\n- **Gross Sales:** ₹{pnl['gross_sales']:,.2f} (Discounts ₹{pnl['discounts']:,.2f} · Returns ₹{pnl['returns']:,.2f})\n- **Net Sales:** **₹{pnl['net_sales']:,.2f}** across **{pnl['invoices_count']}** invoice(s) (Avg bill ₹{pnl['average_order_value']:,.2f})\n- **Cost of Goods Sold:** ₹{pnl['cogs']:,.2f}\n- **Gross Profit:** **₹{pnl['gross_profit']:,.2f}** ({pnl['gross_margin_percent']:.1f}%)\n- **Operating Expenses:** ₹{pnl['operating_expenses']:,.2f}\n- **Net Operating Profit:** **₹{pnl['operating_profit']:,.2f}**",
            f"### ಹಣಕಾಸು ಲಾಭ ಮತ್ತು ವೆಚ್ಚ ವರದಿ ({pnl['start_date']} ರಿಂದ {pnl['end_date']})\n\n- **ಒಟ್ಟು ಮಾರಾಟ:** ₹{pnl['gross_sales']:,.2f} (ರಿಯಾಯಿತಿ ₹{pnl['discounts']:,.2f} · ವಾಪಸಾತಿ ₹{pnl['returns']:,.2f})\n- **ನಿವ್ವಳ ಮಾರಾಟ:** **₹{pnl['net_sales']:,.2f}** (**{pnl['invoices_count']}** ಬಿಲ್‌ಗಳು · ಸರಾಸರಿ ಬಿಲ್ ₹{pnl['average_order_value']:,.2f})\n- **ಮಾರಾಟವಾದ ಸರಕುಗಳ ವೆಚ್ಚ (COGS):** ₹{pnl['cogs']:,.2f}\n- **ಒಟ್ಟು ಲಾಭ (Gross Profit):** **₹{pnl['gross_profit']:,.2f}** ({pnl['gross_margin_percent']:.1f}%)\n- **ಅಂಗಡಿ ವೆಚ್ಚಗಳು:** ₹{pnl['operating_expenses']:,.2f}\n- **ನಿವ್ವಳ ಲಾಭ (Net Profit):** **₹{pnl['operating_profit']:,.2f}**",
            f"### मुनाफा और खर्च रिपोर्ट ({pnl['start_date']} से {pnl['end_date']})\n\n- **कुल बिक्री:** **₹{pnl['net_sales']:,.2f}** (**{pnl['invoices_count']}** बिल · औसत बिल ₹{pnl['average_order_value']:,.2f})\n- **माल की लागत (COGS):** ₹{pnl['cogs']:,.2f}\n- **ग्रॉस मुनाफा:** **₹{pnl['gross_profit']:,.2f}** ({pnl['gross_margin_percent']:.1f}%)\n- **खर्च:** ₹{pnl['operating_expenses']:,.2f}\n- **शुद्ध मुनाफा:** **₹{pnl['operating_profit']:,.2f}**",
        )
    else:
        if pnl["invoices_count"] == 0 and pnl["operating_expenses"] == 0:
            state.reply_md = _L(
                eff_lang,
                f"You haven't recorded any sales invoices or expenses over the last {days} day(s) in **{state.ctx.business.name}** yet (`₹0.00`). Once bills are created in POS, I'll track your live profit here automatically.",
                f"ಕಳೆದ {days} ದಿನಗಳಲ್ಲಿ **{state.ctx.business.name}** ಅಂಗಡಿಯಲ್ಲಿ ಇನ್ನೂ ಯಾವುದೇ ಮಾರಾಟ ಬಿಲ್ ಅಥವಾ ವೆಚ್ಚ ದಾಖಲಾಗಿಲ್ಲ (`₹0.00`). POS ನಲ್ಲಿ ಬಿಲ್ ಮಾಡಿದ ತಕ್ಷಣ ಲಾಭದ ಲೆಕ್ಕ ಇಲ್ಲಿ ಕಾಣಿಸುತ್ತದೆ.",
                f"पिछले {days} दिनों में **{state.ctx.business.name}** में अभी कोई बिल या खर्च दर्ज नहीं हुआ है (`₹0.00`)।",
            )
        else:
            state.reply_md = _L(
                eff_lang,
                f"Over the last **{days} day(s)** (`{pnl['start_date']}` to `{pnl['end_date']}`), net sales are **₹{pnl['net_sales']:,.2f}** across **{pnl['invoices_count']}** invoice(s), gross profit is **₹{pnl['gross_profit']:,.2f}** ({pnl['gross_margin_percent']:.1f}% margin), expenses are **₹{pnl['operating_expenses']:,.2f}**, leaving a net operating profit of **₹{pnl['operating_profit']:,.2f}**.",
                f"ಕಳೆದ **{days} ದಿನಗಳಲ್ಲಿ** (`{pnl['start_date']}` – `{pnl['end_date']}`), **{pnl['invoices_count']}** ಬಿಲ್‌ಗಳಿಂದ ಒಟ್ಟು **₹{pnl['net_sales']:,.2f}** ನಿವ್ವಳ ಮಾರಾಟವಾಗಿದೆ.\n\n- **ಒಟ್ಟು ಲಾಭ:** ₹{pnl['gross_profit']:,.2f} ({pnl['gross_margin_percent']:.1f}% ಮಾರ್ಜಿನ್)\n- **ಅಂಗಡಿ ವೆಚ್ಚಗಳು:** ₹{pnl['operating_expenses']:,.2f}\n- **ನಿವ್ವಳ ಲಾಭ:** **₹{pnl['operating_profit']:,.2f}**",
                f"पिछले **{days} दिनों** में **{pnl['invoices_count']}** बिल से कुल बिक्री **₹{pnl['net_sales']:,.2f}** रही। ग्रॉस मुनाफा **₹{pnl['gross_profit']:,.2f}** ({pnl['gross_margin_percent']:.1f}%) और खर्च **₹{pnl['operating_expenses']:,.2f}** के बाद शुद्ध मुनाफा **₹{pnl['operating_profit']:,.2f}** है।",
            )
    state.follow_ups = [
        _L(eff_lang, "Why did profit change vs last month?", "ಕಳೆದ ತಿಂಗಳಿಗೆ ಹೋಲಿಸಿದರೆ ಲಾಭ ಯಾಕೆ ಬದಲಾಗಿದೆ?", "पिछले महीने की तुलना में मुनाफा क्यों बदला?"),
        _L(eff_lang, "Which products generate top margins?", "ಅತಿ ಹೆಚ್ಚು ಲಾಭ ತರುವ ವಸ್ತುಗಳು ಯಾವುವು?", "सबसे ज़्यादा मार्जिन वाले प्रोडक्ट्स कौन से हैं?"),
    ]


def handle_working_capital(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok, wc = state.trace.run_tool("BusinessStrategyAgent", "working_capital_analysis", "Margins & Working Capital Audit", state.role, lambda: tool_margin_and_working_capital(state.db, state.ctx))
    if not ok:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Margin & Working Capital Valuation", "ಮಾರ್ಜಿನ್ ಮತ್ತು ದುಡಿಯುವ ಬಂಡವಾಳ ವಿಶ್ಲೇಷಣೆ", "मार्जिन और कार्यशील पूंजी"))
        return

    state.verified_dict["working_capital"] = wc
    state.trace.add_agent("FinancialAnalysisAgent", f"Ranked {len(wc['highest_margin_catalog_skus'])} SKUs by margin %.")
    state.trace.add_agent("InventoryIntelligenceAgent", f"Audited stock ageing totaling ₹{wc['total_inventory_valuation']:,.2f}.")
    state.trace.add_agent("BusinessStrategyAgent", f"Evaluated ₹{wc['dead_stock_value']:,.2f} dead stock & ₹{wc['khata_receivables']:,.2f} Khata dues.")

    top_margin_sku = wc["highest_margin_catalog_skus"][0] if wc["highest_margin_catalog_skus"] else None
    top_lockup_sku = wc["highest_capital_lockup_skus"][0] if wc["highest_capital_lockup_skus"] else None

    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Working Capital Tied", "ಒಟ್ಟು ಬಂಡವಾಳ", "फँसी हुई पूंजी"), value=f"₹{wc['total_working_capital_tied']:,.2f}", delta=_L(eff_lang, "Stock + Khata", "ಸ್ಟಾಕ್ + ಖಾತಾ", "स्टॉक + खाता"), tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Inventory Valuation", "ದಾಸ್ತಾನು ಮೌಲ್ಯ", "स्टॉक मूल्य"), value=f"₹{wc['total_inventory_valuation']:,.2f}", tone="neutral"),
            AIKpiMetric(label=_L(eff_lang, "Dead Stock (90+ Days)", "ನಿಷ್ಕ್ರಿಯ ಸ್ಟಾಕ್ (90+ ದಿನ)", "रुका हुआ स्टॉक"), value=f"₹{wc['dead_stock_value']:,.2f}", tone="warning" if wc["dead_stock_value"] > 0 else "positive"),
            AIKpiMetric(label=_L(eff_lang, "Top Catalog Margin", "ಗರಿಷ್ಠ ಮಾರ್ಜಿನ್", "शीर्ष मार्जिन"), value=f"{top_margin_sku['margin_percent']:.1f}%" if top_margin_sku else "0%", delta=top_margin_sku["product_name"][:20] if top_margin_sku else None, tone="positive"),
        ]
        if wc["ageing_cohorts"]:
            state.charts.append(
                AIChartSpec(
                    chart_id="wc_ageing_donut",
                    title=_L(eff_lang, "Inventory Capital by Stock Ageing", "ಸ್ಟಾಕ್ ವಯಸ್ಸಿನ ಆಧಾರದಲ್ಲಿ ಬಂಡವಾಳ ಹಂಚಿಕೆ", "स्टॉक की अवधि के अनुसार पूंजी"),
                    chart_type="donut",
                    unit_prefix="₹",
                    points=[AIChartPoint(label=c["cohort_name"], value=c["total_tied_up_capital"]) for c in wc["ageing_cohorts"]],
                )
            )
        if wc["highest_margin_catalog_skus"]:
            state.charts.append(
                AIChartSpec(
                    chart_id="top_margins_bar",
                    title=_L(eff_lang, "Top Products by Unit Margin %", "ಅತಿ ಹೆಚ್ಚು ಮಾರ್ಜಿನ್ % ನೀಡುವ ಉತ್ಪನ್ನಗಳು", "सबसे अधिक मार्जिन % वाले प्रोडक्ट्स"),
                    chart_type="bar",
                    unit_suffix="%",
                    points=[AIChartPoint(label=x["product_name"][:18], value=x["margin_percent"], color="#6EE7B7") for x in wc["highest_margin_catalog_skus"][:6]],
                )
            )
        state.tables.append(
            AITableSpec(
                table_id="capital_lockup_table",
                title=_L(eff_lang, "Top Capital Lockup & High Margin SKUs", "ಬಂಡವಾಳ ಮತ್ತು ಮಾರ್ಜಿನ್ ವಿವರ", "प्रमुख पूंजी व मार्जिन विवरण"),
                columns=[_L(eff_lang, "Product", "ಉತ್ಪನ್ನ", "प्रोडक्ट"), _L(eff_lang, "Margin %", "ಮಾರ್ಜಿನ್ %", "मार्जिन %"), _L(eff_lang, "Stock Qty", "ಪ್ರಮಾಣ", "मात्रा"), _L(eff_lang, "Capital Tied (₹)", "ಬಂಡವಾಳ (₹)", "पूंजी (₹)")],
                rows=[[x["product_name"], f"{x['margin_percent']:.1f}%", f"{x['current_stock']:.1f}", f"₹{x['stock_capital']:,.2f}"] for x in wc["highest_capital_lockup_skus"][:8]],
            )
        )
        recs = [
            _L(eff_lang, f"Highest capital sits in **{top_lockup_sku['product_name']}** (₹{top_lockup_sku['stock_capital']:,.2f}) — pause bulk reorders until turnover rises.", f"**{top_lockup_sku['product_name']}** ನಲ್ಲಿ ಅತಿ ಹೆಚ್ಚು ಬಂಡವಾಳ (₹{top_lockup_sku['stock_capital']:,.2f}) ನಿಂತಿದೆ — ಮಾರಾಟ ವೇಗವಾಗುವವರೆಗೆ ಹೆಚ್ಚುವರಿ ಆರ್ಡರ್ ತಡೆಯಿರಿ.", f"**{top_lockup_sku['product_name']}** में सबसे ज़्यादा पूंजी (₹{top_lockup_sku['stock_capital']:,.2f}) लगी है।") if top_lockup_sku else "",
            _L(eff_lang, "Feature top >20% margin winners prominently near checkout.", "20%+ ಮಾರ್ಜಿನ್ ಇರುವ ವಸ್ತುಗಳನ್ನು ಕೌಂಟರ್ ಬಳಿ ಗ್ರಾಹಕರಿಗೆ ಕಾಣುವಂತೆ ಇಡಿ.", "20%+ मार्जिन वाले आइटम काउंटर के पास रखें।"),
        ]
        state.recommendations = [r for r in recs if r]

    if top_margin_sku:
        top_3 = ", ".join(f"**{x['product_name']}** ({x['margin_percent']:.1f}%)" for x in wc["highest_margin_catalog_skus"][:3])
        state.reply_md = _L(
            eff_lang,
            f"Total working capital tied up is **₹{wc['total_working_capital_tied']:,.2f}** (Inventory ₹{wc['total_inventory_valuation']:,.2f} + Khata ₹{wc['khata_receivables']:,.2f}), with **₹{wc['dead_stock_value']:,.2f}** in 90+ day dormant stock.\n\nTop margin products: {top_3}. Highest capital lockup is **{top_lockup_sku['product_name']}** (₹{top_lockup_sku['stock_capital']:,.2f})." if top_lockup_sku else "",
            f"ಒಟ್ಟು ದುಡಿಯುವ ಬಂಡವಾಳ **₹{wc['total_working_capital_tied']:,.2f}** (ದಾಸ್ತಾನು ಮೌಲ್ಯ ₹{wc['total_inventory_valuation']:,.2f} + ಗ್ರಾಹಕರ ಖಾತಾ ₹{wc['khata_receivables']:,.2f}). ಇದರಲ್ಲಿ **₹{wc['dead_stock_value']:,.2f}** 90+ ದಿನಗಳಿಂದ ಮಾರಾಟವಾಗದ ಹಳೆಯ ಸ್ಟಾಕ್ ಆಗಿದೆ.\n\n- **ಗರಿಷ್ಠ ಮಾರ್ಜಿನ್ ವಸ್ತುಗಳು:** {top_3}"
            + (f"\n- **ಹೆಚ್ಚು ಬಂಡವಾಳ ನಿಂತ ವಸ್ತು:** **{top_lockup_sku['product_name']}** (₹{top_lockup_sku['stock_capital']:,.2f})" if top_lockup_sku else ""),
            f"कुल कार्यशील पूंजी **₹{wc['total_working_capital_tied']:,.2f}** है (स्टॉक ₹{wc['total_inventory_valuation']:,.2f} + खाता बकाया ₹{wc['khata_receivables']:,.2f})।\n\nशीर्ष मार्जिन प्रोडक्ट्स: {top_3}।",
        )
    else:
        state.reply_md = _L(eff_lang, "No active products found yet to analyze margins.", "ಮಾರ್ಜಿನ್ ವಿಶ್ಲೇಷಣೆಗೆ ಇನ್ನೂ ಸಕ್ರಿಯ ಉತ್ಪನ್ನಗಳಿಲ್ಲ.", "मार्जिन विश्लेषण के लिए कोई सक्रिय प्रोडक्ट नहीं मिला।")
    state.follow_ups = [_L(eff_lang, "Prepare a purchase draft for low stock", "ಕಡಿಮೆ ಸ್ಟಾಕ್‌ಗೆ ಖರೀದಿ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "कम स्टॉक के लिए PO ड्राफ्ट बनाओ")]


def handle_propose_expense(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    amt_m = re.search(r"(\d+(?:\.\d+)?)", state.clean_query)
    amount = float(amt_m.group(1)) if amt_m else None
    if amount is None or amount <= 0:
        state.reply_md = _L(eff_lang, "Specify expense description and amount (e.g., *Record expense Packaging Bags 450*).", "ಖರ್ಚಿನ ವಿವರ ಮತ್ತು ಮೊತ್ತ ತಿಳಿಸಿ (ಉದಾ: *ವಿದ್ಯುತ್ ಬಿಲ್ 450 ಖರ್ಚು ಸೇರಿಸಿ*).", "खर्च का विवरण और राशि बताएँ।")
        return
    if not is_tool_allowed(role, "RECORD_EXPENSE"):
        state.verified_dict["rbac_restricted"] = True
        state.trace.run_tool("FinancialAnalysisAgent", "RECORD_EXPENSE", "Propose Operating Expense", role, lambda: None, is_mutating=True)
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Recording Operating Expenses", "ವೆಚ್ಚ ದಾಖಲಿಸುವುದು", "खर्च दर्ज करना"))
        return

    title_clean = re.sub(r"(?i)^(record|log|add)\s+expense\s*", "", state.clean_query)
    title_clean = re.sub(r"(?:rs\.?|inr|₹)?\s*\d+(?:\.\d+)?", "", title_clean).strip(" :-") or "Store Operating Expense"
    cat = "ELECTRICITY" if "electric" in state.clean_query.lower() or "power" in state.clean_query.lower() else ("PACKAGING" if "packag" in state.clean_query.lower() else ("TRANSPORT" if "transport" in state.clean_query.lower() else "OTHER"))
    ok_e, appr = state.trace.run_tool(
        "FinancialAnalysisAgent", "RECORD_EXPENSE", f"Draft Expense Entry: {title_clean}", role,
        lambda: build_expense_approval_draft(state.db, state.ctx, title=title_clean, amount=amount, category=cat, conversation_id=state.conv.id, task_id=state.task.id, language=eff_lang),
        is_mutating=True,
    )
    if ok_e and appr:
        state.approval_ids.append(appr.id)
        state.verified_dict["expense_draft"] = {"title": title_clean, "amount": amount, "category": cat}
        state.verified_dict["approvals"] = [approval_to_out(appr).model_dump()]
        state.trace.add_agent("FinancialAnalysisAgent", f"Prepared ₹{amount:,.2f} expense draft ({cat}).")
        state.reply_md = _L(
            eff_lang,
            f"Prepared expense draft for **{title_clean}** (**₹{amount:,.2f}** under `{cat}`). Review and approve below.",
            f"**{title_clean}** ವೆಚ್ಚ ಡ್ರಾಫ್ಟ್ (**₹{amount:,.2f}**) ಸಿದ್ಧವಾಗಿದೆ. ದಾಖಲಿಸಲು ಕೆಳಗೆ ಅನುಮೋದಿಸಿ.",
            f"**{title_clean}** का खर्च ड्राफ्ट (**₹{amount:,.2f}**) तैयार है। नीचे से मंज़ूर करें।",
        )


def handle_propose_khata_payment(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    cust = match_customer_from_text(state.db, state.bid, state.clean_query)
    nums = re.findall(r"(\d+(?:\.\d+)?)", state.clean_query)
    amount = float(nums[-1]) if nums else None
    if not cust or amount is None:
        state.reply_md = _L(eff_lang, "Specify customer name and payment amount (e.g., *Record khata payment from Ramesh 500*).", "ಗ್ರಾಹಕರ ಹೆಸರು ಮತ್ತು ಪಾವತಿ ಮೊತ್ತ ತಿಳಿಸಿ.", "ग्राहक का नाम और भुगतान राशि बताएँ।")
        return
    if not is_tool_allowed(role, "RECORD_KHATA_PAYMENT"):
        state.verified_dict["rbac_restricted"] = True
        state.trace.run_tool("CustomerIntelligenceAgent", "RECORD_KHATA_PAYMENT", "Propose Khata Receipt", role, lambda: None, is_mutating=True)
        state.reply_md = localize_restriction_notice(eff_lang, role, _L(eff_lang, "Recording Khata Payments", "ಖಾತಾ ಪಾವತಿ ದಾಖಲಿಸುವುದು", "खाता भुगतान दर्ज करना"))
        return

    ok_k, appr = state.trace.run_tool(
        "CustomerIntelligenceAgent", "RECORD_KHATA_PAYMENT", f"Draft Khata Payment: {cust.name}", role,
        lambda: build_khata_payment_draft(state.db, state.ctx, customer_id=cust.id, amount=amount, conversation_id=state.conv.id, task_id=state.task.id, language=eff_lang),
        is_mutating=True,
    )
    if ok_k and appr:
        state.approval_ids.append(appr.id)
        state.verified_dict["khata_payment_draft"] = {"customer_name": cust.name, "amount": amount}
        state.verified_dict["approvals"] = [approval_to_out(appr).model_dump()]
        state.trace.add_agent("CustomerIntelligenceAgent", f"Prepared ₹{amount:,.2f} Khata settlement draft for {cust.name}.")
        state.reply_md = _L(
            eff_lang,
            f"Prepared Khata payment draft for **{cust.name}** (**₹{amount:,.2f}**). Approve below to update balance.",
            f"**{cust.name}** ರವರ **₹{amount:,.2f}** ಖಾತಾ ಪಾವತಿ ಡ್ರಾಫ್ಟ್ ಸಿದ್ಧವಾಗಿದೆ. ಬಾಕಿ ನವೀಕರಿಸಲು ಕೆಳಗೆ ಅನುಮೋದಿಸಿ.",
            f"**{cust.name}** के लिए **₹{amount:,.2f}** खाता भुगतान ड्राफ्ट तैयार है।",
        )


def handle_what_if_simulation(state: TurnState) -> None:
    eff_lang = state.eff_lang
    q_low = state.clean_query.lower()
    nums = re.findall(r"([+-]?\d+(?:\.\d+)?)", state.clean_query)
    val = float(nums[0]) if nums else 10.0
    if any(w in q_low for w in ["delay", "late", "supplier", "ತಡ", "ಸರಬರಾಜು"]):
        kind = "SUPPLIER_DELAY"
    elif any(w in q_low for w in ["demand", "festival", "surge", "drop", "slump", "ಹಬ್ಬ", "ಬೇಡಿಕೆ"]):
        kind = "DEMAND_SHOCK"
        if any(w in q_low for w in ["drop", "decrease", "slump", "fall", "down", "ಕಡಿಮೆ"]):
            val = -abs(val)
    else:
        kind = "PRICE_ELASTICITY"
        if any(w in q_low for w in ["cut", "reduce", "decrease", "discount", "lower", "ಕಡಿಮೆ"]):
            val = -abs(val)
    matched_prod = match_product_from_text(state.db, state.bid, state.clean_query)
    ok_s, sim = state.trace.run_tool(
        "BusinessStrategyAgent", "what_if_simulation", f"Run {kind} Scenario", state.role,
        lambda: tool_what_if_scenario(state.db, state.ctx, kind, val, product_id=matched_prod.id if matched_prod else None),
    )
    if not ok_s:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "What-If Financial & Pricing Simulation", "ಸನ್ನಿವೇಶ ಸಿಮ್ಯುಲೇಶನ್", "व्हाट-इफ सिमुलेशन"))
        return

    state.verified_dict["simulation"] = sim
    state.data_quality = "HYPOTHETICAL_SIMULATION"
    state.trace.add_agent("BusinessStrategyAgent", f"Simulated {kind} ({val}) with explicit elasticity/velocity assumptions.")
    state.trace.add_agent("ForecastingAgent", "Evaluated baseline daily burn rate against hypothetical shift.")
    state.assumptions = [sim.get("assumptions", f"Scenario parameter: {val}"), sim.get("non_guarantee_disclaimer", "Simulated estimate only.")]
    verdict_badge = sim.get("verdict", "CAREFUL")
    be_warn = sim.get("break_even_warning")
    p10 = sim.get("profit_p10", sim["total_simulated_monthly_profit"])
    p50 = sim.get("profit_p50", sim["total_simulated_monthly_profit"])
    p90 = sim.get("profit_p90", sim["total_simulated_monthly_profit"])
    cash_tight = sim.get("cash_tight_out_of_10", 0)
    warn_line_en = f"\n\n> **Margin Warning:** {be_warn}" if be_warn else ""
    warn_line_kn = f"\n\n> **ಲಾಭ ಎಚ್ಚರಿಕೆ:** {translate_text(be_warn, 'kn')}" if be_warn else ""

    if kind == "SUPPLIER_DELAY":
        if state.is_deep:
            state.kpis = [
                AIKpiMetric(label=_L(eff_lang, "Verdict", "ತೀರ್ಮಾನ", "निर्णय"), value=verdict_badge, tone="positive" if verdict_badge == "SAFE" else ("critical" if verdict_badge == "RISKY" else "warning"), data_type="HYPOTHETICAL_SIMULATION"),
                AIKpiMetric(label=_L(eff_lang, "At-Risk SKUs", "ಅಪಾಯದಲ್ಲಿರುವ ವಸ್ತುಗಳು", "प्रभावित आइटम"), value=str(sim["stockout_products_count"]), tone="critical" if sim["stockout_products_count"] > 0 else "positive", data_type="HYPOTHETICAL_SIMULATION"),
                AIKpiMetric(label=_L(eff_lang, "Potential Lost Sales", "ಸಂಭಾವ್ಯ ಮಾರಾಟ ನಷ್ಟ", "संभावित नुकसान"), value=f"₹{sim['total_potential_lost_revenue']:,.2f}", tone="warning", data_type="HYPOTHETICAL_SIMULATION"),
            ]
        state.reply_md = _L(
            eff_lang,
            f"**[{verdict_badge}]** If supplier deliveries are delayed by **+{int(abs(val))} day(s)** (500-run Monte Carlo): **{sim['stockout_products_count']}** item(s) risk running out, exposing up to **₹{sim['total_potential_lost_revenue']:,.2f}** in lost sales. Expected profit range: **₹{p10:,.0f}–₹{p90:,.0f}** (cash tight in **{cash_tight}/10 runs**).\n\n{sim['recommendation']}{warn_line_en}",
            f"**[{verdict_badge}]** ಸರಬರಾಜು **+{int(abs(val))} ದಿನ** ತಡವಾದರೆ (500 ರನ್ ಸಿಮ್ಯುಲೇಶನ್) **{sim['stockout_products_count']}** ವಸ್ತುಗಳು ಖಾಲಿಯಾಗುವ ಅಪಾಯವಿದೆ (ಅಂದಾಜು **₹{sim['total_potential_lost_revenue']:,.2f}** ಮಾರಾಟ ನಷ್ಟ). ಲಾಭದ ವ್ಯಾಪ್ತಿ: **₹{p10:,.0f}–₹{p90:,.0f}**.\n\n{translate_text(sim['recommendation'], 'kn')}{warn_line_kn}",
            f"**[{verdict_badge}]** यदि सप्लाई **+{int(abs(val))} दिन** लेट होती है, तो **{sim['stockout_products_count']}** प्रोडक्ट्स खत्म हो सकते हैं (अनुमानित बिक्री असर **₹{sim['total_potential_lost_revenue']:,.2f}**)।",
        )
    elif kind == "DEMAND_SHOCK":
        if state.is_deep:
            state.kpis = [
                AIKpiMetric(label=_L(eff_lang, "Verdict", "ತೀರ್ಮಾನ", "निर्णय"), value=verdict_badge, tone="positive" if verdict_badge == "SAFE" else ("critical" if verdict_badge == "RISKY" else "warning"), data_type="HYPOTHETICAL_SIMULATION"),
                AIKpiMetric(label=_L(eff_lang, "Critical SKUs", "ತುರ್ತು ವಸ್ತುಗಳು", "गंभीर आइटम"), value=str(sim["critical_lines_count"]), tone="warning", data_type="HYPOTHETICAL_SIMULATION"),
                AIKpiMetric(label=_L(eff_lang, "Reorder Capital", "ಅಗತ್ಯ ಬಂಡವಾಳ", "ज़रूरी पूंजी"), value=f"₹{sim['total_capital_needed_for_reorder']:,.2f}", tone="info", data_type="HYPOTHETICAL_SIMULATION"),
                AIKpiMetric(label=_L(eff_lang, "Est. Profit Δ (P50)", "ಅಂದಾಜು ಲಾಭ Δ", "मुनाफा असर"), value=f"{sim['projected_additional_profit']:+,.2f}", tone="positive" if sim["projected_additional_profit"] >= 0 else "warning", data_type="HYPOTHETICAL_SIMULATION"),
            ]
        state.reply_md = _L(
            eff_lang,
            f"**[{verdict_badge}]** Under a **{val:+.1f}% demand shift** (500-run Monte Carlo): **{sim['critical_lines_count']}** SKU(s) need restocking (~**₹{sim['total_capital_needed_for_reorder']:,.2f}** upfront), with expected profit change of **{sim['projected_additional_profit']:+,.2f}** (realistic range: **₹{p10:,.0f}–₹{p90:,.0f}**, cash tight in **{cash_tight}/10 runs**).\n\n{sim['recommendation']}{warn_line_en}",
            f"**[{verdict_badge}]** **{val:+.1f}% ಬೇಡಿಕೆ ಬದಲಾವಣೆ**ಯಾದರೆ **{sim['critical_lines_count']}** ವಸ್ತುಗಳಿಗೆ ಮರುಖರೀದಿ ಬೇಕಾಗುತ್ತದೆ (~**₹{sim['total_capital_needed_for_reorder']:,.2f}**). ಅಂದಾಜು ಲಾಭ ಬದಲಾವಣೆ **{sim['projected_additional_profit']:+,.2f}** (ವ್ಯಾಪ್ತಿ: **₹{p10:,.0f}–₹{p90:,.0f}**).{warn_line_kn}",
            f"**[{verdict_badge}]** **{val:+.1f}% मांग बदलाव** पर **{sim['critical_lines_count']}** आइटम जल्दी रीस्टॉक करने होंगे (~**₹{sim['total_capital_needed_for_reorder']:,.2f}**)।",
        )
    else:
        if state.is_deep:
            state.kpis = [
                AIKpiMetric(label=_L(eff_lang, "Verdict", "ತೀರ್ಮಾನ", "निर्णय"), value=verdict_badge, tone="positive" if verdict_badge == "SAFE" else ("critical" if verdict_badge == "RISKY" else "warning"), data_type="HYPOTHETICAL_SIMULATION"),
                AIKpiMetric(label=_L(eff_lang, "Baseline Profit", "ಪ್ರಸ್ತುತ ಲಾಭ", "वर्तमान मुनाफा"), value=f"₹{sim['total_baseline_monthly_profit']:,.2f}", tone="neutral"),
                AIKpiMetric(label=_L(eff_lang, "Simulated Profit (P50)", "ಅಂದಾಜು ಲಾಭ (P50)", "अनुमानित मुनाफा"), value=f"₹{p50:,.2f}", delta=f"{sim['monthly_profit_delta']:+,.2f}", tone="positive" if sim["monthly_profit_delta"] >= 0 else "critical", data_type="HYPOTHETICAL_SIMULATION"),
            ]
            state.charts.append(
                AIChartSpec(
                    chart_id="price_elasticity_compare",
                    title=_L(eff_lang, f"Baseline vs Simulated P&L ({val:+.1f}%)", f"ಬೆಲೆ ಬದಲಾವಣೆ ಅಂದಾಜು ({val:+.1f}%)", f"कीमत बदलाव अनुमान ({val:+.1f}%)"),
                    chart_type="bar",
                    unit_prefix="₹",
                    data_type="HYPOTHETICAL_SIMULATION",
                    series_label=_L(eff_lang, "Baseline", "ಪ್ರಸ್ತುತ", "वर्तमान"),
                    secondary_label=_L(eff_lang, "Simulated (P50)", "ಅಂದಾಜು (P50)", "अनुमानित (P50)"),
                    points=[
                        AIChartPoint(label=_L(eff_lang, "Revenue", "ಮಾರಾಟ", "बिक्री"), value=sim["total_baseline_monthly_revenue"], secondary_value=sim["total_simulated_monthly_revenue"]),
                        AIChartPoint(label=_L(eff_lang, "Profit", "ಲಾಭ", "मुनाफा"), value=sim["total_baseline_monthly_profit"], secondary_value=sim["total_simulated_monthly_profit"]),
                    ],
                )
            )
        state.reply_md = _L(
            eff_lang,
            f"**[{verdict_badge}]** Testing a **{val:+.1f}% price change** across 500 Monte Carlo runs: expected profit changes by **{sim['monthly_profit_delta']:+,.2f}** (₹{sim['total_baseline_monthly_profit']:,.2f} → **₹{p50:,.2f}**, realistic range **₹{p10:,.0f}–₹{p90:,.0f}**).{warn_line_en}\n\n{sim['recommendation']} *(Category elasticity {sim['elasticity_coefficient']}, includes 33% cannibalization & Khata cash check.)*",
            f"**[{verdict_badge}]** ಬೆಲೆಯನ್ನು **{val:+.1f}% ಬದಲಾಯಿಸಿದರೆ** (500 ರನ್ ಸಿಮ್ಯುಲೇಶನ್) ಅಂದಾಜು ಲಾಭ **{sim['monthly_profit_delta']:+,.2f}** ರಷ್ಟು ಬದಲಾಗಬಹುದು (₹{sim['total_baseline_monthly_profit']:,.2f} → **₹{p50:,.2f}**, ವ್ಯಾಪ್ತಿ **₹{p10:,.0f}–₹{p90:,.0f}**).{warn_line_kn}\n\n{translate_text(sim['recommendation'], 'kn')}",
            f"**[{verdict_badge}]** **{val:+.1f}% कीमत बदलाव** पर मुनाफे में अनुमानित अंतर **{sim['monthly_profit_delta']:+,.2f}** हो सकता है (रेंज **₹{p10:,.0f}–₹{p90:,.0f}**)।",
        )


def handle_khata_receivables(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok_k, khata = state.trace.run_tool("CustomerIntelligenceAgent", "khata_receivables", "Inspect Customer Khata Ledger", state.role, lambda: tool_khata_receivables(state.db, state.ctx))
    if not ok_k:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Customer Khata Receivables", "ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ", "ग्राहक खाता बकाया"))
        return

    state.verified_dict["khata"] = khata
    state.trace.add_agent("CustomerIntelligenceAgent", f"Scanned {khata['total_customers']} customer(s); ₹{khata['total_receivable']:,.2f} total due.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Total Khata Due", "ಒಟ್ಟು ಖಾತಾ ಬಾಕಿ", "कुल खाता बकाया"), value=f"₹{khata['total_receivable']:,.2f}", tone="warning" if khata["total_receivable"] > 0 else "positive"),
            AIKpiMetric(label=_L(eff_lang, "Customers With Balance", "ಬಾಕಿ ಇರುವ ಗ್ರಾಹಕರು", "बकाया ग्राहक"), value=str(khata["debtors_count"]), tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Pending Credit Bills", "ಬಾಕಿ ಉದ್ರಿ ಬಿಲ್‌ಗಳು", "बकाया उधार बिल"), value=str(len(khata["pending_credit_invoices"])), tone="neutral"),
        ]
        if khata["top_debtors"]:
            state.tables.append(
                AITableSpec(
                    table_id="khata_table",
                    title=_L(eff_lang, "Top Pending Customer Khata Balances", "ಪ್ರಮುಖ ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ ಪಟ್ಟಿ", "प्रमुख बकाया खाता सूची"),
                    columns=[_L(eff_lang, "Customer", "ಗ್ರಾಹಕ", "ग्राहक"), _L(eff_lang, "Phone", "ಮೊಬೈಲ್", "फ़ोन"), _L(eff_lang, "Outstanding (₹)", "ಬಾಕಿ (₹)", "बकाया (₹)")],
                    rows=[[d["name"], d["phone"] or "—", f"₹{d['outstanding_balance']:,.2f}"] for d in khata["top_debtors"]],
                )
            )
    if khata["top_debtors"]:
        top_list = "\n".join(f"- **{d['name']}** ({d['phone'] or '—'}): **₹{d['outstanding_balance']:,.2f}**" for d in khata["top_debtors"][:5])
        state.reply_md = _L(
            eff_lang,
            f"Total pending Customer Khata receivable is **₹{khata['total_receivable']:,.2f}** across **{khata['debtors_count']}** account(s):\n\n{top_list}",
            f"ಗ್ರಾಹಕರಿಂದ ಬರಬೇಕಾದ ಒಟ್ಟು ಖಾತಾ ಬಾಕಿ **₹{khata['total_receivable']:,.2f}** (**{khata['debtors_count']}** ಗ್ರಾಹಕರು):\n\n{top_list}",
            f"ग्राहकों से कुल बकाया खाता राशि **₹{khata['total_receivable']:,.2f}** है (**{khata['debtors_count']}** ग्राहक):\n\n{top_list}",
        )
    else:
        state.reply_md = _L(eff_lang, "Zero pending Customer Khata dues right now.", "ಸದ್ಯ ಯಾವುದೇ ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ ಇಲ್ಲ.", "अभी किसी ग्राहक पर कोई खाता बकाया नहीं है।")
    state.actions = [AIActionShortcut(label=_L(eff_lang, "Open Customers & Khata", "ಗ್ರಾಹಕರ ಖಾತಾ ತೆರೆಯಿರಿ", "ग्राहक खाता खोलें"), target_tab="customers")]


def handle_cash_till(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok_c, till = state.trace.run_tool("FinancialAnalysisAgent", "cash_till_status", "Inspect Live Cash Register Shift", state.role, lambda: tool_cash_till_status(state.db, state.ctx))
    if not ok_c:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Cash Register Drawer Inspection", "ನಗದು ಗಲ್ಲಾಪೆಟ್ಟಿಗೆ ಪರಿಶೀಲನೆ", "कैश ड्रॉअर जाँच"))
        return

    state.verified_dict["cash_till"] = till
    state.trace.add_agent("FinancialAnalysisAgent", "Verified current user's cash drawer shift totals.")
    if till["has_open_shift"] and till["open_shift"]:
        s = till["open_shift"]
        if state.is_deep:
            state.kpis = [
                AIKpiMetric(label=_L(eff_lang, "Shift Status", "ಶಿಫ್ಟ್ ಸ್ಥಿತಿ", "शिफ्ट स्थिति"), value="OPEN", tone="positive"),
                AIKpiMetric(label=_L(eff_lang, "Expected Cash", "ನಿರೀಕ್ಷಿತ ನಗದು", "अपेक्षित कैश"), value=f"₹{s['expected_cash']:,.2f}", tone="info"),
                AIKpiMetric(label=_L(eff_lang, "Cash Sales", "ನಗದು ಮಾರಾಟ", "नकद बिक्री"), value=f"₹{s['cash_sales']:,.2f}", tone="neutral"),
            ]
        state.reply_md = _L(
            eff_lang,
            f"Your cash drawer shift (#{s['shift_id']}) is **OPEN** since {s['opened_at']} (float ₹{s['opening_float']:,.2f}). Expected drawer cash right now is **₹{s['expected_cash']:,.2f}** (cash sales ₹{s['cash_sales']:,.2f}).",
            f"ನಿಮ್ಮ ನಗದು ಗಲ್ಲಾಪೆಟ್ಟಿಗೆ (#{s['shift_id']}) **ತೆರೆದಿದೆ** (ಆರಂಭಿಕ ನಗದು ₹{s['opening_float']:,.2f}). ಸದ್ಯ ಡ್ರಾಯರ್‌ನಲ್ಲಿ ಇರಬೇಕಾದ ನಗದು **₹{s['expected_cash']:,.2f}**.",
            f"आपका कैश ड्रॉअर शिफ्ट (#{s['shift_id']}) **खुला** है। अपेक्षित नकद राशि **₹{s['expected_cash']:,.2f}** है।",
        )
    else:
        state.reply_md = _L(eff_lang, "Your cash drawer shift is currently **CLOSED**.", "ನಗದು ಗಲ್ಲಾಪೆಟ್ಟಿಗೆ (Shift) ಸದ್ಯ **ಮುಚ್ಚಲಾಗಿದೆ**.", "कैश ड्रॉअर शिफ्ट अभी **बंद** है।")


def handle_gstr1_report(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok_g, gst = state.trace.run_tool("FinancialAnalysisAgent", "gstr1_summary", "Compile GSTR-1 Tax Statement Summary", state.role, lambda: tool_gstr1_summary(state.db, state.ctx))
    if not ok_g:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "GST Tax Filing & GSTR-1 Reports", "ಜಿಎಸ್‌ಟಿ ಮತ್ತು GSTR-1 ವರದಿ", "जीएसटी और GSTR-1 रिपोर्ट"))
        return

    state.verified_dict["gstr1_summary"] = gst
    s = gst["summary"]
    state.trace.add_agent("FinancialAnalysisAgent", f"Compiled GSTR-1 summary for {s['net_invoices']} net invoices.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Taxable Value", "ತೆರಿಗೆ ಅರ್ಹ ಮೌಲ್ಯ", "कर योग्य राशि"), value=f"₹{s['total_taxable_value']:,.2f}", tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Total GST Collected", "ಒಟ್ಟು GST ತೆರಿಗೆ", "कुल GST"), value=f"₹{s['total_tax']:,.2f}", delta=f"CGST ₹{s['total_cgst']:,.0f} + SGST ₹{s['total_sgst']:,.0f}", tone="positive"),
            AIKpiMetric(label=_L(eff_lang, "Grand Total Billed", "ಒಟ್ಟು ಬಿಲ್ ಮೊತ್ತ", "कुल बिल राशि"), value=f"₹{s['grand_total']:,.2f}", tone="neutral"),
        ]
    state.reply_md = _L(
        eff_lang,
        f"GSTR-1 summary (`{s['start_date']}` to `{s['end_date']}`): **{s['net_invoices']}** net bill(s), taxable value **₹{s['total_taxable_value']:,.2f}**, total GST **₹{s['total_tax']:,.2f}** (B2B bills: **{gst['b2b_count']}**).",
        f"GSTR-1 ತೆರಿಗೆ ಸಾರಾಂಶ (`{s['start_date']}` – `{s['end_date']}`): ಒಟ್ಟು **{s['net_invoices']}** ಬಿಲ್‌ಗಳು, ತೆರಿಗೆ ಅರ್ಹ ಮೌಲ್ಯ **₹{s['total_taxable_value']:,.2f}**, ಒಟ್ಟು GST ತೆರಿಗೆ **₹{s['total_tax']:,.2f}**.",
        f"GSTR-1 सारांश (`{s['start_date']}` से `{s['end_date']}`): **{s['net_invoices']}** बिल, कुल GST **₹{s['total_tax']:,.2f}**।",
    )
