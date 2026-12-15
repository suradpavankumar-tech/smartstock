"""WP-01 FEFO Batch Allocation and Sales Return Idempotency Schema.

Revision ID: 002_wp01_fefo_batches
Revises: 001_ai_ultra
Create Date: 2026-12-10
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "002_wp01_fefo_batches"
down_revision: Union[str, None] = "001_ai_ultra"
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

    # 1. Create invoice_item_batch_allocations
    v1.ensure_table(
        op,
        "invoice_item_batch_allocations",
        lambda: op.create_table(
            "invoice_item_batch_allocations",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("invoice_id", sa.Integer(), nullable=False),
            sa.Column("invoice_item_id", sa.Integer(), nullable=False),
            sa.Column("batch_id", sa.Integer(), nullable=False),
            sa.Column("quantity_allocated", sa.Float(), nullable=False),
            sa.Column("quantity_returned", sa.Float(), nullable=False),
            sa.Column("unit_cost", sa.Float(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["batch_id"], ["product_batches.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["invoice_item_id"], ["invoice_items.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_invoice_item_batch_allocations_id", ["id"], False),
            ("ix_invoice_item_batch_allocations_business_id", ["business_id"], False),
            ("ix_invoice_item_batch_allocations_invoice_id", ["invoice_id"], False),
            ("ix_invoice_item_batch_allocations_invoice_item_id", ["invoice_item_id"], False),
            ("ix_invoice_item_batch_allocations_batch_id", ["batch_id"], False),
        ],
    )

    # 2. stock_movements.batch_id + FK + index
    v1.reconcile_table_additions(
        op,
        "stock_movements",
        columns=[lambda: sa.Column("batch_id", sa.Integer(), nullable=True)],
        fks=[
            {
                "name": "fk_stock_movements_batch_id_product_batches",
                "cols": ["batch_id"],
                "ref_table": "product_batches",
                "ref_cols": ["id"],
                "ondelete": "SET NULL",
            }
        ],
        indexes=[("ix_stock_movements_batch_id", ["batch_id"], False)],
    )

    # 3. sales_return_items.batch_id + FK + index
    v1.reconcile_table_additions(
        op,
        "sales_return_items",
        columns=[lambda: sa.Column("batch_id", sa.Integer(), nullable=True)],
        fks=[
            {
                "name": "fk_sales_return_items_batch_id_product_batches",
                "cols": ["batch_id"],
                "ref_table": "product_batches",
                "ref_cols": ["id"],
                "ondelete": "SET NULL",
            }
        ],
        indexes=[("ix_sales_return_items_batch_id", ["batch_id"], False)],
    )

    # 4. sales_returns.idempotency_key + unique constraint + index
    v1.reconcile_table_additions(
        op,
        "sales_returns",
        columns=[lambda: sa.Column("idempotency_key", sa.String(length=120), nullable=True)],
        uqs=[{"name": "uq_sales_return_idempotency", "cols": ["business_id", "idempotency_key"]}],
        indexes=[("ix_sales_returns_idempotency_key", ["idempotency_key"], False)],
    )


def downgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    is_sqlite = v1.is_sqlite_bind(bind)

    # 4. Revert sales_returns.idempotency_key
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("sales_returns"):
        if v1.find_unique_constraint(inspector, "sales_returns", "uq_sales_return_idempotency", ["business_id", "idempotency_key"]):
            if is_sqlite:
                with op.batch_alter_table("sales_returns", naming_convention=v1.V1_NAMING_CONVENTION, recreate="always") as batch_op:
                    batch_op.drop_constraint("uq_sales_return_idempotency", type_="unique")
            else:
                op.drop_constraint("uq_sales_return_idempotency", "sales_returns", type_="unique")
        inspector = v1.fresh_inspector(op)
        if any(ix.get("name") == "ix_sales_returns_idempotency_key" for ix in inspector.get_indexes("sales_returns")):
            op.drop_index("ix_sales_returns_idempotency_key", table_name="sales_returns")
        if "idempotency_key" in v1.column_map(v1.fresh_inspector(op), "sales_returns"):
            if is_sqlite:
                with op.batch_alter_table("sales_returns", naming_convention=v1.V1_NAMING_CONVENTION) as batch_op:
                    batch_op.drop_column("idempotency_key")
            else:
                op.drop_column("sales_returns", "idempotency_key")

    # 3. Revert sales_return_items.batch_id
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("sales_return_items"):
        if any(ix.get("name") == "ix_sales_return_items_batch_id" for ix in inspector.get_indexes("sales_return_items")):
            op.drop_index("ix_sales_return_items_batch_id", table_name="sales_return_items")
        inspector = v1.fresh_inspector(op)
        fk = v1.find_fk(inspector, "sales_return_items", ["batch_id"], "product_batches")
        has_col = "batch_id" in v1.column_map(inspector, "sales_return_items")
        if is_sqlite:
            if fk or has_col:
                with op.batch_alter_table("sales_return_items", naming_convention=v1.V1_NAMING_CONVENTION, recreate="always") as batch_op:
                    if fk:
                        batch_op.drop_constraint(fk.get("name") or "fk_sales_return_items_batch_id_product_batches", type_="foreignkey")
                    if has_col:
                        batch_op.drop_column("batch_id")
        else:
            if fk and fk.get("name"):
                op.drop_constraint(fk["name"], "sales_return_items", type_="foreignkey")
            if has_col:
                op.drop_column("sales_return_items", "batch_id")

    # 2. Revert stock_movements.batch_id
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("stock_movements"):
        if any(ix.get("name") == "ix_stock_movements_batch_id" for ix in inspector.get_indexes("stock_movements")):
            op.drop_index("ix_stock_movements_batch_id", table_name="stock_movements")
        inspector = v1.fresh_inspector(op)
        fk = v1.find_fk(inspector, "stock_movements", ["batch_id"], "product_batches")
        has_col = "batch_id" in v1.column_map(inspector, "stock_movements")
        if is_sqlite:
            if fk or has_col:
                with op.batch_alter_table("stock_movements", naming_convention=v1.V1_NAMING_CONVENTION, recreate="always") as batch_op:
                    if fk:
                        batch_op.drop_constraint(fk.get("name") or "fk_stock_movements_batch_id_product_batches", type_="foreignkey")
                    if has_col:
                        batch_op.drop_column("batch_id")
        else:
            if fk and fk.get("name"):
                op.drop_constraint(fk["name"], "stock_movements", type_="foreignkey")
            if has_col:
                op.drop_column("stock_movements", "batch_id")

    # 1. Drop invoice_item_batch_allocations
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("invoice_item_batch_allocations"):
        op.drop_table("invoice_item_batch_allocations")
