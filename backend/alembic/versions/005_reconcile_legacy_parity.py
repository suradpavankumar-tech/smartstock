"""Final Legacy Schema Parity Reconciliation & 37-Table Verification.

Revision ID: 005_reconcile_legacy_parity
Revises: 004_wp04_khata_allocations
Create Date: 2026-12-10
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "005_reconcile_legacy_parity"
down_revision: Union[str, None] = "004_wp04_khata_allocations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Frozen 37-table parity contract as of WP-05 release (independent of live app.models).
EXPECTED_TABLES_WP05 = frozenset(
    {
        "businesses",
        "users",
        "business_memberships",
        "categories",
        "suppliers",
        "customers",
        "products",
        "product_batches",
        "stock_movements",
        "invoices",
        "invoice_items",
        "invoice_item_batch_allocations",
        "sales_returns",
        "sales_return_items",
        "purchase_orders",
        "purchase_order_items",
        "purchase_receipts",
        "purchase_receipt_items",
        "expenses",
        "stock_reconciliation_sessions",
        "stock_reconciliation_items",
        "anomaly_alerts",
        "audit_logs",
        "cash_shifts",
        "customer_payments",
        "customer_payment_allocations",
        "ai_conversations",
        "ai_messages",
        "ai_tasks",
        "ai_agent_executions",
        "ai_tool_executions",
        "ai_approvals",
        "ai_memories",
        "ai_workflows",
        "ai_alerts",
        "ai_documents",
        "ai_evaluations",
    }
)


def _v1():
    helper_path = Path(__file__).resolve().parents[1] / "helpers" / "v1_reconcile.py"
    spec = importlib.util.spec_from_file_location("smartstock_alembic_v1_reconcile", helper_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def upgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()

    v1.ensure_pg_enum(bind, "taxmodeenum", ("REGULAR_GST", "COMPOSITION_SCHEME", "NON_GST_RETAIL"))

    # 1. Reconcile legacy compatibility columns on businesses
    v1.reconcile_table_additions(
        op,
        "businesses",
        columns=[
            lambda: sa.Column(
                "tax_mode",
                v1.pg_enum(("REGULAR_GST", "COMPOSITION_SCHEME", "NON_GST_RETAIL"), "taxmodeenum"),
                nullable=False,
                server_default=sa.text("'REGULAR_GST'"),
            ),
            lambda: sa.Column("upi_vpa", sa.String(length=100), nullable=True),
        ],
        indexes=[("ix_businesses_id", ["id"], False)],
    )
    v1.ensure_column_nullable_state(
        op,
        "businesses",
        "tax_mode",
        existing_type=v1.pg_enum(("REGULAR_GST", "COMPOSITION_SCHEME", "NON_GST_RETAIL"), "taxmodeenum"),
        target_nullable=False,
    )

    # 2. Reconcile legacy compatibility columns and unique constraint on invoices
    v1.reconcile_table_additions(
        op,
        "invoices",
        columns=[
            lambda: sa.Column("paid_amount", sa.Float(), nullable=True, server_default=sa.text("0.0")),
            lambda: sa.Column("credit_amount", sa.Float(), nullable=True, server_default=sa.text("0.0")),
        ],
        uqs=[{"name": "uq_business_invoice_number", "cols": ["business_id", "invoice_number"]}],
        indexes=[
            ("ix_invoices_id", ["id"], False),
            ("ix_invoices_business_id", ["business_id"], False),
            ("ix_invoices_invoice_number", ["invoice_number"], False),
            ("ix_invoices_customer_id", ["customer_id"], False),
            ("ix_invoices_idempotency_key", ["idempotency_key"], False),
            ("ix_invoices_created_at", ["created_at"], False),
        ],
    )

    # 3. Reconcile purchase_orders unique constraint and indexes
    v1.reconcile_table_additions(
        op,
        "purchase_orders",
        uqs=[{"name": "uq_business_po_number", "cols": ["business_id", "po_number"]}],
        indexes=[
            ("ix_purchase_orders_id", ["id"], False),
            ("ix_purchase_orders_business_id", ["business_id"], False),
            ("ix_purchase_orders_supplier_id", ["supplier_id"], False),
            ("ix_purchase_orders_po_number", ["po_number"], False),
            ("ix_purchase_orders_status", ["status"], False),
        ],
    )

    # 4. WP-03 Schema Verification: ensure ai_approvals idempotency constraint & indexes are present
    v1.reconcile_table_additions(
        op,
        "ai_approvals",
        uqs=[{"name": "uq_ai_approval_idempotency", "cols": ["business_id", "idempotency_key"]}],
        indexes=[
            ("ix_ai_approvals_id", ["id"], False),
            ("ix_ai_approvals_business_id", ["business_id"], False),
            ("ix_ai_approvals_conversation_id", ["conversation_id"], False),
            ("ix_ai_approvals_status", ["status"], False),
            ("ix_ai_approvals_created_at", ["created_at"], False),
        ],
    )

    # 5. Re-verify WP-04 cash_shifts NOT NULL invariant without mutating existing rows
    v1.ensure_column_nullable_state(
        op,
        "cash_shifts",
        "cash_khata_collections",
        existing_type=sa.Float(),
        target_nullable=False,
        server_default=sa.text("0.0"),
    )

    # 6. Final 37-table presence check
    inspector = v1.fresh_inspector(op)
    present_tables = {t for t in inspector.get_table_names() if t != "alembic_version"}
    missing_tables = sorted(EXPECTED_TABLES_WP05 - present_tables)
    if missing_tables:
        raise RuntimeError(
            f"Legacy parity reconciliation incomplete; missing expected tables: {missing_tables}"
        )


def downgrade() -> None:
    # Parity convergence step intentionally leaves legacy core compatibility columns intact on downgrade;
    # WP-01/02/04 tables and columns are reversed in 004 -> 003 -> 002 down to 001_ai_ultra.
    pass
