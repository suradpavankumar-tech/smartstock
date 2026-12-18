from __future__ import annotations

import json
from sqlalchemy import desc

from app.models.ai import AIDocument
from app.schemas.ai_ultra import AIKpiMetric, AITableSpec
from app.smartstock_ai.handlers.shared import TurnState, _L, approval_to_out
from app.smartstock_ai.multimodal.language_engine import localize_restriction_notice
from app.smartstock_ai.security.guard import is_tool_allowed
from app.smartstock_ai.tools.write_tools import build_document_import_draft


def handle_manage_documents(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    if not is_tool_allowed(role, "document_analysis"):
        state.trace.run_tool("DocumentIntelligenceAgent", "document_analysis", "List Uploaded Documents", role, lambda: None)
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, "Store Documents & Supplier Bills")
        return

    docs = (
        state.db.query(AIDocument)
        .filter(AIDocument.business_id == state.bid)
        .order_by(desc(AIDocument.created_at))
        .limit(10)
        .all()
    )
    state.trace.add_agent("DocumentIntelligenceAgent", f"Listed {len(docs)} uploaded document(s).")
    if docs:
        doc_lines = "\n".join(
            f"- `{d.filename}` ({d.document_type}) · {json.loads(d.extracted_json or '{}').get('items_count', 0)} items"
            for d in docs
        )
        state.reply_md = _L(
            eff_lang,
            f"Here are your **{len(docs)}** recently uploaded store files:\n\n{doc_lines}\n\nSay *\"Analyze uploaded document\"* or attach a new file with **+** below.",
            f"ಇತ್ತೀಚೆಗೆ ಅಪ್‌ಲೋಡ್ ಮಾಡಲಾದ **{len(docs)}** ಫೈಲ್‌ಗಳು:\n\n{doc_lines}\n\nಹೊಸ ಬಿಲ್ ಅಥವಾ CSV/XLSX ಸೇರಿಸಲು ಕೆಳಗಿನ **+** ಬಟನ್ ಒತ್ತಿ.",
            f"हाल ही में अपलोड की गई **{len(docs)}** फ़ाइलें:\n\n{doc_lines}",
        )
    else:
        state.reply_md = _L(
            eff_lang,
            "No documents uploaded yet. Click the **+** button in the search bar to attach a supplier bill, quote, CSV, XLSX, or photo.",
            "ಇನ್ನೂ ಯಾವುದೇ ಬಿಲ್ ಅಥವಾ ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಆಗಿಲ್ಲ. ಸರ್ಚ್ ಬಾರ್‌ನಲ್ಲಿರುವ **+** ಬಟನ್ ಒತ್ತಿ ಫೈಲ್ ಸೇರಿಸಿ.",
            "अभी कोई फ़ाइल अपलोड नहीं हुई है। सर्च बार में **+** बटन दबाकर बिल या CSV अपलोड करें।",
        )


def handle_document_analysis(state: TurnState) -> None:
    eff_lang = state.eff_lang
    role = state.role
    db = state.db
    bid = state.bid
    if not is_tool_allowed(role, "document_analysis"):
        state.trace.run_tool("DocumentIntelligenceAgent", "document_analysis", "Analyze Uploaded Document", role, lambda: None)
        state.verified_dict["rbac_restricted"] = True
        state.reply_md = localize_restriction_notice(eff_lang, role, "Document Analysis & Invoice Parsing")
        return

    doc = None
    if state.document_id:
        doc = db.query(AIDocument).filter(AIDocument.id == state.document_id, AIDocument.business_id == bid).first()
    if not doc:
        doc = db.query(AIDocument).filter(AIDocument.business_id == bid).order_by(desc(AIDocument.created_at)).first()
    if not doc:
        state.reply_md = _L(eff_lang, "No uploaded document found yet. Click **+** in the search bar to upload a bill, quote, CSV, or XLSX file.", "ಇನ್ನೂ ಯಾವುದೇ ದಾಖಲೆ ಅಪ್‌ಲೋಡ್ ಆಗಿಲ್ಲ. ಸರ್ಚ್ ಬಾರ್‌ನಲ್ಲಿರುವ **+** ಬಟನ್ ಮೂಲಕ ಬಿಲ್ ಅಥವಾ CSV ಫೈಲ್ ಸೇರಿಸಿ.", "अभी कोई दस्तावेज़ अपलोड नहीं हुआ है।")
        return

    extracted = json.loads(doc.extracted_json or "{}")
    state.verified_dict["document"] = {"filename": doc.filename, "document_type": doc.document_type, "extracted": extracted}
    state.trace.add_agent("DocumentIntelligenceAgent", f"Analyzed '{doc.filename}' ({doc.document_type}): {extracted.get('items_count', 0)} lines parsed.")
    lines = extracted.get("line_items", [])
    if state.is_deep and lines:
        state.tables.append(
            AITableSpec(
                table_id="doc_items_table",
                title=_L(eff_lang, f"Extracted Items — {doc.filename}", f"ಫೈಲ್ ವಿವರಗಳು — {doc.filename}", f"निकाले गए आइटम — {doc.filename}"),
                columns=[_L(eff_lang, "Line Item", "ವಸ್ತು", "आइटम"), _L(eff_lang, "Qty", "ಪ್ರಮಾಣ", "मात्रा"), _L(eff_lang, "Unit Cost", "ದರ", "दर"), _L(eff_lang, "Matched SKU", "ಹೊಂದಾಣಿಕೆ", "मैच"), _L(eff_lang, "Cost Delta", "ಬೆಲೆ ಬದಲಾವಣೆ", "अंतर")],
                rows=[[l.get("item_name", ""), str(l.get("quantity", 0)), f"₹{float(l.get('unit_cost', 0)):,.2f}", l.get("matched_product_name") or "Unmatched", f"{l['cost_change_percent']:+.1f}%" if l.get("cost_change_percent") is not None else "—"] for l in lines[:15]],
            )
        )
        state.kpis = [
            AIKpiMetric(label=_L(eff_lang, "Line Items", "ಒಟ್ಟು ಸಾಲುಗಳು", "कुल आइटम"), value=str(extracted.get("items_count", 0)), tone="info"),
            AIKpiMetric(label=_L(eff_lang, "Catalog Matches", "ಹೊಂದಾಣಿಕೆ ವಸ್ತುಗಳು", "कैटलॉग मैच"), value=str(extracted.get("matched_items_count", 0)), tone="positive" if extracted.get("matched_items_count", 0) > 0 else "warning"),
            AIKpiMetric(label=_L(eff_lang, "Computed Subtotal", "ಒಟ್ಟು ಮೊತ್ತ", "कुल राशि"), value=f"₹{extracted.get('math_check', {}).get('computed_subtotal', 0):,.2f}", tone="neutral"),
        ]
    if is_tool_allowed(role, "IMPORT_DOCUMENT_ITEMS") and extracted.get("matched_items_count", 0) > 0:
        appr = build_document_import_draft(db, state.ctx, document=doc, extracted=extracted, conversation_id=state.conv.id, task_id=state.task.id, language=eff_lang)
        if appr:
            state.approval_ids.append(appr.id)
            state.verified_dict["approvals"] = [approval_to_out(appr).model_dump()]
    warnings = extracted.get("warnings", [])
    warn_md = "\n\n**Notes:**\n" + "\n".join(f"- {w}" for w in warnings) if warnings else ""
    state.reply_md = _L(
        eff_lang,
        f"Analyzed **`{doc.filename}`** (`{doc.document_type}`): extracted **{extracted.get('items_count', 0)}** line item(s), with **{extracted.get('matched_items_count', 0)}** matched to your catalog." + warn_md,
        f"**`{doc.filename}`** ಪರಿಶೀಲಿಸಲಾಗಿದೆ: ಒಟ್ಟು **{extracted.get('items_count', 0)}** ವಸ್ತುಗಳು ಸಿಕ್ಕಿವೆ (**{extracted.get('matched_items_count', 0)}** ನಿಮ್ಮ ಅಂಗಡಿ ಪಟ್ಟಿಗೆ ಹೊಂದಾಣಿಕೆಯಾಗಿವೆ).",
        f"**`{doc.filename}`** की जाँच पूरी हुई: कुल **{extracted.get('items_count', 0)}** आइटम मिले (**{extracted.get('matched_items_count', 0)}** कैटलॉग से मैच हुए)।",
    )
    if state.approval_ids:
        state.reply_md += _L(eff_lang, "\n\nAn **Import Approval Draft** is ready below.", "\n\nಸ್ಟಾಕ್ ಸೇರಿಸಲು **ಅನುಮೋದನೆ ಡ್ರಾಫ್ಟ್** ಕೆಳಗಿದೆ.", "\n\nस्टॉक जोड़ने के लिए **मंज़ूरी ड्राफ्ट** नीचे तैयार है।")
