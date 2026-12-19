from __future__ import annotations

import concurrent.futures
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
import difflib
import hashlib
import json
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from sqlalchemy import desc, text
from sqlalchemy.orm import Session, sessionmaker

from app.dependencies import TenantContext
from app.models.ai import (
    AIAgentExecution,
    AIApproval,
    AIConversation,
    AIMemory,
    AIMessage,
    AITask,
    AIToolExecution,
)
from app.models.business import Business, BusinessMembership
from app.models.customer import Customer
from app.models.product import Product
from app.models.user import User
from app.schemas.ai_ultra import (
    AIActionShortcut,
    AIApprovalOut,
    AIChartSpec,
    AIEvidenceItem,
    AIKpiMetric,
    AIMessageOut,
    AIMessagePayload,
    AISpecialistTrace,
    AITableSpec,
    AIToolTrace,
)
from app.smartstock_ai.agents.specialists import SPECIALIST_MAP
from app.smartstock_ai.security.guard import is_tool_allowed, sanitize_tool_args


def _L(lang: str, en: str, kn: str, hi: Optional[str] = None) -> str:
    if lang == "kn":
        return kn
    if lang == "hi":
        return hi or en
    return en


def compute_approval_payload_hash(business_id: int, action_type: str, payload_json: Optional[str]) -> str:
    """Deterministic SHA-256 consent-integrity lock (WYSIWYS) bound to tenant, action, and exact payload."""
    try:
        parsed = json.loads(payload_json or "{}")
        canonical = json.dumps(parsed, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        canonical = str(payload_json or "{}")
    raw = f"{business_id}:{action_type}:{canonical}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def approval_to_out(a: AIApproval) -> AIApprovalOut:
    try:
        preview = json.loads(a.preview_json or "{}")
    except Exception:
        preview = {}
    try:
        exec_res = json.loads(a.execution_result_json) if a.execution_result_json else None
    except Exception:
        exec_res = None
    return AIApprovalOut(
        id=a.id,
        business_id=a.business_id,
        conversation_id=a.conversation_id,
        task_id=a.task_id,
        action_type=a.action_type,
        title=a.title,
        summary=a.summary,
        preview=preview,
        idempotency_key=a.idempotency_key,
        payload_hash=compute_approval_payload_hash(a.business_id, a.action_type, a.payload_json),
        status=a.status,
        decision_note=a.decision_note,
        execution_result=exec_res,
        created_at=a.created_at,
        decided_at=a.decided_at,
        executed_at=a.executed_at,
    )


def message_to_out(msg: AIMessage, db: Optional[Session] = None) -> AIMessageOut:
    try:
        raw_p = json.loads(msg.response_payload_json or "{}") if msg.response_payload_json else {}
    except Exception:
        raw_p = {}
    payload = AIMessagePayload(**raw_p) if raw_p else AIMessagePayload()
    if db and payload.approval_ids:
        rows = (
            db.query(AIApproval)
            .filter(AIApproval.business_id == msg.business_id, AIApproval.id.in_(payload.approval_ids))
            .all()
        )
        payload.approvals = [approval_to_out(r) for r in rows]
    return AIMessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        role=msg.role,
        content=msg.content,
        mode=msg.mode,
        language=msg.language,
        intent=msg.intent,
        confidence=msg.confidence,
        payload=payload,
        tokens_used=msg.tokens_used,
        latency_ms=msg.latency_ms,
        created_at=msg.created_at,
    )


def get_or_create_conversation(
    db: Session,
    ctx: TenantContext,
    conversation_id: Optional[int],
    mode: str,
    language: str,
    first_prompt: str,
) -> AIConversation:
    if conversation_id:
        conv = (
            db.query(AIConversation)
            .filter(
                AIConversation.id == conversation_id,
                AIConversation.business_id == ctx.business.id,
                AIConversation.user_id == ctx.user.id,
            )
            .first()
        )
        if conv:
            return conv

    clean_title = (first_prompt.strip()[:64] + "...") if len(first_prompt.strip()) > 64 else first_prompt.strip()
    conv = AIConversation(
        business_id=ctx.business.id,
        user_id=ctx.user.id,
        title=clean_title or "SmartStock AI Session",
        mode=mode,
        language=language,
        context_summary=json.dumps({}),
    )
    db.add(conv)
    db.flush()
    return conv


def load_active_memories(db: Session, business_id: int) -> List[AIMemory]:
    return (
        db.query(AIMemory)
        .filter(AIMemory.business_id == business_id, AIMemory.is_active == True)
        .order_by(desc(AIMemory.updated_at))
        .limit(20)
        .all()
    )


def load_recent_chat_history(db: Session, conv_id: int, before_msg_id: int, limit: int = 6) -> List[Dict[str, str]]:
    rows = (
        db.query(AIMessage)
        .filter(AIMessage.conversation_id == conv_id, AIMessage.id < before_msg_id)
        .order_by(desc(AIMessage.id))
        .limit(limit)
        .all()
    )
    rows.reverse()
    return [{"role": m.role, "content": (m.content or "")[:600]} for m in rows]


IST_TZ = timezone(timedelta(hours=5, minutes=30))


def ist_now() -> datetime:
    return datetime.now(IST_TZ)


def ist_today() -> date:
    return ist_now().date()


def format_inr(amount: float, decimals: int = 2) -> str:
    """Formats currency using authentic Indian numbering (e.g. ₹1,25,000 or -₹45,250.50)."""
    val = float(amount or 0.0)
    neg = val < 0
    val = abs(val)
    if decimals > 0:
        formatted = f"{val:.{decimals}f}"
        int_part, frac_part = formatted.split(".")
    else:
        int_part = str(int(round(val)))
        frac_part = ""
    if len(int_part) > 3:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        groups.reverse()
        grouped = ",".join(groups) + "," + last3
    else:
        grouped = int_part
    suffix = f".{frac_part}" if (decimals > 0 and frac_part and frac_part != "0" * decimals) else ""
    return f"{'-' if neg else ''}₹{grouped}{suffix}"


def validate_query_parameters(query: str) -> Optional[str]:
    """Rejects impossible retail parameters cleanly before running tools."""
    q = (query or "").lower()
    # Impossible discount percentages (e.g., -200% discount or 150% discount)
    m_disc = re.search(r"(-?\d+(?:\.\d+)?)\s*%\s*(?:discount|off|price\s*cut|markdown)|(?:discount|off)\s*(?:of|by)?\s*(-?\d+(?:\.\d+)?)\s*%", q)
    if m_disc:
        raw_num = m_disc.group(1) or m_disc.group(2)
        try:
            pct = float(raw_num)
            if pct < 0 or pct > 95:
                return (
                    f"A **{pct:g}%** discount isn't a valid retail range. "
                    "Please enter a discount between **1% and 95%** (for example, *'What if I give a 10% discount?'*)."
                )
        except ValueError:
            pass

    # Negative or absurdly long forecast/simulation horizons (e.g., -10 days)
    m_days = re.search(r"(?:for|next|last|past|over)\s+(-\d+)\s*(?:day|days|week|weeks|month|months)", q)
    if m_days:
        bad_days = int(m_days.group(1))
        return (
            f"A horizon of **{bad_days} days** is invalid because time horizons must be positive. "
            "Try a valid range between **1 and 90 days** (for example, *'Forecast demand for the next 14 days'*)."
        )
    return None


def _fuzzy_token_score(query_tokens: List[str], target_name: str) -> float:
    t_low = target_name.lower()
    t_tokens = [w for w in re.findall(r"[a-z0-9]+", t_low) if len(w) >= 3]
    if not t_tokens or not query_tokens:
        return 0.0
    best_per_q = []
    for qt in query_tokens:
        best = max((difflib.SequenceMatcher(None, qt, tt).ratio() for tt in t_tokens), default=0.0)
        if best >= 0.72:
            best_per_q.append(best)
    if not best_per_q:
        return 0.0
    return sum(best_per_q) / max(1, len(best_per_q)) + 0.05 * min(len(best_per_q), 3)


def match_product_from_text(db: Session, business_id: int, text: str) -> Optional[Product]:
    lower = (text or "").lower()
    products = db.query(Product).filter(Product.business_id == business_id, Product.is_archived == False).all()
    if not products:
        return None
    # 1. Exact full product name or SKU substring match
    for p in sorted(products, key=lambda x: len(x.name), reverse=True):
        if p.name.lower() in lower or (p.sku and p.sku.lower() in lower):
            return p
    # 2. Direct significant word overlap (>=4 chars)
    for p in products:
        words = [w for w in re.findall(r"[a-z0-9]+", p.name.lower()) if len(w) >= 4]
        if words and any(w in lower for w in words):
            return p
    # 3. Fuzzy typo resolution (e.g., 'Colgat' -> 'Colgate Strong Teeth 200g', 'Parle Gg' -> 'Parle-G Gold 100g')
    stop = {"what", "with", "from", "this", "that", "have", "many", "much", "stock", "price", "sales", "sold", "about", "show", "check", "tell", "unit", "pack", "carton"}
    q_tokens = [w for w in re.findall(r"[a-z0-9]+", lower) if len(w) >= 3 and w not in stop]
    best_prod: Optional[Product] = None
    best_score = 0.0
    for p in products:
        sc = _fuzzy_token_score(q_tokens, p.name)
        if sc > best_score:
            best_score = sc
            best_prod = p
    return best_prod if best_score >= 0.78 else None


def match_customer_from_text(db: Session, business_id: int, text: str) -> Optional[Customer]:
    lower = (text or "").lower()
    customers = db.query(Customer).filter(Customer.business_id == business_id).all()
    if not customers:
        return None
    for c in sorted(customers, key=lambda x: len(x.name), reverse=True):
        if c.name.lower() in lower:
            return c
    q_tokens = [w for w in re.findall(r"[a-z0-9]+", lower) if len(w) >= 3]
    best_cust: Optional[Customer] = None
    best_score = 0.0
    for c in customers:
        sc = _fuzzy_token_score(q_tokens, c.name)
        if sc > best_score:
            best_score = sc
            best_cust = c
    return best_cust if best_score >= 0.80 else None


class TraceRecorder:
    def __init__(
        self,
        db: Session,
        task: AITask,
        business_id: int,
        event_cb: Optional[Callable[[str, Dict[str, Any]], None]] = None,
        cancel_event: Optional[threading.Event] = None,
    ):
        self.db = db
        self.task = task
        self.business_id = business_id
        self.event_cb = event_cb
        self.cancel_event = cancel_event
        self._lock = threading.Lock()
        self.agent_traces: List[AISpecialistTrace] = []
        self.tool_traces: List[AIToolTrace] = []

    def is_cancelled(self) -> bool:
        return bool(self.cancel_event and self.cancel_event.is_set())

    def add_agent(self, agent_name: str, summary: str, input_summary: str = "", confidence: float = 0.96, duration_ms: int = 4) -> None:
        meta = SPECIALIST_MAP.get(agent_name, {"agent_role": "AI Specialist"})
        trace_obj = AISpecialistTrace(
            agent_name=agent_name,
            agent_role=meta["agent_role"],
            status="COMPLETED",
            summary=summary,
            confidence=confidence,
            duration_ms=duration_ms,
        )
        with self._lock:
            row = AIAgentExecution(
                task_id=self.task.id,
                business_id=self.business_id,
                agent_name=agent_name,
                agent_role=meta["agent_role"],
                status="COMPLETED",
                input_summary=input_summary[:500],
                output_summary=summary[:1000],
                confidence=confidence,
                duration_ms=duration_ms,
            )
            self.db.add(row)
            self.agent_traces.append(trace_obj)
        if self.event_cb:
            try:
                self.event_cb("agent_step", trace_obj.model_dump())
            except Exception:
                pass

    def record_tool_result(
        self,
        agent_name: str,
        tool_name: str,
        label: str,
        status: str,
        ms: int,
        summary: str,
        args_preview: Optional[Dict[str, Any]] = None,
        is_mutating: bool = False,
    ) -> None:
        safe_args = sanitize_tool_args(args_preview)
        with self._lock:
            self.db.add(
                AIToolExecution(
                    task_id=self.task.id,
                    business_id=self.business_id,
                    agent_name=agent_name,
                    tool_name=tool_name,
                    is_mutating=is_mutating,
                    arguments_json=json.dumps(safe_args, default=str),
                    status=status,
                    result_summary=summary[:400],
                    duration_ms=ms,
                )
            )
            self.tool_traces.append(
                AIToolTrace(
                    tool_name=tool_name,
                    agent_name=agent_name,
                    label=label,
                    status=status,
                    is_mutating=is_mutating,
                    summary=summary[:180],
                    duration_ms=ms,
                )
            )

    def run_tool(
        self,
        agent_name: str,
        tool_name: str,
        label: str,
        role: str,
        fn,
        args_preview: Optional[Dict[str, Any]] = None,
        is_mutating: bool = False,
    ) -> Tuple[bool, Any]:
        t0 = time.perf_counter()
        if not is_tool_allowed(role, tool_name):
            ms = max(1, int((time.perf_counter() - t0) * 1000))
            self.record_tool_result(
                agent_name=agent_name,
                tool_name=tool_name,
                label=label,
                status="DENIED",
                ms=ms,
                summary=f"Role '{role}' denied",
                args_preview=args_preview,
                is_mutating=is_mutating,
            )
            return False, None

        try:
            res = fn()
            ms = max(1, int((time.perf_counter() - t0) * 1000))
            self.record_tool_result(
                agent_name=agent_name,
                tool_name=tool_name,
                label=label,
                status="COMPLETED",
                ms=ms,
                summary=f"Completed ({ms}ms)",
                args_preview=args_preview,
                is_mutating=is_mutating,
            )
            return True, res
        except Exception as exc:
            ms = max(1, int((time.perf_counter() - t0) * 1000))
            self.record_tool_result(
                agent_name=agent_name,
                tool_name=tool_name,
                label=label,
                status="ERROR",
                ms=ms,
                summary=str(exc),
                args_preview=args_preview,
                is_mutating=is_mutating,
            )
            return False, None


def can_parallelize_db(db: Session) -> bool:
    """Return True only when underlying DB supports concurrent read-only worker sessions safely."""
    if db.new or db.dirty or db.deleted:
        return False
    try:
        bind = db.get_bind()
        url = getattr(bind, "url", None)
        if not url:
            return False
        db_name = str(getattr(url, "database", "") or "")
        if db_name in ("", ":memory:"):
            return False
        if str(url.drivername).startswith("sqlite"):
            jm = db.execute(text("PRAGMA journal_mode")).scalar()
            return "wal" in str(jm or "").lower()
        return True
    except Exception:
        return False


def run_parallel_stage1(
    db: Session,
    ctx: TenantContext,
    trace: TraceRecorder,
    role: str,
    specs: List[Tuple[str, str, str, str, Callable[[Session, TenantContext], Any], Dict[str, Any]]],
    allow_parallel: bool,
) -> Dict[str, Tuple[bool, Any]]:
    results: Dict[str, Tuple[bool, Any]] = {}
    allowed_specs = []
    for key, ag, tl, lbl, fn, args in specs:
        if not is_tool_allowed(role, tl):
            results[key] = trace.run_tool(ag, tl, lbl, role, lambda: None, args_preview=args)
        else:
            allowed_specs.append((key, ag, tl, lbl, fn, args))

    if not allowed_specs:
        return results

    if not allow_parallel or len(allowed_specs) < 2:
        for key, ag, tl, lbl, fn, args in allowed_specs:
            if trace.is_cancelled():
                break
            results[key] = trace.run_tool(ag, tl, lbl, role, lambda f=fn: f(db, ctx), args_preview=args)
        return results

    bind = db.get_bind()
    SessionFactory = sessionmaker(bind=bind, autoflush=False, autocommit=False)
    uid = ctx.user.id
    bid = ctx.business.id
    mid = ctx.membership.id

    def _worker(spec_tuple):
        key, ag, tl, lbl, fn, args = spec_tuple
        t0 = time.perf_counter()
        if trace.is_cancelled():
            return key, ag, tl, lbl, args, False, None, 1, "Cancelled"
        with SessionFactory() as wdb:
            w_user = wdb.query(User).filter(User.id == uid).first()
            w_biz = wdb.query(Business).filter(Business.id == bid).first()
            w_mem = wdb.query(BusinessMembership).filter(BusinessMembership.id == mid).first()
            if not (w_user and w_biz and w_mem):
                ms = max(1, int((time.perf_counter() - t0) * 1000))
                return key, ag, tl, lbl, args, False, None, ms, "Context unavailable"
            wctx = TenantContext(user=w_user, business=w_biz, membership=w_mem)
            data = fn(wdb, wctx)
            ms = max(1, int((time.perf_counter() - t0) * 1000))
            return key, ag, tl, lbl, args, True, data, ms, f"Completed ({ms}ms)"

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(4, len(allowed_specs))) as pool:
        fut_to_spec = {pool.submit(_worker, sp): sp for sp in allowed_specs}
        for fut in concurrent.futures.as_completed(fut_to_spec):
            sp = fut_to_spec[fut]
            try:
                key, ag, tl, lbl, args, ok, data, ms, msg = fut.result()
                trace.record_tool_result(
                    agent_name=ag,
                    tool_name=tl,
                    label=lbl,
                    status="COMPLETED" if ok else "ERROR",
                    ms=ms,
                    summary=msg,
                    args_preview=args,
                    is_mutating=False,
                )
                results[key] = (ok, data)
            except Exception as exc:
                key, ag, tl, lbl, _fn, args = sp
                trace.record_tool_result(
                    agent_name=ag,
                    tool_name=tl,
                    label=lbl,
                    status="ERROR",
                    ms=1,
                    summary=str(exc),
                    args_preview=args,
                    is_mutating=False,
                )
                results[key] = (False, None)
    return results


def select_best_supplier_and_cost(
    rec: Any,
    sup_data: Optional[Dict[str, Any]],
    default_sup_id: Optional[int],
    default_sup_name: str = "",
) -> Tuple[Optional[int], str, float]:
    best_sid = rec.supplier_id or default_sup_id
    best_sname = rec.supplier_name or default_sup_name or ""
    best_cost = float(rec.unit_cost)
    if sup_data:
        for comp in sup_data.get("product_price_comparisons", []):
            if int(comp.get("product_id", -1)) == int(rec.product_id):
                quotes = comp.get("quotes") or []
                if quotes:
                    top_q = quotes[0]
                    q_cost = float(top_q.get("avg_unit_cost", best_cost))
                    if q_cost > 0 and q_cost < best_cost:
                        best_sid = int(top_q["supplier_id"])
                        best_sname = str(top_q["supplier_name"])
                        best_cost = q_cost
                break
    return best_sid, best_sname, best_cost


@dataclass
class TurnState:
    db: Session
    ctx: TenantContext
    conv: AIConversation
    task: AITask
    trace: TraceRecorder
    clean_query: str
    normalized_q: str
    eff_lang: str
    mode: str
    role: str
    bid: int
    is_deep: bool
    allow_parallel_db: bool
    document_id: Optional[int]
    prev_ctx: Dict[str, Any]
    memories: List[AIMemory]
    memory_summary: Dict[str, str]
    owner_first: str
    intent: str
    compound_tasks: List[str]
    kpis: List[AIKpiMetric] = field(default_factory=list)
    charts: List[AIChartSpec] = field(default_factory=list)
    tables: List[AITableSpec] = field(default_factory=list)
    evidence: List[AIEvidenceItem] = field(default_factory=list)
    assumptions: List[str] = field(default_factory=list)
    recommendations: List[str] = field(default_factory=list)
    actions: List[AIActionShortcut] = field(default_factory=list)
    follow_ups: List[str] = field(default_factory=list)
    approval_ids: List[int] = field(default_factory=list)
    data_quality: Optional[str] = "VERIFIED_LIVE_DB"
    verified_dict: Dict[str, Any] = field(default_factory=dict)
    reply_md: str = ""
    new_ctx: Dict[str, Any] = field(default_factory=dict)
