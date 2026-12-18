from __future__ import annotations

import re
from sqlalchemy import desc

from app.models.ai import AIApproval, AIMemory, AIWorkflow, utc_now
from app.models.business import RoleEnum
from app.schemas.ai_ultra import AIActionShortcut, AIKpiMetric, AITableSpec
from app.smartstock_ai.handlers.shared import TurnState, _L, approval_to_out
from app.smartstock_ai.monitoring.proactive_engine import (
    build_daily_briefing,
    create_ai_workflow,
    execute_workflow,
)
from app.smartstock_ai.multimodal.language_engine import localize_restriction_notice, translate_text
from app.smartstock_ai.security.guard import contains_secret_pattern, is_tool_allowed, redact_secrets
from app.smartstock_ai.tools.read_tools import tool_audit_and_anomalies, tool_financial_pnl, tool_workspace_overview


def handle_manage_approvals(state: TurnState) -> None:
    role = state.role
    eff_lang = state.eff_lang
    db = state.db
    ctx = state.ctx
    bid = state.bid
    trace = state.trace

    if role not in (RoleEnum.OWNER.value, RoleEnum.MANAGER.value):
        trace.record_tool_result(
            agent_name="ReportingAgent",
            tool_name="MANAGE_APPROVALS",
            label="Review Approval Drafts",
            status="DENIED",
            ms=1,
            summary=f"Role '{role}' denied",
        )
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, "Reviewing Approval Drafts")
        return

    q_ap = db.query(AIApproval).filter(AIApproval.business_id == bid).order_by(desc(AIApproval.created_at))
    pending_rows = [r for r in q_ap.limit(20).all() if r.status == "PENDING"]
    display_rows = pending_rows[:6] if pending_rows else q_ap.limit(3).all()
    state.approval_ids = [r.id for r in display_rows]
    state.verified_dict["pending_approvals_count"] = len(pending_rows)
    state.verified_dict["approvals"] = [approval_to_out(r).model_dump() for r in display_rows]
    trace.add_agent("ReportingAgent", f"Loaded {len(pending_rows)} pending approval draft(s) inline for review.")

    brief_note = ""
    if any(w in state.normalized_q.lower() for w in ["briefing", "alert", "summary", "ವರದಿ", "ಎಚ್ಚರಿಕೆ", "रिपोर्ट"]):
        ok_b, brief = trace.run_tool("ReportingAgent", "daily_briefing", "Check Alerts & Briefing", role, lambda: build_daily_briefing(db, ctx))
        if ok_b and brief:
            state.verified_dict["briefing"] = brief.model_dump()
            if eff_lang == "kn":
                brief_note = (
                    f"\n\n**ಇಂದಿನ ವ್ಯಾಪಾರ ಮತ್ತು ಎಚ್ಚರಿಕೆ ಸಾರಾಂಶ ({len(brief.top_risks)} ಸಕ್ರಿಯ):** "
                    f"ಇಂದಿನ ಮಾರಾಟ **{brief.kpis[0].value if brief.kpis else '₹0.00'}** · "
                    f"ಈ ತಿಂಗಳ ಲಾಭ **{brief.kpis[1].value if len(brief.kpis) > 1 else '₹0.00'}**"
                )
                if brief.top_risks:
                    brief_note += "\n" + "\n".join(f"- **{translate_text(a.title, 'kn')}**" for a in brief.top_risks[:3])
            else:
                brief_note = (
                    f"\n\n**Today's Store Pulse ({len(brief.top_risks)} active alert(s)):** "
                    f"Today's sales **{brief.kpis[0].value if brief.kpis else '₹0.00'}**, "
                    f"MTD profit **{brief.kpis[1].value if len(brief.kpis) > 1 else '₹0.00'}**."
                )
                if brief.top_risks:
                    brief_note += "\n" + "\n".join(f"- **{a.title}** ({a.severity})" for a in brief.top_risks[:3])

    if pending_rows:
        state.reply_md = _L(
            eff_lang,
            f"You have **{len(pending_rows)} pending approval draft(s)** waiting for review below. Click **Approve & Execute** to apply changes or **Reject** to cancel:{brief_note}",
            f"ಪರಿಶೀಲನೆಗೆ **{len(pending_rows)} ಬಾಕಿ ಇರುವ ಅನುಮೋದನೆ ಡ್ರಾಫ್ಟ್(ಗಳು)** ಇವೆ. ಕೆಳಗಿನ ಕಾರ್ಡ್‌ನಲ್ಲಿ **ಅನುಮೋದಿಸಿ ಮತ್ತು ಕಾರ್ಯಗತಗೊಳಿಸಿ** ಅಥವಾ **ತಿರಸ್ಕರಿಸಿ** ಒತ್ತಿ:{brief_note}",
            f"नीचे **{len(pending_rows)} बकाया मंज़ूरी ड्राफ्ट** समीक्षा के लिए तैयार हैं। बदलाव लागू करने के लिए **मंज़ूर करें** दबाएँ:{brief_note}",
        )
    elif display_rows:
        state.reply_md = _L(
            eff_lang,
            f"All drafts have been reviewed — zero pending approvals right now. Here are your most recent completed/rejected drafts:{brief_note}",
            f"ಸದ್ಯ ಯಾವುದೇ ಅನುಮೋದನೆ ಬಾಕಿ ಇಲ್ಲ. ನಿಮ್ಮ ಇತ್ತೀಚಿನ ಡ್ರಾಫ್ಟ್ ದಾಖಲೆಗಳು ಕೆಳಗಿವೆ:{brief_note}",
            f"अभी कोई ड्राफ्ट लंबित नहीं है। आपके हालिया ड्राफ्ट नीचे हैं:{brief_note}",
        )
    else:
        state.reply_md = _L(
            eff_lang,
            f"No approval drafts exist yet. Ask me to prepare a Purchase Order draft, stock adjustment, or expense entry anytime.{brief_note}",
            f"ಇನ್ನೂ ಯಾವುದೇ ಅನುಮೋದನೆ ಡ್ರಾಫ್ಟ್‌ಗಳಿಲ್ಲ. ಖರೀದಿ ಆರ್ಡರ್ ಡ್ರಾಫ್ಟ್ ಅಥವಾ ಸ್ಟಾಕ್ ತಿದ್ದುಪಡಿ ಕೇಳಿದಾಗ ಅವು ಇಲ್ಲಿ ಕಾಣಿಸುತ್ತವೆ.{brief_note}",
            f"अभी कोई मंज़ूरी ड्राफ्ट नहीं है। जब आप Purchase Order ड्राफ्ट या स्टॉक सुधार कहेंगे तो वह यहाँ दिखेगा।{brief_note}",
        )
        state.actions = [AIActionShortcut(label=_L(eff_lang, "Prepare Low-Stock PO Draft", "ಕಡಿಮೆ ಸ್ಟಾಕ್ PO ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "कम स्टॉक PO ड्राफ्ट बनाएँ"), prompt="Prepare a purchase draft for low stock products")]
    state.follow_ups = [
        _L(eff_lang, "Check low stock & prepare PO draft", "ಕಡಿಮೆ ಸ್ಟಾಕ್ ನೋಡಿ PO ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "कम स्टॉक चेक करके PO ड्राफ्ट बनाओ"),
        _L(eff_lang, "Show today's store alerts & briefing", "ಇಂದಿನ ಎಚ್ಚರಿಕೆ ಮತ್ತು ವರದಿ ತೋರಿಸಿ", "आज की रिपोर्ट और अलर्ट दिखाओ"),
    ]


def handle_manage_memories(state: TurnState) -> None:
    role = state.role
    eff_lang = state.eff_lang
    memories = state.memories
    if role not in (RoleEnum.OWNER.value, RoleEnum.MANAGER.value):
        state.trace.record_tool_result(
            agent_name="ReportingAgent",
            tool_name="MANAGE_MEMORIES",
            label="Inspect Workspace Memory Rules",
            status="DENIED",
            ms=1,
            summary=f"Role '{role}' denied",
        )
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, "Store Memory Rules")
        return

    state.trace.add_agent("ReportingAgent", f"Loaded {len(memories)} saved workspace rule(s).")
    if memories:
        lines = "\n".join(f"- **{m.memory_key}** (`{m.category}`): {m.memory_value}" for m in memories[:15])
        state.reply_md = _L(
            eff_lang,
            f"Here are your **{len(memories)}** saved store rules for **{state.ctx.business.name}**:\n\n{lines}\n\nTo add a new rule, just say *\"Remember that ...\"*.",
            f"**{state.ctx.business.name}** ಅಂಗಡಿಯಲ್ಲಿ ಉಳಿಸಲಾದ **{len(memories)}** ನಿಯಮಗಳು:\n\n{lines}\n\nಹೊಸ ನಿಯಮ ಸೇರಿಸಲು *\"ಇದನ್ನು ನೆನಪಿಟ್ಟುಕೊ...\"* ಎಂದು ಬರೆಯಿರಿ.",
            f"**{state.ctx.business.name}** के लिए सेव किए गए **{len(memories)}** नियम:\n\n{lines}",
        )
    else:
        state.reply_md = _L(
            eff_lang,
            "No store preferences saved yet. Tell me something like *\"Remember that I keep 7 days extra stock for dairy\"*.",
            "ಇನ್ನೂ ಯಾವುದೇ ಅಂಗಡಿ ನಿಯಮಗಳನ್ನು ಉಳಿಸಲಾಗಿಲ್ಲ. ಉದಾಹರಣೆಗೆ *\"ಹಾಲಿನ ಉತ್ಪನ್ನಗಳಿಗೆ 7 ದಿನಗಳ ಹೆಚ್ಚುವರಿ ಸ್ಟಾಕ್ ಇಡಬೇಕು ಎಂದು ನೆನಪಿಟ್ಟುಕೊ\"* ಎಂದು ಹೇಳಿ.",
            "अभी कोई स्टोर नियम सेव नहीं है। आप *\"याद रखो कि दूध का 7 दिन का अतिरिक्त स्टॉक रखना है\"* लिख सकते हैं।",
        )


def handle_manage_workflows(state: TurnState) -> None:
    db = state.db
    ctx = state.ctx
    role = state.role
    eff_lang = state.eff_lang
    clean_query = state.clean_query
    trace = state.trace

    wfs = db.query(AIWorkflow).filter(AIWorkflow.business_id == state.bid).order_by(desc(AIWorkflow.created_at)).all()
    low_q = clean_query.lower()
    wants_create = any(
        k in low_q
        for k in [
            "create ", "automate ", "every morning", "every day", "every week",
            "schedule ", "ಪ್ರತಿದಿನ", "ರಚಿಸಿ", "ಸೇರಿಸಿ", "ಆಟೋಮೇಷನ್ ಮಾಡಿ", "हर सुबह", "बनाओ",
        ]
    ) and not any(k in low_q for k in ["show", "list", "view", "ತೋರಿಸಿ", "ಪಟ್ಟಿ", "दिखाओ"])
    wants_run = any(k in low_q for k in ["run ", "execute ", "trigger ", "ನಡೆಸಿ", "चलाओ"]) and wfs

    if wants_create:
        if not is_tool_allowed(role, "ENABLE_WORKFLOW"):
            trace.run_tool("ReportingAgent", "ENABLE_WORKFLOW", "Create Automation Workflow", role, lambda: None, is_mutating=True)
            state.verified_dict["rbac_restricted"] = True
            state.reply_md = localize_restriction_notice(eff_lang, role, "Creating Automation Workflows")
        else:
            rule_txt = re.sub(r"(?i)^(please\s+)?(create|add|setup|set up|make)\s+(an?\s+)?(automation|workflow)\s*[:,-]?\s*", "", clean_query).strip() or clean_query
            name_txt = rule_txt[:56]
            wf = create_ai_workflow(db, ctx, name=name_txt, natural_language_rule=rule_txt, trigger_type="SCHEDULED", requires_approval=True)
            trace.add_agent("ReportingAgent", f"Created workflow '{wf.name}'.")
            state.reply_md = _L(
                eff_lang,
                f"Automation saved: **{wf.name}**\n- Rule: *{wf.natural_language_rule}*\n- Safety: Asks for your approval before executing any changes.\n\nSay *\"Run workflow\"* anytime to trigger it immediately.",
                f"ಹೊಸ ಆಟೋಮೇಷನ್ ಉಳಿಸಲಾಗಿದೆ: **{wf.name}**\n- ನಿಯಮ: *{wf.natural_language_rule}*\n- ಸುರಕ್ಷತೆ: ಯಾವುದೇ ಬದಲಾವಣೆ ಮಾಡುವ ಮೊದಲು ನಿಮ್ಮ ಅನುಮೋದನೆ ಕೇಳುತ್ತದೆ.",
                f"नया ऑटोमेशन सेव हो गया: **{wf.name}**\n- नियम: *{wf.natural_language_rule}*",
            )
    elif wants_run:
        if not is_tool_allowed(role, "ENABLE_WORKFLOW"):
            trace.run_tool("ReportingAgent", "ENABLE_WORKFLOW", "Execute Automation Workflow", role, lambda: None, is_mutating=True)
            state.verified_dict["rbac_restricted"] = True
            state.reply_md = localize_restriction_notice(eff_lang, role, "Running Automation Workflows")
        else:
            target_wf = next((w for w in wfs if w.is_active), wfs[0])
            res_w = execute_workflow(db, ctx, target_wf)
            trace.add_agent("ReportingAgent", f"Executed workflow '{target_wf.name}': {res_w['summary']}")
            if res_w.get("created_approval_ids"):
                state.approval_ids.extend(res_w["created_approval_ids"])
            state.reply_md = _L(
                eff_lang,
                f"Ran automation **{target_wf.name}**: {res_w['summary']}",
                f"**{target_wf.name}** ಆಟೋಮೇಷನ್ ಪೂರ್ಣಗೊಂಡಿದೆ: {translate_text(res_w['summary'], 'kn')}",
                f"ऑटोमेशन **{target_wf.name}** चलाया गया: {translate_text(res_w['summary'], 'hi')}",
            )
    else:
        if role not in (RoleEnum.OWNER.value, RoleEnum.MANAGER.value):
            trace.record_tool_result(
                agent_name="ReportingAgent",
                tool_name="MANAGE_WORKFLOWS",
                label="List Automation Workflows",
                status="DENIED",
                ms=1,
                summary=f"Role '{role}' denied",
            )
            state.verified_dict["rbac_restricted"] = True
            state.reply_md = localize_restriction_notice(eff_lang, role, "Automation Workflows")
        else:
            trace.add_agent("ReportingAgent", f"Listed {len(wfs)} workflow automation(s).")
            if wfs:
                wf_lines = "\n".join(
                    f"- **{w.name}** ({'ACTIVE' if w.is_active else 'PAUSED'}, runs: {w.run_count}): *{w.natural_language_rule}*"
                    for w in wfs[:10]
                )
                state.reply_md = _L(
                    eff_lang,
                    f"Active & saved automations for **{ctx.business.name}**:\n\n{wf_lines}\n\nYou can say *\"Run workflow\"* or *\"Automate checking low stock every morning\"*.",
                    f"**{ctx.business.name}** ಅಂಗಡಿಯ ಆಟೋಮೇಷನ್ ನಿಯಮಗಳು:\n\n{wf_lines}\n\nನೀವು *\"Run workflow\"* ಅಥವಾ *\"ಪ್ರತಿದಿನ ಬೆಳಿಗ್ಗೆ ಕಡಿಮೆ ಸ್ಟಾಕ್ ಪರಿಶೀಲಿಸಲು ಆಟೋಮೇಷನ್ ಮಾಡಿ\"* ಎಂದು ಹೇಳಬಹುದು.",
                    f"**{ctx.business.name}** के ऑटोमेशन नियम:\n\n{wf_lines}",
                )
            else:
                state.reply_md = _L(
                    eff_lang,
                    "No scheduled automations yet. Just tell me in plain language — for example: *\"Automate checking low stock every morning and prepare a PO draft\"*.",
                    "ಇನ್ನೂ ಯಾವುದೇ ಆಟೋಮೇಷನ್ ಇಲ್ಲ. ಉದಾಹರಣೆಗೆ: *\"ಪ್ರತಿದಿನ ಬೆಳಿಗ್ಗೆ ಕಡಿಮೆ ಸ್ಟಾಕ್ ಪರಿಶೀಲಿಸಿ PO ಡ್ರಾಫ್ಟ್ ಮಾಡಲು ಆಟೋಮೇಷನ್ ಮಾಡಿ\"* ಎಂದು ಹೇಳಿ.",
                    "अभी कोई ऑटोमेशन नहीं है। आप सीधे लिख सकते हैं: *\"हर सुबह कम स्टॉक चेक करके PO ड्राफ्ट बनाने का ऑटोमेशन बनाओ\"*।",
                )


def handle_save_memory(state: TurnState) -> None:
    role = state.role
    eff_lang = state.eff_lang
    clean_query = state.clean_query
    if role not in (RoleEnum.OWNER.value, RoleEnum.MANAGER.value):
        state.trace.record_tool_result(
            agent_name="ReportingAgent",
            tool_name="SAVE_MEMORY",
            label="Save Workspace Memory Rule",
            status="DENIED",
            ms=1,
            summary=f"Role '{role}' denied",
            is_mutating=True,
        )
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, "Saving Workspace Rules")
        return

    cleaned_val = re.sub(
        r"(?i)^(please\s+)?(remember\s+that|save\s+preference\s*:?|set\s+preference\s*:?|ಇದನ್ನು\s*ನೆನಪಿಟ್ಟುಕೊ|ನೆನಪಿಟ್ಟುಕೊ|याद\s*रखो)\s*",
        "",
        clean_query,
    ).strip()
    if contains_secret_pattern(cleaned_val):
        state.reply_md = _L(
            eff_lang,
            "Refused: SmartStock AI Memory never stores passwords, tokens, or API keys.",
            "ತಿರಸ್ಕರಿಸಲಾಗಿದೆ: ಸ್ಮಾರ್ಟ್‌ಸ್ಟಾಕ್ AI ಮೆಮೊರಿಯಲ್ಲಿ ಪಾಸ್‌ವರ್ಡ್, ಟೋಕನ್ ಅಥವಾ API ಕೀಗಳನ್ನು ಎಂದಿಗೂ ಉಳಿಸುವುದಿಲ್ಲ.",
            "अस्वीकृत: SmartStock AI मेमोरी में पासवर्ड या API कुंजी कभी सेव नहीं की जाती।",
        )
        state.data_quality = "GOVERNANCE_BLOCK"
    elif not cleaned_val:
        state.reply_md = _L(
            eff_lang,
            "Tell me what rule you want me to remember (for example: *Remember that I prefer 14 days safety stock for dairy*).",
            "ನಾನು ಯಾವ ನಿಯಮವನ್ನು ನೆನಪಿಟ್ಟುಕೊಳ್ಳಬೇಕು ಎಂದು ತಿಳಿಸಿ (ಉದಾ: *ಹಾಲಿನ ಸರಕುಗಳಿಗೆ 14 ದಿನಗಳ ಸ್ಟಾಕ್ ಇಡಿ ಎಂದು ನೆನಪಿಟ್ಟುಕೊ*).",
            "कृपया वह नियम लिखें जो आप याद रखना चाहते हैं।",
        )
    else:
        mkey = f"rule_{utc_now().strftime('%Y%m%d%H%M%S')}"
        mem = AIMemory(
            business_id=state.bid,
            user_id=state.ctx.user.id,
            memory_key=mkey,
            memory_value=redact_secrets(cleaned_val),
            category="SUPPLIER" if "supplier" in state.normalized_q.lower() else ("INVENTORY_RULE" if "stock" in state.normalized_q.lower() else "PREFERENCE"),
            source="USER_EXPLICIT",
        )
        state.db.add(mem)
        state.db.flush()
        state.trace.add_agent("ReportingAgent", "Saved explicit business preference to tenant memory.")
        state.reply_md = _L(
            eff_lang,
            f"Got it — saved to **{state.ctx.business.name}** rules:\n\n> *{mem.memory_value}*\n\nI'll apply this automatically going forward.",
            f"ಸರಿ! **{state.ctx.business.name}** ನಿಯಮಗಳಲ್ಲಿ ಉಳಿಸಲಾಗಿದೆ:\n\n> *{mem.memory_value}*\n\nಮುಂದೆ ಎಲ್ಲಾ ಸಲಹೆಗಳಲ್ಲಿ ಇದನ್ನು ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಬಳಸುತ್ತೇನೆ.",
            f"ठीक है! **{state.ctx.business.name}** के नियमों में सेव किया गया:\n\n> *{mem.memory_value}*",
        )
        state.follow_ups = [_L(eff_lang, "Show all saved rules", "ಉಳಿಸಿದ ಎಲ್ಲಾ ನಿಯಮಗಳನ್ನು ತೋರಿಸಿ", "सभी सेव नियम दिखाओ")]


def handle_daily_briefing_alerts(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok_b, brief = state.trace.run_tool(
        "ReportingAgent",
        "daily_briefing",
        "Compile Daily Intelligence Briefing & Proactive Risks",
        state.role,
        lambda: build_daily_briefing(state.db, state.ctx, commit=False),
    )
    if not ok_b:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Executive Daily Business Briefing", "ದೈನಂದಿನ ವ್ಯಾಪಾರ ವರದಿ", "दैनिक बिज़नेस रिपोर्ट"))
        return

    state.verified_dict["briefing"] = brief.model_dump()
    state.trace.add_agent("ReportingAgent", f"Ran proactive health scanner and surfaced {len(brief.top_risks)} risk alert(s).")
    if state.is_deep:
        state.kpis = brief.kpis
        state.actions = brief.recommended_actions
        if brief.top_risks:
            state.tables.append(
                AITableSpec(
                    table_id="briefing_risks",
                    title=_L(eff_lang, "Active Proactive Risk Alerts", "ಸಕ್ರಿಯ ಅಂಗಡಿ ಎಚ್ಚರಿಕೆಗಳು", "सक्रिय स्टोर अलर्ट"),
                    columns=[_L(eff_lang, "Severity", "ತೀವ್ರತೆ", "गंभीरता"), _L(eff_lang, "Risk Title", "ಎಚ್ಚರಿಕೆ", "चेतावनी"), _L(eff_lang, "What Happened", "ವಿವರ", "विवरण"), _L(eff_lang, "Recommended Action", "ಸಲಹೆ", "सुझाव")],
                    rows=[[a.severity, translate_text(a.title, eff_lang), translate_text(a.what_happened, eff_lang), translate_text(a.recommended_action, eff_lang)] for a in brief.top_risks],
                )
            )
    if eff_lang == "kn":
        risk_lines = "\n".join(f"- **{translate_text(a.title, 'kn')}** ({a.severity}): {translate_text(a.recommended_action, 'kn')}" for a in brief.top_risks[:4])
        state.reply_md = (
            f"**{state.ctx.business.name} — ಇಂದಿನ ವ್ಯಾಪಾರ ಸಾರಾಂಶ:**\n\n"
            f"- ಇಂದಿನ ಮಾರಾಟ: **{brief.kpis[0].value if brief.kpis else '₹0.00'}** · ಈ ತಿಂಗಳ ಲಾಭ: **{brief.kpis[1].value if len(brief.kpis) > 1 else '₹0.00'}**\n"
            f"- ದಾಸ್ತಾನು ಮೌಲ್ಯ: **{brief.kpis[2].value if len(brief.kpis) > 2 else '₹0.00'}** · ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ: **{brief.kpis[3].value if len(brief.kpis) > 3 else '₹0.00'}**\n\n"
            + (f"**ಗಮನಿಸಬೇಕಾದ ಎಚ್ಚರಿಕೆಗಳು ({len(brief.top_risks)}):**\n{risk_lines}" if brief.top_risks else "ಸದ್ಯ ಅಂಗಡಿಯಲ್ಲಿ ಯಾವುದೇ ತುರ್ತು ಅಪಾಯಗಳಿಲ್ಲ!")
        )
    elif eff_lang == "hi":
        risk_lines = "\n".join(f"- **{translate_text(a.title, 'hi')}** ({a.severity})" for a in brief.top_risks[:4])
        state.reply_md = (
            f"**{state.ctx.business.name} — आज की रिपोर्ट:**\n\n"
            f"- आज की बिक्री: **{brief.kpis[0].value if brief.kpis else '₹0.00'}** · इस महीने का मुनाफा: **{brief.kpis[1].value if len(brief.kpis) > 1 else '₹0.00'}**\n"
            + (f"\n**मुख्य अलर्ट ({len(brief.top_risks)}):**\n{risk_lines}" if brief.top_risks else "\nअभी कोई गंभीर चेतावनी नहीं है!")
        )
    else:
        if state.is_deep:
            state.reply_md = brief.summary_markdown
        else:
            risk_lines = "\n".join(f"- **{a.title}** ({a.severity}) — {a.recommended_action}" for a in brief.top_risks[:4])
            state.reply_md = (
                f"Here's today's pulse for **{state.ctx.business.name}**: today's sales **{brief.kpis[0].value if brief.kpis else '₹0.00'}**, MTD profit **{brief.kpis[1].value if len(brief.kpis) > 1 else '₹0.00'}**, Khata due **{brief.kpis[3].value if len(brief.kpis) > 3 else '₹0.00'}**.\n\n"
                + (f"**Active alerts ({len(brief.top_risks)}):**\n{risk_lines}" if brief.top_risks else "Everything looks healthy with no urgent store alerts.")
            )
    state.follow_ups = [_L(eff_lang, "Prepare a replenishment PO draft", "ಕಡಿಮೆ ಸ್ಟಾಕ್‌ಗೆ PO ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "कम स्टॉक के लिए PO ड्राफ्ट बनाओ")]


def handle_audit_anomalies(state: TurnState) -> None:
    eff_lang = state.eff_lang
    ok_a, aud = state.trace.run_tool("ReportingAgent", "audit_anomalies", "Inspect Security Audit Trail & Anomalies", state.role, lambda: tool_audit_and_anomalies(state.db, state.ctx))
    if not ok_a:
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, state.role, _L(eff_lang, "Audit Logs & Financial Anomaly Review", "ಆಡಿಟ್ ಮತ್ತು ಅಸಹಜ ವಹಿವಾಟು ಪರಿಶೀಲನೆ", "ऑडिट व अनियमितता रिपोर्ट"))
        return

    state.verified_dict["audit_anomalies"] = aud
    state.trace.add_agent("ReportingAgent", f"Audited {len(aud['pending_system_anomalies'])} anomaly alerts and recent audit trail.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "System Anomalies", "ಅಸಹಜ ಎಚ್ಚರಿಕೆಗಳು", "सिस्टम अनियमितताएँ"), value=str(len(aud["pending_system_anomalies"])), tone="warning"),
            AIKpiMetric(label=_L(eff_lang, "Active AI Alerts", "AI ಎಚ್ಚರಿಕೆಗಳು", "सक्रिय AI अलर्ट"), value=str(len(aud["active_ai_alerts"])), tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Audit Events", "ಆಡಿಟ್ ದಾಖಲೆಗಳು", "ऑडिट रिकॉर्ड"), value=str(len(aud["recent_audit_events"])), tone="neutral"),
        ]
        if aud["recent_audit_events"]:
            state.tables.append(
                AITableSpec(
                    table_id="audit_events_table",
                    title=_L(eff_lang, "Recent Immutable Audit Log Events", "ಇತ್ತೀಚಿನ ಆಡಿಟ್ ದಾಖಲೆಗಳು", "हाल के ऑडिट लॉग"),
                    columns=[_L(eff_lang, "Action", "ಕ್ರಿಯೆ", "कार्य"), _L(eff_lang, "Entity", "ವಿಭಾಗ", "इकाई"), "ID", _L(eff_lang, "Timestamp", "ಸಮಯ", "समय")],
                    rows=[[e["action"], e["entity_type"] or "—", e["entity_id"] or "—", e["created_at"]] for e in aud["recent_audit_events"][:8]],
                )
            )
    state.reply_md = _L(
        eff_lang,
        f"Currently tracking **{len(aud['pending_system_anomalies'])}** system anomaly alert(s), **{len(aud['active_ai_alerts'])}** active AI alert(s), and **{len(aud['recent_audit_events'])}** recent audit events.",
        f"ಸದ್ಯ **{len(aud['pending_system_anomalies'])}** ಅಸಹಜ ವಹಿವಾಟು ಎಚ್ಚರಿಕೆಗಳು, **{len(aud['active_ai_alerts'])}** AI ಅಲರ್ಟ್‌ಗಳು ಮತ್ತು **{len(aud['recent_audit_events'])}** ಇತ್ತೀಚಿನ ಆಡಿಟ್ ದಾಖಲೆಗಳಿವೆ.",
        f"अभी **{len(aud['pending_system_anomalies'])}** अनियमितता अलर्ट और **{len(aud['active_ai_alerts'])}** AI चेतावनी दर्ज हैं।",
    )


def handle_general_business_assist(state: TurnState) -> None:
    eff_lang = state.eff_lang
    trace = state.trace
    _ok_w, ws = trace.run_tool("ReportingAgent", "workspace_overview", "Workspace Health Heartbeat", state.role, lambda: tool_workspace_overview(state.db, state.ctx))
    ws_data = ws or {"business_name": state.ctx.business.name, "active_skus": 0, "low_stock_skus": 0, "out_of_stock_skus": 0, "open_purchase_orders": 0, "active_ai_alerts": 0, "cash_shift_open": False}
    state.verified_dict["workspace_overview"] = ws_data
    pnl_note = ""
    if is_tool_allowed(state.role, "financial_pnl"):
        ok_p, pnl = trace.run_tool("FinancialAnalysisAgent", "financial_pnl", "Recent 30d P&L Snapshot", state.role, lambda: tool_financial_pnl(state.db, state.ctx, days=30))
        if ok_p and pnl:
            state.verified_dict["financial_pnl"] = pnl
            pnl_note = _L(
                eff_lang,
                f"- **30-Day Sales & Profit:** **₹{pnl['net_sales']:,.2f}** ({pnl['invoices_count']} bills) · Operating profit **₹{pnl['operating_profit']:,.2f}**\n",
                f"- **30 ದಿನದ ಮಾರಾಟ ಮತ್ತು ಲಾಭ:** **₹{pnl['net_sales']:,.2f}** ({pnl['invoices_count']} ಬಿಲ್) · ನಿವ್ವಳ ಲಾಭ **₹{pnl['operating_profit']:,.2f}**\n",
                f"- **30 दिन की बिक्री व मुनाफा:** **₹{pnl['net_sales']:,.2f}** · शुद्ध मुनाफा **₹{pnl['operating_profit']:,.2f}**\n",
            )
            trace.add_agent("FinancialAnalysisAgent", "Checked 30-day revenue & profit pulse.")

    trace.add_agent("ReportingAgent", f"Reviewed live store status for {ws_data['business_name']}.")
    if state.is_deep:
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Active SKUs", "ಸಕ್ರಿಯ ವಸ್ತುಗಳು", "सक्रिय आइटम"), value=str(ws_data["active_skus"]), delta=f"{ws_data['low_stock_skus']} low", tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Open POs", "ಬಾಕಿ POಗಳು", "खुले ऑर्डर"), value=str(ws_data["open_purchase_orders"]), tone="warning" if ws_data["open_purchase_orders"] > 0 else "positive"),
            AIKpiMetric(label=_L(eff_lang, "Active Alerts", "ಸಕ್ರಿಯ ಎಚ್ಚರಿಕೆ", "सक्रिय अलर्ट"), value=str(ws_data["active_ai_alerts"]), tone="critical" if ws_data["active_ai_alerts"] > 0 else "positive"),
        ]
    state.reply_md = _L(
        eff_lang,
        f"Here's a quick live snapshot of **{ws_data['business_name']}**:\n\n{pnl_note}- **Inventory:** **{ws_data['active_skus']}** active items (**{ws_data['low_stock_skus']}** low on stock, **{ws_data['out_of_stock_skus']}** out of stock)\n- **Operations:** **{ws_data['open_purchase_orders']}** open PO(s) · **{ws_data['active_ai_alerts']}** alert(s) · Cash till **{'OPEN' if ws_data['cash_shift_open'] else 'CLOSED'}**",
        f"**{ws_data['business_name']}** ಅಂಗಡಿಯ ಪ್ರಸ್ತುತ ಸ್ಥಿತಿ:\n\n{pnl_note}- **ದಾಸ್ತಾನು:** **{ws_data['active_skus']}** ವಸ್ತುಗಳು (**{ws_data['low_stock_skus']}** ಕಡಿಮೆ ಸ್ಟಾಕ್, **{ws_data['out_of_stock_skus']}** ಖಾಲಿ)\n- **ಕಾರ್ಯಾಚರಣೆ:** **{ws_data['open_purchase_orders']}** ಬಾಕಿ PO · **{ws_data['active_ai_alerts']}** ಎಚ್ಚರಿಕೆಗಳು · ಕ್ಯಾಶ್ ಶಿಫ್ಟ್ **{'ತೆರೆದಿದೆ' if ws_data['cash_shift_open'] else 'ಮುಚ್ಚಲಾಗಿದೆ'}**",
        f"**{ws_data['business_name']}** का लाइव स्टेटस:\n\n{pnl_note}- **स्टॉक:** **{ws_data['active_skus']}** आइटम (**{ws_data['low_stock_skus']}** कम स्टॉक)\n- **संचालन:** **{ws_data['open_purchase_orders']}** खुले PO · **{ws_data['active_ai_alerts']}** अलर्ट।",
    )
    state.follow_ups = [
        _L(eff_lang, "Check profit, low stock & prepare a PO draft", "ಲಾಭ, ಕಡಿಮೆ ಸ್ಟಾಕ್ ನೋಡಿ ಖರೀದಿ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ", "मुनाफा व कम स्टॉक देखकर PO ड्राफ्ट बनाओ"),
        _L(eff_lang, "Show pending approvals", "ಬಾಕಿ ಇರುವ ಅನುಮೋದನೆ ತೋರಿಸಿ", "लंबित मंज़ूरी दिखाओ"),
    ]
