from typing import Callable, Dict

from app.smartstock_ai.handlers.document_handlers import handle_document_analysis, handle_manage_documents
from app.smartstock_ai.handlers.finance_handlers import (
    handle_cash_till,
    handle_financial_pnl,
    handle_gstr1_report,
    handle_khata_receivables,
    handle_profit_drop,
    handle_propose_expense,
    handle_propose_khata_payment,
    handle_sales_summary,
    handle_what_if_simulation,
    handle_working_capital,
)
from app.smartstock_ai.handlers.intent_router import (
    classify_intent,
    handle_conversational_ack,
    handle_conversational_greeting,
    handle_conversational_help,
    handle_general_gpt_chat,
)
from app.smartstock_ai.handlers.inventory_handlers import (
    handle_demand_forecast,
    handle_expiry_risk,
    handle_inventory_lookup,
    handle_propose_price_update,
    handle_propose_stock_adjustment,
    handle_reorder_or_po,
    handle_supplier_comparison,
)
from app.smartstock_ai.handlers.multi_task_handler import handle_multi_task_orchestration
from app.smartstock_ai.handlers.shared import TurnState
from app.smartstock_ai.handlers.workflow_handlers import (
    handle_audit_anomalies,
    handle_daily_briefing_alerts,
    handle_general_business_assist,
    handle_manage_approvals,
    handle_manage_memories,
    handle_manage_workflows,
    handle_save_memory,
)

INTENT_HANDLERS: Dict[str, Callable[[TurnState], None]] = {
    "CONVERSATIONAL_GREETING": handle_conversational_greeting,
    "CONVERSATIONAL_ACK": handle_conversational_ack,
    "CONVERSATIONAL_HELP": handle_conversational_help,
    "GENERAL_GPT_CHAT": handle_general_gpt_chat,
    "MANAGE_APPROVALS": handle_manage_approvals,
    "MANAGE_MEMORIES": handle_manage_memories,
    "MANAGE_DOCUMENTS": handle_manage_documents,
    "MANAGE_WORKFLOWS": handle_manage_workflows,
    "SAVE_MEMORY": handle_save_memory,
    "SALES_SUMMARY": handle_sales_summary,
    "PROFIT_DROP_INVESTIGATION": handle_profit_drop,
    "FINANCIAL_PNL": handle_financial_pnl,
    "WORKING_CAPITAL_AND_MARGIN": handle_working_capital,
    "SUPPLIER_COMPARISON": handle_supplier_comparison,
    "AUTONOMOUS_REORDER_PO": handle_reorder_or_po,
    "REORDER_RISK_ANALYSIS": handle_reorder_or_po,
    "PROPOSE_STOCK_ADJUSTMENT": handle_propose_stock_adjustment,
    "PROPOSE_PRICE_UPDATE": handle_propose_price_update,
    "PROPOSE_EXPENSE": handle_propose_expense,
    "PROPOSE_KHATA_PAYMENT": handle_propose_khata_payment,
    "DOCUMENT_ANALYSIS": handle_document_analysis,
    "WHAT_IF_SIMULATION": handle_what_if_simulation,
    "DEMAND_FORECAST": handle_demand_forecast,
    "DAILY_BRIEFING_ALERTS": handle_daily_briefing_alerts,
    "KHATA_RECEIVABLES": handle_khata_receivables,
    "CASH_TILL": handle_cash_till,
    "EXPIRY_RISK": handle_expiry_risk,
    "AUDIT_ANOMALIES": handle_audit_anomalies,
    "GSTR1_REPORT": handle_gstr1_report,
    "INVENTORY_LOOKUP": handle_inventory_lookup,
    "MULTI_TASK_ORCHESTRATION": handle_multi_task_orchestration,
    "GENERAL_BUSINESS_ASSIST": handle_general_business_assist,
}

__all__ = ["INTENT_HANDLERS", "classify_intent", "handle_general_business_assist"]
