"""WP-04 Khata Payment Allocation, Reversals, and Cash Drawer Reconciliation Schema.

Revision ID: 004_wp04_khata_allocations
Revises: 003_wp02_purchase_receiving
Create Date: 2026-12-10
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "004_wp04_khata_allocations"
down_revision: Union[str, None] = "003_wp02_purchase_receiving"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _v1():
    helper_path = Path(__file__).resolve().parents[1] / "helpers" / "v1_reconcile.py"
    spec = importlib.util.spec_from_file_location("smartstock_alembic_v1_reconcile", helper_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def upgrade() -> None:
    v1 = _v1()

    # 1. Create customer_payments (and reconcile partial legacy columns/UQs if table already existed)
    created_cp = v1.ensure_table(
        op,
        "customer_payments",
        lambda: op.create_table(
            "customer_payments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("customer_id", sa.Integer(), nullable=False),
            sa.Column("amount", sa.Float(), nullable=False),
            sa.Column("payment_method", sa.String(length=32), nullable=False),
            sa.Column("reference_note", sa.Text(), nullable=True),
            sa.Column("idempotency_key", sa.String(length=120), nullable=True),
            sa.Column("unallocated_legacy_applied", sa.Float(), nullable=False),
            sa.Column("is_reversed", sa.Boolean(), nullable=False),
            sa.Column("reversed_at", sa.DateTime(), nullable=True),
            sa.Column("reversed_reason", sa.String(length=255), nullable=True),
            sa.Column("reversed_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["reversed_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("business_id", "idempotency_key", name="uq_customer_payment_idempotency"),
        ),
        indexes=[
            ("ix_customer_payments_id", ["id"], False),
            ("ix_customer_payments_business_id", ["business_id"], False),
            ("ix_customer_payments_customer_id", ["customer_id"], False),
            ("ix_customer_payments_idempotency_key", ["idempotency_key"], False),
            ("ix_customer_payments_is_reversed", ["is_reversed"], False),
            ("ix_customer_payments_created_by_user_id", ["created_by_user_id"], False),
            ("ix_customer_payments_created_at", ["created_at"], False),
        ],
    )
    if not created_cp:
        v1.reconcile_table_additions(
            op,
            "customer_payments",
            columns=[
                lambda: sa.Column(
                    "unallocated_legacy_applied",
                    sa.Float(),
                    nullable=False,
                    server_default=sa.text("0.0"),
                ),
                lambda: sa.Column("reversed_by_user_id", sa.Integer(), nullable=True),
            ],
            fks=[
                {
                    "name": "fk_customer_payments_reversed_by_user_id_users",
                    "cols": ["reversed_by_user_id"],
                    "ref_table": "users",
                    "ref_cols": ["id"],
                    "ondelete": "SET NULL",
                }
            ],
            uqs=[{"name": "uq_customer_payment_idempotency", "cols": ["business_id", "idempotency_key"]}],
        )

    # 2. Create customer_payment_allocations
    v1.ensure_table(
        op,
        "customer_payment_allocations",
        lambda: op.create_table(
            "customer_payment_allocations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("payment_id", sa.Integer(), nullable=False),
            sa.Column("invoice_id", sa.Integer(), nullable=False),
            sa.Column("allocated_amount", sa.Float(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["payment_id"], ["customer_payments.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_customer_payment_allocations_id", ["id"], False),
            ("ix_customer_payment_allocations_business_id", ["business_id"], False),
            ("ix_customer_payment_allocations_payment_id", ["payment_id"], False),
            ("ix_customer_payment_allocations_invoice_id", ["invoice_id"], False),
        ],
    )

    # 3. Add cash_shifts.cash_khata_collections with safe 0.0 server default preserving existing rows
    v1.reconcile_table_additions(
        op,
        "cash_shifts",
        columns=[
            lambda: sa.Column(
                "cash_khata_collections",
                sa.Float(),
                nullable=False,
                server_default=sa.text("0.0"),
            )
        ],
    )


def downgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    is_sqlite = v1.is_sqlite_bind(bind)

    inspector = v1.fresh_inspector(op)
    if inspector.has_table("cash_shifts"):
        if "cash_khata_collections" in v1.column_map(inspector, "cash_shifts"):
            if is_sqlite:
                with op.batch_alter_table("cash_shifts", naming_convention=v1.V1_NAMING_CONVENTION) as batch_op:
                    batch_op.drop_column("cash_khata_collections")
            else:
                op.drop_column("cash_shifts", "cash_khata_collections")

    inspector = v1.fresh_inspector(op)
    if inspector.has_table("customer_payment_allocations"):
        op.drop_table("customer_payment_allocations")

    inspector = v1.fresh_inspector(op)
    if inspector.has_table("customer_payments"):
        op.drop_table("customer_payments")
