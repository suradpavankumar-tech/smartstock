"""Remove unused Stock Reconciliation and Anomaly Alerts tables.

Revision ID: 009_remove_reconciliation_and_anomalies
Revises: 008_decimal_precision_and_refresh_tokens
Create Date: 2026-12-18 22:42:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "009_remove_reconciliation_and_anomalies"
down_revision: Union[str, None] = "008_decimal_precision_and_refresh_tokens"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _table_exists(table_name: str) -> bool:
    bind = op.get_bind()
    return sa.inspect(bind).has_table(table_name)


def upgrade() -> None:
    bind = op.get_bind()
    dialect = bind.dialect.name

    for tbl in (
        "stock_reconciliation_items",
        "stock_reconciliation_sessions",
        "anomaly_alerts",
    ):
        if _table_exists(tbl):
            op.drop_table(tbl)

    if dialect == "postgresql":
        for enum_name in (
            "reconciliationstatusenum",
            "anomalyseverityenum",
            "anomalystatusenum",
        ):
            op.execute(sa.text(f"DROP TYPE IF EXISTS {enum_name}"))


def downgrade() -> None:
    if not _table_exists("stock_reconciliation_sessions"):
        op.create_table(
            "stock_reconciliation_sessions",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("session_code", sa.String(length=100), nullable=False),
            sa.Column(
                "status",
                sa.Enum("IN_PROGRESS", "COMPLETED", "CANCELLED", name="reconciliationstatusenum"),
                nullable=False,
                server_default="IN_PROGRESS",
            ),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_stock_reconciliation_sessions_id", "stock_reconciliation_sessions", ["id"])
        op.create_index("ix_stock_reconciliation_sessions_business_id", "stock_reconciliation_sessions", ["business_id"])

    if not _table_exists("stock_reconciliation_items"):
        op.create_table(
            "stock_reconciliation_items",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("session_id", sa.Integer(), sa.ForeignKey("stock_reconciliation_sessions.id", ondelete="CASCADE"), nullable=False),
            sa.Column("product_id", sa.Integer(), sa.ForeignKey("products.id", ondelete="RESTRICT"), nullable=False),
            sa.Column("expected_quantity", sa.Float(), nullable=False),
            sa.Column("counted_quantity", sa.Float(), nullable=False),
            sa.Column("variance_quantity", sa.Float(), nullable=False),
            sa.Column("unit_cost", sa.Float(), nullable=False, server_default="0"),
            sa.Column("variance_value", sa.Float(), nullable=False, server_default="0"),
            sa.Column("reason_code", sa.String(length=100), nullable=True),
            sa.Column("adjustment_applied", sa.Boolean(), nullable=True, server_default=sa.false()),
            sa.Column("notes", sa.Text(), nullable=True),
        )
        op.create_index("ix_stock_reconciliation_items_id", "stock_reconciliation_items", ["id"])
        op.create_index("ix_stock_reconciliation_items_session_id", "stock_reconciliation_items", ["session_id"])
        op.create_index("ix_stock_reconciliation_items_product_id", "stock_reconciliation_items", ["product_id"])

    if not _table_exists("anomaly_alerts"):
        op.create_table(
            "anomaly_alerts",
            sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
            sa.Column("business_id", sa.Integer(), sa.ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False),
            sa.Column("alert_type", sa.String(length=100), nullable=False),
            sa.Column(
                "severity",
                sa.Enum("LOW", "MEDIUM", "HIGH", "CRITICAL", name="anomalyseverityenum"),
                nullable=False,
                server_default="MEDIUM",
            ),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("entity_type", sa.String(length=50), nullable=True),
            sa.Column("entity_id", sa.String(length=100), nullable=True),
            sa.Column(
                "status",
                sa.Enum("PENDING_REVIEW", "RESOLVED", "DISMISSED", name="anomalystatusenum"),
                nullable=False,
                server_default="PENDING_REVIEW",
            ),
            sa.Column("resolution_notes", sa.Text(), nullable=True),
            sa.Column("reviewed_by_user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
        )
        op.create_index("ix_anomaly_alerts_id", "anomaly_alerts", ["id"])
        op.create_index("ix_anomaly_alerts_business_id", "anomaly_alerts", ["business_id"])
        op.create_index("ix_anomaly_alerts_created_at", "anomaly_alerts", ["created_at"])
