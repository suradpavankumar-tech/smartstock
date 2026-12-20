from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from app.smartstock_ai.chat_formatter import build_general_gpt_reply
from app.smartstock_ai.handlers.shared import TurnState, _L


def detect_conversational_intent(clean_query: str) -> Optional[str]:
    norm = re.sub(r"[^\w\s\u0C80-\u0CFF\u0900-\u097F]", " ", (clean_query or "").lower()).strip()
    tokens = [t for t in norm.split() if t]
    if not tokens:
        return "CONVERSATIONAL_GREETING"

    business_terms = {
        "profit", "profits", "sales", "sale", "sell", "selling", "sold", "revenue", "margin", "margins", "stock", "stocks",
        "inventory", "product", "products", "sku", "skus", "reorder", "supplier", "suppliers",
        "vendor", "vendors", "khata", "credit", "due", "dues", "receivable", "receivables",
        "customer", "customers", "invoice", "invoices", "bill", "bills", "gst", "gstr", "tax",
        "expense", "expenses", "opex", "order", "orders", "po", "purchase", "price", "prices",
        "cost", "costs", "forecast", "predict", "projection", "briefing", "alert", "alerts",
        "risk", "risks", "cash", "till", "drawer", "shift", "expiry", "expiring", "batch",
        "batches", "audit", "anomaly", "anomalies", "working", "capital", "simulate", "delay",
        "document", "csv", "xlsx", "remember", "memory", "workflow", "workflows", "automation",
        "automations", "approval", "approvals", "draft", "drafts", "rule", "rules", "report", "summary",
        "ಲಾಭ", "ನಷ್ಟ", "ಮಾರಾಟ", "ಮಾರಾಟವಾಗಿದೆ", "ಸೇಲ್", "ಸೇಲ್ಸ್", "ಪ್ರಾಡಕ್ಟ್", "ಸ್ಟಾಕ್", "ಖಾತಾ",
        "ಬಾಕಿ", "ಖರ್ಚು", "ಸರಬರಾಜು", "ಆರ್ಡರ್", "ಡ್ರಾಫ್ಟ್", "ಅನುಮೋದನೆ", "ಎಚ್ಚರಿಕೆ", "ವರದಿ", "ಆಟೋಮೇಷನ್", "ನಿಯಮ",
        "मुनाफा", "नुकसान", "बिक्री", "स्टॉक", "खर्चा", "उधार", "बकाया", "ऑर्डर", "सप्लायर", "मंजूरी",
        "labha", "laabha", "munafa", "nuksan", "kharchu", "kharcha", "udhar", "bakaya", "maal",
        "eshtu", "kitna", "hisab", "mangao", "khatam", "anumodane", "agide", "aagide",
    }
    if any(t in business_terms for t in tokens):
        return None

    help_phrases = {
        "help", "what can you do", "what do you do", "how can you help", "capabilities",
        "features", "what can you help with", "how to use", "options", "menu", "commands",
        "ನೀವು ಏನು ಮಾಡಬಲ್ಲಿರಿ", "ಏನೆಲ್ಲಾ ಮಾಡಬಹುದು", "ನೀವು ಏನು ಮಾಡುತ್ತೀರಿ", "ಸಹಾಯ", "आप क्या कर सकते हैं",
    }
    if norm in help_phrases or any(norm.startswith(p) for p in ("help me", "what can you", "how can you")):
        return "CONVERSATIONAL_HELP"

    ack_words = {
        "thanks", "thank", "thankyou", "thx", "ty", "tysm", "ok", "okay", "okey", "kk", "k",
        "cool", "great", "nice", "awesome", "perfect", "good", "got", "done", "alright", "fine",
        "bye", "goodbye", "cya", "yes", "yeah", "yep", "sure", "nope", "no",
        "dhanyavada", "dhanyavadagalu", "shukriya", "dhanyawad", "ಧನ್ಯವಾದ", "ಧನ್ಯವಾದಗಳು",
        "ಸರಿ", "ಹೌದು", "ಒಳ್ಳೆಯದು", "धन्यवाद", "शुक्रिया", "ठीक", "अच्छा", "हाँ", "जी",
    }
    if len(tokens) <= 5 and all(t in ack_words or t in {"you", "it", "hai", "see", "very", "much", "so"} for t in tokens):
        return "CONVERSATIONAL_ACK"

    greeting_exact = {
        "hi", "hello", "helo", "hey", "yo", "hola", "gm", "ga", "ge", "good morning",
        "good afternoon", "good evening", "good night", "namaskara", "namaste", "namaskar",
        "pranam", "how are you", "how are you doing", "how are you doing today", "how r u",
        "how do you do", "how have you been", "how s it going", "hows it going", "how are u",
        "whats up", "what s up", "wassup", "who are you", "what are you", "are you there",
        "hegidira", "hegiddira", "chennagide", "chennagidira", "kaise ho", "kaise hain",
        "kya haal", "kya haal hai", "test", "testing", "ಹಲೋ", "ಹಾಯ್", "ನಮಸ್ಕಾರ", "ನಮಸ್ತೆ",
        "ಶುಭೋದಯ", "ಹೇಗಿದ್ದೀರಾ", "ಹೇಗಿದ್ದೀಯಾ", "ಚೆನ್ನಾಗಿದ್ದೀರಾ", "ನೀವು ಹೇಗಿದ್ದೀರಾ", "ನೀವು ಯಾರು",
        "नमस्ते", "हैलो", "कैसे हो", "क्या हाल है",
    }
    is_elongated_hi = bool(re.match(r"^(hi+|he+y+|he+l+o+|ha+i+)$", tokens[0]))
    if (
        norm in greeting_exact
        or (len(tokens) <= 7 and norm.startswith(("how are you", "how r u", "how do you do", "how have you been")))
        or (len(tokens) <= 7 and (is_elongated_hi or tokens[0] in {"namaste", "namaskara", "namaskar", "pranam", "gm", "yo", "hola", "ನಮಸ್ಕಾರ", "ನಮಸ್ತೆ", "ಹಲೋ", "ಹಾಯ್", "ಶುಭೋದಯ", "नमस्ते", "हैलो"}))
    ):
        return "CONVERSATIONAL_GREETING"

    return None


def is_general_gpt_question(clean_query: str, normalized_query: str) -> bool:
    low = (clean_query or "").lower()
    norm_low = (normalized_query or "").lower()

    gpt_advisory_signals = [
        "how to get more customer", "how can i get more customer", "how do i get more customer",
        "how to increase customer", "how to attract", "attract more customer", "bring more customer",
        "tips to increase sales", "ways to increase sales", "grow my customer",
        "write a ", "draft a message", "whatsapp message", "whatsapp greeting", "festival offer",
        "diwali", "sankranti", "sankranthi", "ugadi", "pongal", "dasara", "navratri", "ganesh", "holi", "ramzan", "eid", "christmas",
        "useful for", "usefull for", "good for", "suitable for", "which products are", "what products are", "what to stock for", "what should i stock for",
        "speak kannada", "know kannada", "understand kannada", "talk in kannada", "reply in kannada",
        "what is ai", "what is artificial intelligence", "artificial intelligence",
        "ಕನ್ನಡ ಬರುತ್ತಾ", "ಕನ್ನಡದಲ್ಲಿ ಮಾತಾಡ", "ಕನ್ನಡ ಅರ್ಥ", "ಗ್ರಾಹಕರನ್ನು ಹೆಚ್ಚಿಸ", "ಗ್ರಾಹಕರನ್ನು ಆಕರ್ಷಿಸ",
        "ವ್ಯಾಪಾರ ಬೆಳೆಸ", "ಮಾರಾಟ ಹೆಚ್ಚಿಸ", "ಸಂದೇಶ ಬರೆಯಿರಿ", "ಎಐ ಅಂದರೆ",
        "ग्राहक कैसे बढ़ा", "बिक्री कैसे बढ़ा", "व्हाट्सएप संदेश", "एआई क्या है",
    ]
    if any(g in low for g in gpt_advisory_signals) or any(
        g in norm_low for g in ["whatsapp message", "whatsapp greeting", "what is gross margin", "get more customer", "attract customer"]
    ):
        return True

    if re.search(r"\bai\b", low) and any(k in low for k in ["what is", "how can", "kirana", "small shop", "small store", "simply", "explain"]) and not any(
        s in low for s in ["my profit", "my sales", "today", "my stock", "in my store"]
    ):
        return True

    store_data_signals = [
        "my profit", "my sales", "my stock", "my revenue", "my item", "my product", "my invoice",
        "my top", "top-selling", "top selling", "best-selling", "best selling", "highest-selling", "top seller",
        "this month", "last month", "previous month", "today", "this week",
        "why did profit", "why did my profit", "profit decrease", "profit drop",
        "low stock", "out of stock", "running out", "reorder", "prepare a purchase",
        "prepare purchase", "purchase draft", "draft po", "create po", "adjust stock",
        "update price", "record expense", "record khata", "pending khata", "khata due",
        "khata balance", "owe", "receivable", "cash drawer", "till", "expiring", "expiry risk",
        "batch", "gstr", "audit", "anomal", "working capital", "highest margin", "supplier",
        "vendor", "simulate", "what if", "forecast", "predict", "briefing", "alert",
        "approval", "workflow", "automation", "remember that", "saved rules", "uploaded",
        "my store", "my shop", "my business", "our store", "in my store", "for my store",
        "ನನ್ನ ಅಂಗಡಿ", "ನನ್ನ ವ್ಯಾಪಾರ", "ಈ ತಿಂಗಳ", "ಕಳೆದ ತಿಂಗಳು", "ಇಂದಿನ", "ಇಂದು", "ಕಡಿಮೆ ಸ್ಟಾಕ್",
        "ಖಾತಾ", "ಬಾಕಿ", "ಡ್ರಾಫ್ಟ್", "ಅನುಮೋದನೆ", "ಆಟೋಮೇಷನ್", "ಸರಬರಾಜುದಾರ", "ಎಚ್ಚರಿಕೆ", "ಬ್ಯಾಚ್",
        "मेरी दुकान", "इस महीने", "पिछले महीने", "आज", "कम स्टॉक", "खाता", "बकाया", "ड्राफ्ट",
    ]
    is_personal_store_audit = any(
        p in low
        for p in [
            "my ", "our ", "exact number", "time range", "date range",
            "used to calculate", "how did you calculate", "records scanned",
        ]
    )
    if any(s in low for s in store_data_signals) or any(
        s in norm_low
        for s in [
            "profit decrease", "working capital", "highest margin", "prepare purchase draft",
            "create purchase order", "low stock", "pending approvals", "workflow automation",
            "khata due balance", "daily briefing", "expiring batch", "what if", "forecast",
        ]
    ):
        is_conceptual = (
            not is_personal_store_audit
            and any(
                c in low
                for c in [
                    "what is ", "meaning of", "explain ", "define ", "how to reduce ",
                    "ಅಂದರೆ ಏನು", "ಎಂದರೆ ಏನು", "ವಿವರಿಸಿ", "ಕಡಿಮೆ ಮಾಡುವುದು ಹೇಗೆ", "क्या होता है", "कैसे कम",
                ]
            )
        )
        if not is_conceptual:
            return False

    gpt_math_concept_signals = [
        "what is gross margin", "what is working capital", "what is fefo", "what is fifo",
        "what is gst", "composition scheme", "how to reduce expiry", "ಅಂದರೆ ಏನು", "ಎಂದರೆ ಏನು",
        "ತಗೊಂಡು", "ಮಾರಿದರೆ", "how many %", "% gst", "% margin",
    ]
    if any(g in low for g in gpt_math_concept_signals):
        return True

    if "calculate " in low and not is_personal_store_audit:
        return True

    if re.match(r"^(?:calculate|calc|what is|=)?\s*[\d\s.+\-*/()]+[\?]?$", low.strip()) and any(op in low for op in "+-*/"):
        return True

    return False


def detect_compound_tasks(normalized_query: str, has_doc: bool, mode: str) -> List[str]:
    q = normalized_query.lower()
    q_no_velocity = re.sub(
        r"\bsales\s+velocity\b|\bselling\s+price\b|\bpurchase\s+price\b|\bwholesale\s+price\b|\bunit\s+price\b",
        " ",
        q,
    )
    has_sales_verb = bool(re.search(r"\b(?:sell|selling|sold|sales|sale)\b", q_no_velocity)) or any(
        w in q_no_velocity for w in ["ಸೇಲ್", "ಸೇಲ್ಸ್", "ಮಾರಾಟ", "ಬಿಕ್ರಿ", "बिक्री"]
    )
    tasks: List[str] = []

    if has_doc or any(k in q for k in ["uploaded document", "analyze document", "analyze invoice", "quotation file", "csv upload", "spreadsheet"]):
        tasks.append("document")

    if any(k in q for k in ["remember that", "save preference", "set preference", "my preferred supplier", "note down preference"]):
        tasks.append("save_memory")

    if any(k in q for k in ["adjust stock", "reduce stock", "increase stock", "stock correction"]):
        tasks.append("propose_stock")
    if any(k in q for k in ["update price", "change price", "set selling price", "reprice"]):
        tasks.append("propose_price")
    if any(k in q for k in ["record expense", "log expense", "add expense"]):
        tasks.append("propose_expense")
    if any(k in q for k in ["record khata payment", "collect khata", "khata payment", "clear balance"]):
        tasks.append("propose_khata")

    has_what_if = any(k in q for k in ["what if", "what happens if", "simulate", "elasticity", "delay", "demand surge", "raise price", "increase price by", "cut price by"])
    if has_what_if:
        tasks.append("what_if")

    has_profit_drop = (
        ("profit" in q and any(w in q for w in ["decrease", "drop", "fell", "down", "lower", "why", "less", "compare", "previous month", "last month", "mom"]))
        or any(w in q for w in ["why did profit", "profit decreased", "profit drop", "profit comparison"])
    )
    if has_profit_drop:
        tasks.append("profit_drop")

    has_working_cap = any(k in q for k in ["working capital", "highest margin", "top margin", "best margin", "dead stock", "slow moving", "slow-moving", "tied up", "ageing", "aging"])
    if has_working_cap:
        tasks.append("working_capital")

    has_top_seller_q = (
        any(k in q for k in [
            "sold the most", "most sold", "most-sold", "top selling", "top-selling",
            "best selling", "best-selling", "highest selling", "highest-selling",
            "which product sold", "top seller", "top-seller", "most sale",
            "fastest selling", "fastest-selling",
            "jasti sale", "jaasti sale", "ಹೆಚ್ಚು ಮಾರಾಟ", "ಜಾಸ್ತಿ ಮಾರಾಟ", "ಯಾವ ಪ್ರಾಡಕ್ಟ್",
        ])
        or (
            has_sales_verb
            and any(w in q for w in ["which product", "most", "top", "best", "highest", "jasti", "jaasti", "hechhu", "hechu", "ಹೆಚ್ಚು", "ಜಾಸ್ತಿ"])
        )
    )
    has_period_sales_only = (
        has_sales_verb
        and not has_profit_drop
        and not has_working_cap
        and not has_what_if
        and not any(w in q for w in ["profit", "p&l", "expense", "opex", "income", "ebitda", "margin", "ಲಾಭ", "ನಷ್ಟ", "ಖರ್ಚು", "मुनाफा", "खर्चा"])
    )
    if has_top_seller_q or has_period_sales_only:
        tasks.append("sales_summary")

    if "sales_summary" not in tasks and "propose_expense" not in tasks and not has_profit_drop and (
        any(k in q_no_velocity for k in ["profit", "p&l", "revenue", "sales", "expense", "opex", "income", "ebitda"])
        or ("margin" in q and not has_working_cap)
    ):
        tasks.append("financial_pnl")

    has_prepare_po = any(
        k in q
        for k in [
            "prepare a purchase", "prepare purchase", "purchase draft", "draft purchase",
            "draft po", "create po", "create purchase order", "prepare po", "order them",
            "reorder draft", "place order", "restock draft",
        ]
    )
    has_reorder = has_prepare_po or any(k in q for k in ["low stock", "out of stock", "reorder", "running out", "replenish", "shortage"])
    if has_reorder:
        tasks.append("replenishment_po")

    has_supplier = any(k in q for k in ["supplier", "vendor", "distributor", "cheaper", "better purchasing price", "compare price", "lead time"])
    if has_supplier and not (has_what_if and not any(w in q for w in ["compare", "cheaper", "better", "best", "quote", "scorecard", "supplier price"])):
        if not (has_prepare_po and not any(w in q for w in ["compare", "cheaper", "better", "best", "quote", "scorecard", "which supplier", "supplier price"])):
            tasks.append("supplier")

    if any(k in q for k in ["daily briefing", "morning briefing", "how was business today", "today's briefing", "proactive alert", "business alerts", "any risks", "store alerts"]):
        tasks.append("briefing")

    if any(k in q for k in ["forecast", "predict", "projection", "stockout prediction", "expected revenue", "run out in 7"]):
        tasks.append("forecast")

    if any(k in q for k in ["gstr", "gst ", "tax return"]):
        tasks.append("gstr1")

    if any(k in q for k in ["audit", "anomal", "suspicious", "cancelled"]):
        tasks.append("audit")

    if "propose_khata" not in tasks and any(
        k in q for k in ["khata", "credit", "receivable", "due", "owe", "pending balance", "customer list", "check customer", "show customer"]
    ):
        tasks.append("khata")

    if any(k in q for k in ["cash drawer", "till", "cash shift", "register"]):
        tasks.append("cash_till")

    if any(k in q for k in ["expir", "batch", "shelf life"]):
        tasks.append("expiry")

    if not any(t in tasks for t in ("replenishment_po", "working_capital", "expiry", "propose_stock", "sales_summary", "supplier")) and any(
        k in q for k in ["stock", "inventory", "product", "sku", "catalog", "price of", "how many"]
    ):
        tasks.append("inventory_lookup")

    return tasks


def classify_intent(clean_query: str, normalized_query: str, prev_ctx: Dict[str, Any], has_doc: bool, mode: str) -> Tuple[str, List[str]]:
    conv_intent = detect_conversational_intent(clean_query)
    if conv_intent:
        return conv_intent, []

    if is_general_gpt_question(clean_query, normalized_query):
        return "GENERAL_GPT_CHAT", []

    q = normalized_query.lower()

    if any(k in q for k in ["workflow", "workflows", "automation", "automations", "automate ", "schedule daily", "run workflow"]):
        return "MANAGE_WORKFLOWS", []

    if any(k in q for k in ["saved memor", "view all saved memories", "saved rules", "show rules", "list rules", "my rules", "show memories"]):
        return "MANAGE_MEMORIES", []

    if not has_doc and any(k in q for k in ["uploaded document", "uploaded file", "list files", "show documents", "list documents"]):
        return "MANAGE_DOCUMENTS", []

    if any(
        k in q
        for k in [
            "pending approval", "show approval", "approval queue", "review draft", "pending draft",
            "show draft", "my drafts", "list approval",
        ]
    ) and not any(w in q for w in ["prepare a purchase", "create purchase", "prepare po", "draft po", "new draft"]):
        return "MANAGE_APPROVALS", []

    if any(k in q for k in ["remember that", "save preference", "set preference", "note down preference"]):
        return "SAVE_MEMORY", []

    if (
        prev_ctx.get("last_intent") in ("SALES_SUMMARY", "FINANCIAL_PNL", "INVENTORY_LOOKUP")
        or prev_ctx.get("last_product_id")
    ) and any(
        p in q
        for p in [
            "yesterday", "prior day", "previous day", "compare to yesterday",
            "compare with yesterday", "how does that compare", "ನಿನ್ನೆ", "ನಿನ್ನೆಯ",
            "कल से", "कल की",
        ]
    ) and "profit" not in q and "supplier" not in q:
        return "SALES_SUMMARY", ["sales_summary"]

    tasks = detect_compound_tasks(normalized_query, has_doc, mode)

    if len(tasks) >= 2:
        return "MULTI_TASK_ORCHESTRATION", tasks

    if "save_memory" in tasks:
        return "SAVE_MEMORY", tasks
    if "document" in tasks:
        return "DOCUMENT_ANALYSIS", tasks
    if "propose_stock" in tasks:
        return "PROPOSE_STOCK_ADJUSTMENT", tasks
    if "propose_price" in tasks:
        return "PROPOSE_PRICE_UPDATE", tasks
    if "propose_expense" in tasks:
        return "PROPOSE_EXPENSE", tasks
    if "propose_khata" in tasks:
        return "PROPOSE_KHATA_PAYMENT", tasks
    if "what_if" in tasks:
        return "WHAT_IF_SIMULATION", tasks
    if "profit_drop" in tasks:
        return "PROFIT_DROP_INVESTIGATION", tasks
    if "working_capital" in tasks:
        return "WORKING_CAPITAL_AND_MARGIN", tasks
    if "supplier" in tasks:
        return "SUPPLIER_COMPARISON", tasks
    if "briefing" in tasks:
        return "DAILY_BRIEFING_ALERTS", tasks
    if "forecast" in tasks:
        return "DEMAND_FORECAST", tasks
    if "gstr1" in tasks:
        return "GSTR1_REPORT", tasks
    if "audit" in tasks:
        return "AUDIT_ANOMALIES", tasks
    if "sales_summary" in tasks:
        return "SALES_SUMMARY", tasks
    if "financial_pnl" in tasks:
        return "FINANCIAL_PNL", tasks
    if "replenishment_po" in tasks:
        wants_po = any(
            k in q
            for k in [
                "prepare a purchase", "prepare purchase", "purchase draft", "draft purchase",
                "draft po", "create po", "create purchase order", "prepare po", "order them",
                "reorder draft", "place order", "restock draft",
            ]
        )
        if wants_po or mode == "AGENT":
            return "AUTONOMOUS_REORDER_PO", tasks
        return "REORDER_RISK_ANALYSIS", tasks
    if "khata" in tasks:
        return "KHATA_RECEIVABLES", tasks
    if "cash_till" in tasks:
        return "CASH_TILL", tasks
    if "expiry" in tasks:
        return "EXPIRY_RISK", tasks
    if "inventory_lookup" in tasks:
        return "INVENTORY_LOOKUP", tasks

    if mode == "DEEP_ANALYSIS" and any(
        w in q
        for w in [
            "business", "store", "shop", "deep", "overview", "insight", "health", "performance",
            "everything", "full analysis", "ಅಂಗಡಿ", "ವ್ಯಾಪಾರ", "ಸಂಪೂರ್ಣ", "विश्लेषण",
        ]
    ):
        return "MULTI_TASK_ORCHESTRATION", [
            "financial_pnl", "profit_drop", "working_capital", "replenishment_po", "forecast", "khata", "briefing"
        ]

    if prev_ctx.get("last_intent") and any(p in q for p in ["those", "them", "these", "it", "same", "more details", "break down", "drill down", "how did you calculate", "exact numbers", "time range", "date range", "show calculation"]):
        last = prev_ctx["last_intent"]
        if any(w in q for w in ["order", "po", "buy", "restock"]):
            return "AUTONOMOUS_REORDER_PO", ["replenishment_po"]
        if any(w in q for w in ["supplier", "vendor"]):
            return "SUPPLIER_COMPARISON", ["supplier"]
        return last, []

    if any(w in q for w in ["business", "store", "shop", "status", "how is", "how's", "overview", "ಅಂಗಡಿ", "ವ್ಯಾಪಾರ", "दुकान"]):
        return "GENERAL_BUSINESS_ASSIST", []

    return "GENERAL_GPT_CHAT", []


def handle_conversational_greeting(state: TurnState) -> None:
    eff_lang = state.eff_lang
    owner_first = state.owner_first
    biz_name = state.ctx.business.name
    q_low = state.clean_query.lower()
    is_how_are_you = any(
        p in q_low
        for p in (
            "how are you", "how r u", "how are u", "how do you do",
            "how have you been", "how s it going", "hows it going",
            "hegidira", "hegiddira", "ಹೇಗಿದ್ದೀರಾ", "ಹೇಗಿದ್ದೀಯಾ", "ಚೆನ್ನಾಗಿದ್ದೀರಾ",
            "kaise ho", "kaise hain", "kya haal", "कैसे हो", "क्या हाल",
        )
    )
    if is_how_are_you:
        if eff_lang == "kn":
            state.reply_md = f"ಚೆನ್ನಾಗಿದ್ದೇನೆ {owner_first}! ಕೇಳಿದ್ದಕ್ಕೆ ಧನ್ಯವಾದಗಳು. **{biz_name}** ಬಗ್ಗೆ ಇಂದು ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ?"
            state.follow_ups = ["ಈ ತಿಂಗಳ ಲಾಭ ಎಷ್ಟು?", "ಇವತ್ತು ನನ್ನ ಅಂಗಡಿಯಲ್ಲಿ ಎಷ್ಟು ಸೇಲ್ ಆಗಿದೆ?"]
        elif eff_lang == "hi":
            state.reply_md = f"बिल्कुल बढ़िया हूँ {owner_first}, पूछने के लिए धन्यवाद! आज **{biz_name}** में मैं आपकी क्या मदद करूँ?"
            state.follow_ups = ["इस महीने का मुनाफा बताओ", "कम स्टॉक चेक करके PO ड्राफ्ट बनाओ"]
        else:
            state.reply_md = f"Doing great, {owner_first} — thanks for asking! How can I help with **{biz_name}** today?"
            state.follow_ups = ["How much profit did I make this month?", "Which product sold the most today?"]
    elif eff_lang == "kn":
        state.reply_md = f"ನಮಸ್ಕಾರ {owner_first}! 👋 **{biz_name}** ಬಗ್ಗೆ ಇಂದು ನಾನು ನಿಮಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡಲಿ? ಲಾಭ, ಸ್ಟಾಕ್, ಖಾತಾ ಬಾಕಿ ಅಥವಾ ಖರೀದಿ ಡ್ರಾಫ್ಟ್ — ಏನೇ ಇದ್ದರೂ ಕೇಳಿ."
        state.follow_ups = ["ಈ ತಿಂಗಳ ಲಾಭ ಎಷ್ಟು?", "ಕಡಿಮೆ ಸ್ಟಾಕ್ ನೋಡಿ ಖರೀದಿ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ"]
    elif eff_lang == "hi":
        state.reply_md = f"नमस्ते {owner_first}! 👋 **{biz_name}** के लिए आज मैं आपकी क्या मदद कर सकता हूँ? मुनाफा, स्टॉक, खाता बकाया या ऑर्डर ड्राफ्ट के बारे में कुछ भी पूछें।"
        state.follow_ups = ["इस महीने का मुनाफा बताओ", "कम स्टॉक चेक करके PO ड्राफ्ट बनाओ"]
    else:
        state.reply_md = f"Hey {owner_first}! 👋 How can I help you with **{biz_name}** today?"
        state.follow_ups = ["How much profit did I make this month?", "Check low stock & prepare a PO draft"]


def handle_conversational_ack(state: TurnState) -> None:
    eff_lang = state.eff_lang
    state.reply_md = _L(
        eff_lang,
        "You're welcome! Let me know anytime you need anything else for your shop.",
        "ಧನ್ಯವಾದಗಳು! ವ್ಯಾಪಾರದ ಬಗ್ಗೆ ಬೇರೆ ಏನಾದರೂ ಕೇಳಬೇಕಿದ್ದರೆ ಯಾವಾಗ ಬೇಕಾದರೂ ಕೇಳಿ.",
        "आपका स्वागत है! जब भी दुकान से जुड़ा कुछ पूछना हो, ज़रूर बताइए।",
    )
    state.follow_ups = [
        _L(eff_lang, "Today's sales & profit", "ಇಂದಿನ ಮಾರಾಟ ಮತ್ತು ಲಾಭ ಎಷ್ಟು?", "आज की बिक्री और मुनाफा"),
        _L(eff_lang, "Any low stock items?", "ಕಡಿಮೆ ಸ್ಟಾಕ್ ವಸ್ತುಗಳಿವೆಯೇ?", "कम स्टॉक वाले सामान"),
    ]


def handle_conversational_help(state: TurnState) -> None:
    eff_lang = state.eff_lang
    biz_name = state.ctx.business.name
    if eff_lang == "kn":
        state.reply_md = (
            f"ನಾನು **{biz_name}** ಅಂಗಡಿಯ ನಿಮ್ಮ ಸ್ಮಾರ್ಟ್ AI ಸಹಾಯಕ.\n\n"
            "- **ಸಾಮಾನ್ಯ ChatGPT ಸಹಾಯ:** ವ್ಯಾಪಾರ ಸಲಹೆ, ಲಾಭದ ಲೆಕ್ಕಾಚಾರ, ಗ್ರಾಹಕರಿಗೆ ವಾಟ್ಸಾಪ್ ಸಂದೇಶ ಬರೆಯುವುದು.\n"
            "- **ಲೈವ್ ಅಂಗಡಿ ಡೇಟಾ (Normal / Deep):** ತಿಂಗಳ ಲಾಭ, ಲಾಭ ಇಳಿಕೆ ಕಾರಣ, ಕಡಿಮೆ ಸ್ಟಾಕ್, ಗ್ರಾಹಕರ ಖಾತಾ ಬಾಕಿ, ಸರಬರಾಜುದಾರರ ಬೆಲೆ ಹೋಲಿಕೆ.\n"
            "- **ಕಾರ್ಯಗಳ ನಿರ್ವಹಣೆ:** ಖರೀದಿ ಆರ್ಡರ್ ಡ್ರಾಫ್ಟ್, ಅನುಮೋದನೆಗಳು, ಅಲರ್ಟ್‌ಗಳು, ಬಿಲ್ ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಮತ್ತು ಆಟೋಮೇಷನ್ ನಿಯಮಗಳು."
        )
        state.follow_ups = ["ಈ ತಿಂಗಳ ಲಾಭ ಎಷ್ಟು?", "ಕಡಿಮೆ ಸ್ಟಾಕ್ ನೋಡಿ ಖರೀದಿ ಡ್ರಾಫ್ಟ್ ಮಾಡಿ"]
    elif eff_lang == "hi":
        state.reply_md = (
            f"मैं **{biz_name}** के लिए आपका स्मार्ट AI सहायक हूँ।\n\n"
            "- **मुनाफा और बिक्री:** आज/महीने का मुनाफा, खर्चा और कम मार्जिन कारण समझें।\n"
            "- **स्टॉक और ऑर्डर (PO):** कम स्टॉक देखकर Purchase Order ड्राफ्ट बनवाएँ।\n"
            "- **खाता, सप्लायर और ऑटोमेशन:** उधार बकाया, सप्लायर रेट तुलना और रोज़मर्रा की रिपोर्ट देखें।"
        )
        state.follow_ups = ["इस महीने का मुनाफा बताओ", "कम स्टॉक चेक करके PO ड्राफ्ट बनाओ"]
    else:
        state.reply_md = (
            f"I'm your **SmartStock AI** assistant for **{biz_name}**. You can chat normally in English, ಕನ್ನಡ, or हिन्दी:\n\n"
            "- **Quick or Deep Store Answers:** Ask about profit, sales, low stock, Khata dues, supplier quotes, forecasts, or alerts.\n"
            "- **Actions & Approvals:** Ask me to prepare PO drafts, adjust stock, inspect pending approvals, upload invoices/CSVs, or automate daily checks.\n"
            "- **Everyday Help:** Ask for pricing math, customer growth tips, or WhatsApp offer messages.\n\n"
            "Use **Normal** in the search bar for quick direct answers, or **Deep** for in-depth charts, tables, and multi-agent store analysis."
        )
        state.follow_ups = ["How much profit did I make this month?", "Show pending approvals & today's briefing"]


def handle_general_gpt_chat(state: TurnState) -> None:
    try:
        from app.models.product import Product
        from app.smartstock_ai.tools.read_tools import tool_workspace_overview

        ws = tool_workspace_overview(state.db, state.ctx)
        prod_names = [
            r[0]
            for r in state.db.query(Product.name)
            .filter(Product.business_id == state.bid, Product.is_active == True)
            .order_by(Product.name.asc())
            .limit(40)
            .all()
        ]
        if isinstance(ws, dict):
            state.verified_dict["store_snapshot"] = {
                "business_name": ws.get("business_name") or state.ctx.business.name,
                "active_skus": ws.get("active_skus", 0),
                "low_stock_skus": ws.get("low_stock_skus", 0),
                "out_of_stock_skus": ws.get("out_of_stock_skus", 0),
                "open_purchase_orders": ws.get("open_purchase_orders", 0),
                "sample_catalog_items": prod_names,
            }
    except Exception:
        pass

    state.reply_md, state.follow_ups = build_general_gpt_reply(
        query=state.clean_query,
        normalized_query=state.normalized_q,
        lang=state.eff_lang,
        mode=state.mode,
        shop_name=state.ctx.business.name,
        owner_name=state.owner_first,
    )
