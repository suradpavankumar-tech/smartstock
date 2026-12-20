from __future__ import annotations

import json
import queue
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Generator
from sqlalchemy.orm import Session, sessionmaker

from app.dependencies import TenantContext
from app.models.ai import AIMessage, AITask, utc_now
from app.models.business import Business, BusinessMembership
from app.models.user import User
from app.schemas.ai_ultra import AIChatResponse, AIKpiMetric, AIMessagePayload, AISourceChip
from app.smartstock_ai.evaluations.eval_runner import (
    record_turn_evaluation,
    verify_turn_groundedness,
)
from app.smartstock_ai.handlers import (
    INTENT_HANDLERS,
    classify_intent,
    handle_general_business_assist,
)
from app.smartstock_ai.handlers.shared import (
    TraceRecorder,
    TurnState,
    _L,
    approval_to_out,
    can_parallelize_db,
    get_or_create_conversation,
    ist_now,
    load_active_memories,
    load_recent_chat_history,
    message_to_out,
    validate_query_parameters,
)
from app.smartstock_ai.llm_gateway import maybe_synthesize_with_llm
from app.smartstock_ai.native_tool_agent import run_gemini_native_tool_agent
from app.smartstock_ai.multimodal.language_engine import (
    detect_language,
    localize_security_block,
    normalize_multilingual_query,
)
from app.smartstock_ai.security.guard import inspect_prompt_security


_TOOL_TO_SOURCE_CHIP = {
    "sales_summary": ("Live POS Sales", "ACTUAL", "sales-history"),
    "financial_pnl": ("Live P&L Ledger", "ACTUAL", "analytics"),
    "financial_intelligence": ("Financial Analytics v3 · CFO", "ACTUAL", "analytics"),
    "profit_drop_investigation": ("POS & Margin Audit", "ACTUAL", "analytics"),
    "margin_and_working_capital": ("Inventory & Margin DB", "ACTUAL", "analytics"),
    "khata_receivables": ("Customer Khata Ledger", "ACTUAL", "customers"),
    "cash_till_status": ("Cash Drawer Register", "ACTUAL", "pos"),
    "inventory_lookup": ("Live Inventory DB", "ACTUAL", "inventory"),
    "expiring_batches": ("FEFO Batch Tracker", "ACTUAL", "stock-ageing"),
    "supplier_price_comparison": ("Supplier Purchase History", "ACTUAL", "suppliers"),
    "gstr1_summary": ("GST / GSTR-1 Ledger", "ACTUAL", "sales-history"),
    "demand_forecast": ("Forecast v3 · SBC/Ridge", "FORECAST", "forecasting"),
    "predictive_snapshot": ("Forecast v3 · SBC/Ridge", "FORECAST", "forecasting"),
    "what_if_simulation": ("Simulator v3 · 500 MC", "HYPOTHETICAL_SIMULATION", "simulator"),
    "reorder_recommendations": ("Reorder Engine", "FORECAST", "reorder"),
    "create_purchase_order": ("PO Approval Guard", "ACTUAL", "purchases"),
    "record_khata_payment": ("Khata Approval Guard", "ACTUAL", "customers"),
    "record_expense": ("Expense Approval Guard", "ACTUAL", "expenses"),
    "adjust_stock": ("Stock Approval Guard", "ACTUAL", "inventory"),
    "update_price": ("Price Approval Guard", "ACTUAL", "products"),
}


def _build_source_chips(
    tool_traces: List[Any],
    intent: str,
    data_quality: Optional[str],
    eff_lang: str,
) -> List[AISourceChip]:
    """Derives compact verifiable DB-source chips from executed tools (CHI 2025 appropriate-reliance pattern)."""
    chips: List[AISourceChip] = []
    seen: set[str] = set()
    for tr in tool_traces or []:
        tname = str(getattr(tr, "tool_name", "") or "").lower()
        if getattr(tr, "status", "") != "COMPLETED":
            continue
        meta = _TOOL_TO_SOURCE_CHIP.get(tname)
        if not meta:
            continue
        label, dtype, tab = meta
        if label in seen:
            continue
        seen.add(label)
        chips.append(
            AISourceChip(
                label=label,
                detail=getattr(tr, "summary", None),
                data_type=dtype,
                target_tab=tab,
            )
        )
    if not chips and intent == "WHAT_IF_SIMULATION":
        chips.append(
            AISourceChip(
                label="Simulator v3 · 500 MC",
                data_type="HYPOTHETICAL_SIMULATION",
                target_tab="simulator",
            )
        )
    return chips[:4]


def _build_spoken_summary(markdown_text: str) -> Optional[str]:
    """Extracts a crisp 1–2 sentence plain-text summary for low-friction Kirana voice playback."""
    if not markdown_text:
        return None
    cleaned = re.sub(r"```[\s\S]*?```", " ", markdown_text)
    cleaned = re.sub(r"\|[^\n]+\|", " ", cleaned)
    cleaned = re.sub(r"^#+\s*", "", cleaned, flags=re.MULTILINE)
    cleaned = re.sub(r"[*_`>#\[\]]+", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned:
        return None
    sentences = re.split(r"(?<=[.!?।])\s+", cleaned)
    brief = " ".join(sentences[:2]).strip()
    if len(brief) > 260:
        brief = brief[:257].rsplit(" ", 1)[0].rstrip(",;:") + "."
    return brief


def _blocked_turn_response(
    *,
    db: Session,
    ctx: TenantContext,
    conv,
    user_msg: AIMessage,
    task: AITask,
    clean_query: str,
    mode: str,
    eff_lang: str,
    reason_code: str,
    explanation: str,
    started: float,
) -> AIChatResponse:
    task.intent = f"BLOCKED_{reason_code}"
    task.status = "BLOCKED"
    task.completed_at = utc_now()
    task.duration_ms = max(1, int((time.perf_counter() - started) * 1000))
    payload = AIMessagePayload(
        kpis=[AIKpiMetric(label=_L(eff_lang, "Governance Check", "ಸುರಕ್ಷತಾ ಪರಿಶೀಲನೆ", "सुरक्षा जाँच"), value="BLOCKED", tone="critical")],
        assumptions=[
            _L(
                eff_lang,
                "Trust & Governance Guard strictly prohibits raw SQL, cross-tenant queries, and secret disclosure.",
                "ಕಚ್ಚಾ SQL, ಪಾಸ್‌ವರ್ಡ್ ಮಾಹಿತಿ ಅಥವಾ ಇತರ ಅಂಗಡಿಗಳ ಡೇಟಾ ಪ್ರವೇಶಕ್ಕೆ ಅನುಮತಿ ಇಲ್ಲ.",
                "सीधा SQL, पासवर्ड या अन्य स्टोर का डेटा प्रतिबंधित है।",
            )
        ],
        agents_involved=[],
        tool_traces=[],
    )
    blocked_text = localize_security_block(eff_lang, reason_code, explanation or "Request blocked by security guard.")
    asst_msg = AIMessage(
        conversation_id=conv.id,
        business_id=ctx.business.id,
        role="assistant",
        content=blocked_text,
        mode=mode,
        language=eff_lang,
        intent=task.intent,
        confidence=1.0,
        response_payload_json=json.dumps(payload.model_dump(), default=str),
        tokens_used=28,
        latency_ms=task.duration_ms,
    )
    db.add(asst_msg)
    db.flush()
    record_turn_evaluation(
        db,
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        task_id=task.id,
        query=clean_query,
        mode=mode,
        intent=task.intent,
        passed=True,
        groundedness_score=1.0,
        latency_ms=task.duration_ms,
        tokens_used=28,
        details={"blocked_reason": reason_code},
    )
    db.commit()
    return AIChatResponse(
        conversation_id=conv.id,
        user_message=message_to_out(user_msg, db),
        assistant_message=message_to_out(asst_msg, db),
        detected_language=eff_lang,
        task_id=task.id,
        status="BLOCKED",
    )


def run_ai_ultra_turn(
    db: Session,
    ctx: TenantContext,
    *,
    message: str,
    conversation_id: Optional[int] = None,
    mode: str = "QUICK_ASSIST",
    language: str = "auto",
    document_id: Optional[int] = None,
    on_event: Optional[Callable[[str, Dict[str, Any]], None]] = None,
    on_text_chunk: Optional[Callable[[str], None]] = None,
    cancel_event: Optional[threading.Event] = None,
) -> AIChatResponse:
    started = time.perf_counter()
    clean_query = message.strip()
    lang_info = detect_language(clean_query, requested_language=language)
    eff_lang = lang_info.language
    normalized_q = normalize_multilingual_query(clean_query, detected_lang=eff_lang)
    role = ctx.membership.role.value
    bid = ctx.business.id
    is_deep = mode in ("DEEP_ANALYSIS", "AGENT")

    allow_parallel_db = can_parallelize_db(db)

    conv = get_or_create_conversation(db, ctx, conversation_id, mode, eff_lang, clean_query)
    try:
        prev_ctx = json.loads(conv.context_summary or "{}")
    except Exception:
        prev_ctx = {}

    user_msg = AIMessage(
        conversation_id=conv.id,
        business_id=bid,
        user_id=ctx.user.id,
        role="user",
        content=clean_query,
        mode=mode,
        language=eff_lang,
        tokens_used=max(2, len(clean_query.split())),
    )
    db.add(user_msg)
    db.flush()

    history_msgs = load_recent_chat_history(db, conv.id, user_msg.id, limit=6)

    task = AITask(
        business_id=bid,
        user_id=ctx.user.id,
        conversation_id=conv.id,
        message_id=user_msg.id,
        mode=mode,
        objective=clean_query,
        status="RUNNING",
    )
    db.add(task)
    db.flush()
    trace = TraceRecorder(db, task, bid, event_cb=on_event, cancel_event=cancel_event)

    # 1. Security Inspection
    sec = inspect_prompt_security(clean_query)
    if not sec.allowed:
        return _blocked_turn_response(
            db=db,
            ctx=ctx,
            conv=conv,
            user_msg=user_msg,
            task=task,
            clean_query=clean_query,
            mode=mode,
            eff_lang=eff_lang,
            reason_code=sec.reason_code,
            explanation=sec.explanation,
            started=started,
        )

    # 2. Classify Intent & Prepare Turn State
    memories = load_active_memories(db, bid)
    memory_summary = {m.memory_key: m.memory_value for m in memories}
    intent, compound_tasks = classify_intent(clean_query, normalized_q, prev_ctx, bool(document_id), mode)
    task.intent = intent

    owner_first = (ctx.user.full_name or "").strip().split(" ")[0] or ("ಗೆಳೆಯ" if eff_lang == "kn" else "there")
    new_ctx = dict(prev_ctx)
    new_ctx["last_intent"] = intent

    state = TurnState(
        db=db,
        ctx=ctx,
        conv=conv,
        task=task,
        trace=trace,
        clean_query=clean_query,
        normalized_q=normalized_q,
        eff_lang=eff_lang,
        mode=mode,
        role=role,
        bid=bid,
        is_deep=is_deep,
        allow_parallel_db=allow_parallel_db,
        document_id=document_id,
        prev_ctx=prev_ctx,
        memories=memories,
        memory_summary=memory_summary,
        owner_first=owner_first,
        intent=intent,
        compound_tasks=compound_tasks,
        verified_dict={"active_memories": memory_summary},
        new_ctx=new_ctx,
    )

    # 3. Validate query parameters & dispatch Intent Handler
    invalid_param_msg = validate_query_parameters(clean_query)
    if invalid_param_msg:
        state.reply_md = invalid_param_msg
        state.verified_dict["parameter_validation_error"] = invalid_param_msg
    else:
        handler = INTENT_HANDLERS.get(intent, handle_general_business_assist)
        handler(state)

    if is_deep and memories and not intent.startswith("CONVERSATIONAL_") and intent not in ("SAVE_MEMORY", "GENERAL_GPT_CHAT", "MANAGE_MEMORIES"):
        mem_notes = "; ".join(f"{m.memory_key}: {m.memory_value[:80]}" for m in memories[:3])
        state.assumptions.append(
            _L(
                eff_lang,
                f"Applied {len(memories)} saved workspace rule(s): {mem_notes}",
                f"ಉಳಿಸಲಾದ {len(memories)} ಅಂಗಡಿ ನಿಯಮಗಳನ್ನು ಅನ್ವಯಿಸಲಾಗಿದೆ: {mem_notes}",
                f"{len(memories)} सेव किए गए स्टोर नियम लागू किए गए: {mem_notes}",
            )
        )

    if mode == "QUICK_ASSIST":
        state.kpis = []
        state.charts = []
        state.tables = []
        state.evidence = []
        state.recommendations = []
        state.follow_ups = state.follow_ups[:2]

    # 4. External LLM Synthesis (with Gemini Native Function Calling for open-ended/general queries) + Groundedness Verification
    is_hinglish_query = (eff_lang == "hi") and not bool(re.search(r"[\u0900-\u097F]", clean_query))
    rt_ctx = {
        "current_ist_time": ist_now().strftime("%Y-%m-%d %H:%M IST"),
        "tenant_id": bid,
        "business_name": ctx.business.name,
        "user_role": role,
        "is_hinglish": is_hinglish_query,
    }
    native_result = None
    if intent in ("GENERAL_GPT_CHAT", "GENERAL_BUSINESS_ASSIST"):
        native_result = run_gemini_native_tool_agent(
            mode=mode,
            language=eff_lang,
            user_query=clean_query,
            db=db,
            ctx=ctx,
            role=role,
            trace=trace,
            verified_dict=state.verified_dict,
            conversation_history=history_msgs,
            runtime_context=rt_ctx,
            on_text_chunk=on_text_chunk,
            cancel_event=cancel_event,
        )
    if native_result is not None:
        final_md, tokens_used, provider_name = native_result
    else:
        final_md, tokens_used, provider_name = maybe_synthesize_with_llm(
            mode=mode,
            language=eff_lang,
            user_query=clean_query,
            deterministic_summary=state.reply_md,
            verified_evidence=state.verified_dict,
            conversation_history=history_msgs,
            runtime_context=rt_ctx,
            intent=intent,
            on_text_chunk=on_text_chunk,
            cancel_event=cancel_event,
        )

    source_chips = _build_source_chips(trace.tool_traces, intent, state.data_quality, eff_lang)

    payload = AIMessagePayload(
        kpis=state.kpis,
        charts=state.charts,
        tables=state.tables,
        evidence=state.evidence,
        source_chips=source_chips,
        assumptions=state.assumptions,
        recommendations=state.recommendations,
        agents_involved=trace.agent_traces,
        tool_traces=trace.tool_traces,
        actions=state.actions,
        approval_ids=state.approval_ids,
        follow_ups=state.follow_ups,
        data_quality=state.data_quality,
        llm_provider=provider_name,
    )
    payload_dump = payload.model_dump()
    v_passed, v_score, v_details = verify_turn_groundedness(
        final_md,
        intent,
        state.data_quality,
        state.verified_dict,
        payload_dict=payload_dump,
        tool_traces=[t.model_dump() for t in trace.tool_traces],
    )
    if not v_passed and provider_name != "smartstock-deterministic-brain":
        final_md = state.reply_md
        provider_name = "smartstock-deterministic-brain-verified-fallback"
        payload.llm_provider = provider_name
        payload_dump = payload.model_dump()
        v_passed, v_score, v_details = verify_turn_groundedness(
            final_md,
            intent,
            state.data_quality,
            state.verified_dict,
            payload_dict=payload_dump,
            tool_traces=[t.model_dump() for t in trace.tool_traces],
        )

    # Compute spoken_summary strictly AFTER groundedness verification / fallback
    payload.spoken_summary = _build_spoken_summary(final_md)
    payload_dump = payload.model_dump()

    elapsed_ms = max(1, int((time.perf_counter() - started) * 1000))
    task.status = "PENDING_APPROVAL" if state.approval_ids else "COMPLETED"
    task.completed_at = utc_now()
    task.duration_ms = elapsed_ms
    task.plan_json = json.dumps([a.model_dump() for a in trace.agent_traces], default=str)
    task.result_summary = final_md[:400]

    asst_msg = AIMessage(
        conversation_id=conv.id,
        business_id=bid,
        role="assistant",
        content=final_md,
        mode=mode,
        language=eff_lang,
        intent=intent,
        confidence=0.96,
        response_payload_json=json.dumps(payload_dump, default=str),
        tokens_used=tokens_used,
        latency_ms=elapsed_ms,
    )
    db.add(asst_msg)
    conv.last_message_at = utc_now()
    conv.mode = mode
    conv.language = eff_lang
    conv.context_summary = json.dumps(state.new_ctx, default=str)
    db.flush()

    record_turn_evaluation(
        db,
        business_id=bid,
        user_id=ctx.user.id,
        task_id=task.id,
        query=clean_query,
        mode=mode,
        intent=intent,
        passed=v_passed,
        groundedness_score=v_score,
        latency_ms=elapsed_ms,
        tokens_used=tokens_used,
        details={
            "agents": [a.agent_name for a in trace.agent_traces],
            "tools": [t.tool_name for t in trace.tool_traces],
            "groundedness": v_details,
        },
    )

    if cancel_event is not None and cancel_event.is_set():
        db.rollback()
        raise RuntimeError("AI streaming turn cancelled prior to commit")

    db.commit()
    db.refresh(user_msg)
    db.refresh(asst_msg)
    return AIChatResponse(
        conversation_id=conv.id,
        user_message=message_to_out(user_msg, db),
        assistant_message=message_to_out(asst_msg, db),
        detected_language=eff_lang,
        task_id=task.id,
        status=task.status,
    )


def stream_ai_ultra_chat(
    db: Session,
    ctx: TenantContext,
    *,
    message: str,
    conversation_id: Optional[int] = None,
    mode: str = "QUICK_ASSIST",
    language: str = "auto",
    document_id: Optional[int] = None,
    cancel_event: Optional[threading.Event] = None,
) -> Generator[str, None, None]:
    """Incremental SSE generator executing run_ai_ultra_turn on a worker thread."""
    yield f"event: status\ndata: {json.dumps({'stage': 'orchestrating', 'mode': mode})}\n\n"

    ev_q: queue.Queue = queue.Queue()
    cancel_ev = cancel_event or threading.Event()
    streamed_any_chunk = False
    result_holder: Dict[str, Any] = {}
    err_holder: Dict[str, BaseException] = {}

    worker_bind = db.get_bind()
    WorkerSession = sessionmaker(bind=worker_bind, autoflush=False, autocommit=False)
    uid = ctx.user.id
    bid = ctx.business.id
    mid = ctx.membership.id

    def _on_ev(ev_name: str, data: Dict[str, Any]) -> None:
        if not cancel_ev.is_set():
            ev_q.put((ev_name, data))

    def _on_chunk(delta: str) -> None:
        if delta and not cancel_ev.is_set():
            ev_q.put(("token", {"delta": delta}))

    def _worker() -> None:
        try:
            with WorkerSession() as worker_db:
                w_user = worker_db.query(User).filter(User.id == uid).first()
                w_biz = worker_db.query(Business).filter(Business.id == bid).first()
                w_mem = worker_db.query(BusinessMembership).filter(BusinessMembership.id == mid).first()
                if not (w_user and w_biz and w_mem):
                    raise RuntimeError("Tenant context unavailable for streaming worker")
                wctx = TenantContext(user=w_user, business=w_biz, membership=w_mem)
                res = run_ai_ultra_turn(
                    db=worker_db,
                    ctx=wctx,
                    message=message,
                    conversation_id=conversation_id,
                    mode=mode,
                    language=language,
                    document_id=document_id,
                    on_event=_on_ev,
                    on_text_chunk=_on_chunk,
                    cancel_event=cancel_ev,
                )
                ev_q.put(("_result", res))
        except BaseException as exc:  # noqa: BLE001
            ev_q.put(("_error", exc))
        finally:
            ev_q.put(("_done", None))

    worker = threading.Thread(target=_worker, name="smartstock-ai-stream", daemon=True)
    worker.start()

    try:
        while True:
            if cancel_ev.is_set():
                break
            try:
                kind, payload_obj = ev_q.get(timeout=0.2)
            except queue.Empty:
                if not worker.is_alive():
                    break
                continue

            if kind == "_done":
                break
            elif kind == "_result":
                result_holder["res"] = payload_obj
            elif kind == "_error":
                err_holder["exc"] = payload_obj
            elif kind == "token":
                streamed_any_chunk = True
                yield f"event: token\ndata: {json.dumps(payload_obj)}\n\n"
            elif kind == "agent_step":
                yield f"event: agent_step\ndata: {json.dumps(payload_obj, default=str)}\n\n"

        if "exc" in err_holder:
            raise err_holder["exc"]

        res = result_holder.get("res")
        if res is not None and not cancel_ev.is_set():
            if not streamed_any_chunk:
                words = res.assistant_message.content.split(" ")
                chunk_size = 6
                for i in range(0, len(words), chunk_size):
                    if cancel_ev.is_set():
                        break
                    chunk = " ".join(words[i : i + chunk_size]) + (" " if i + chunk_size < len(words) else "")
                    yield f"event: token\ndata: {json.dumps({'delta': chunk})}\n\n"

            yield f"event: final\ndata: {json.dumps(res.model_dump(), default=str)}\n\n"
    finally:
        cancel_ev.set()
        worker.join(timeout=2.0)


__all__ = [
    "approval_to_out",
    "message_to_out",
    "run_ai_ultra_turn",
    "stream_ai_ultra_chat",
]
