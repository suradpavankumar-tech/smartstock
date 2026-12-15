"""WP-02 Purchase Order Receiving Ledger and Over-Receiving Safeguards Schema.

Revision ID: 003_wp02_purchase_receiving
Revises: 002_wp01_fefo_batches
Create Date: 2026-12-10
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "003_wp02_purchase_receiving"
down_revision: Union[str, None] = "002_wp01_fefo_batches"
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
    bind = op.get_bind()

    # Step 1A: Ensure purchase_receipts columns, FK, and indexes exist before backfill
    v1.reconcile_table_additions(
        op,
        "purchase_receipts",
        columns=[
            lambda: sa.Column("business_id", sa.Integer(), nullable=True),
            lambda: sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        ],
        fks=[
            {
                "name": "fk_purchase_receipts_business_id_businesses",
                "cols": ["business_id"],
                "ref_table": "businesses",
                "ref_cols": ["id"],
                "ondelete": "CASCADE",
            }
        ],
        indexes=[
            ("ix_purchase_receipts_business_id", ["business_id"], False),
            ("ix_purchase_receipts_idempotency_key", ["idempotency_key"], False),
        ],
    )

    # Step 1B: Safe deterministic backfill of business_id from parent purchase_orders
    bind.exec_driver_sql(
        """
        UPDATE purchase_receipts
        SET business_id = (
            SELECT purchase_orders.business_id
            FROM purchase_orders
            WHERE purchase_orders.id = purchase_receipts.purchase_order_id
        )
        WHERE business_id IS NULL
        """
    )
    orphan_count = bind.exec_driver_sql(
        "SELECT COUNT(*) FROM purchase_receipts WHERE business_id IS NULL"
    ).scalar()
    if orphan_count and int(orphan_count) > 0:
        raise RuntimeError(
            f"Found {orphan_count} purchase_receipts rows without a valid parent purchase_orders.business_id."
        )

    # Step 1C: Enforce unique constraints after pre-flight duplicate checks
    v1.reconcile_table_additions(
        op,
        "purchase_receipts",
        uqs=[
            {"name": "uq_po_receipt_number", "cols": ["purchase_order_id", "receipt_number"]},
            {"name": "uq_purchase_receipt_idempotency", "cols": ["business_id", "idempotency_key"]},
        ],
    )

    # Step 2: Create purchase_receipt_items
    v1.ensure_table(
        op,
        "purchase_receipt_items",
        lambda: op.create_table(
            "purchase_receipt_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("purchase_receipt_id", sa.Integer(), nullable=False),
            sa.Column("purchase_order_item_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("batch_id", sa.Integer(), nullable=True),
            sa.Column("quantity_received", sa.Float(), nullable=False),
            sa.Column("unit_cost", sa.Float(), nullable=False),
            sa.Column("batch_number", sa.String(length=100), nullable=True),
            sa.Column("expiry_date", sa.Date(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["batch_id"], ["product_batches.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["purchase_order_item_id"], ["purchase_order_items.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["purchase_receipt_id"], ["purchase_receipts.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_purchase_receipt_items_id", ["id"], False),
            ("ix_purchase_receipt_items_purchase_receipt_id", ["purchase_receipt_id"], False),
            ("ix_purchase_receipt_items_purchase_order_item_id", ["purchase_order_item_id"], False),
            ("ix_purchase_receipt_items_product_id", ["product_id"], False),
            ("ix_purchase_receipt_items_batch_id", ["batch_id"], False),
        ],
    )


def downgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    is_sqlite = v1.is_sqlite_bind(bind)

    # Step 2: Drop purchase_receipt_items
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("purchase_receipt_items"):
        op.drop_table("purchase_receipt_items")

    # Step 1: Revert purchase_receipts additions
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("purchase_receipts"):
        for uq_name, uq_cols in (
            ("uq_purchase_receipt_idempotency", ["business_id", "idempotency_key"]),
            ("uq_po_receipt_number", ["purchase_order_id", "receipt_number"]),
        ):
            inspector = v1.fresh_inspector(op)
            if v1.find_unique_constraint(inspector, "purchase_receipts", uq_name, uq_cols):
                if is_sqlite:
                    with op.batch_alter_table("purchase_receipts", naming_convention=v1.V1_NAMING_CONVENTION, recreate="always") as batch_op:
                        batch_op.drop_constraint(uq_name, type_="unique")
                else:
                    op.drop_constraint(uq_name, "purchase_receipts", type_="unique")

        inspector = v1.fresh_inspector(op)
        existing_idx_names = {ix.get("name") for ix in inspector.get_indexes("purchase_receipts")}
        for ix_name in ("ix_purchase_receipts_idempotency_key", "ix_purchase_receipts_business_id"):
            if ix_name in existing_idx_names:
                op.drop_index(ix_name, table_name="purchase_receipts")

        inspector = v1.fresh_inspector(op)
        cols = v1.column_map(inspector, "purchase_receipts")
        fk = v1.find_fk(inspector, "purchase_receipts", ["business_id"], "businesses")
        if is_sqlite:
            if fk or "idempotency_key" in cols or "business_id" in cols:
                with op.batch_alter_table("purchase_receipts", naming_convention=v1.V1_NAMING_CONVENTION, recreate="always") as batch_op:
                    if fk:
                        batch_op.drop_constraint(fk.get("name") or "fk_purchase_receipts_business_id_businesses", type_="foreignkey")
                    if "idempotency_key" in cols:
                        batch_op.drop_column("idempotency_key")
                    if "business_id" in cols:
                        batch_op.drop_column("business_id")
        else:
            if fk and fk.get("name"):
                op.drop_constraint(fk["name"], "purchase_receipts", type_="foreignkey")
            if "idempotency_key" in cols:
                op.drop_column("purchase_receipts", "idempotency_key")
            if "business_id" in cols:
                op.drop_column("purchase_receipts", "business_id")
