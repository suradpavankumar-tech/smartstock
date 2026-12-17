"""P0 Hardening & Constraints: Invoice idempotency, PurchaseReceipt business_id NOT NULL, CashShift RESTRICT FK.

Revision ID: 007_p0_hardening_and_constraints
Revises: 006_wp07_p0_security_hardening
Create Date: 2026-12-17
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "007_p0_hardening_and_constraints"
down_revision: Union[str, None] = "006_wp07_p0_security_hardening"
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
    is_sqlite = v1.is_sqlite_bind(bind)

    # 1. Partial unique index on invoices(business_id, idempotency_key) where idempotency_key IS NOT NULL
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("invoices"):
        dups = bind.exec_driver_sql(
            """
            SELECT business_id, idempotency_key, COUNT(*) AS cnt
            FROM invoices
            WHERE idempotency_key IS NOT NULL
            GROUP BY business_id, idempotency_key
            HAVING COUNT(*) > 1
            """
        ).fetchall()
        if dups:
            raise RuntimeError(
                f"Cannot create uq_invoice_business_idempotency: found duplicate keys {dups}"
            )
        existing_ix = {ix.get("name") for ix in inspector.get_indexes("invoices")}
        if "uq_invoice_business_idempotency" not in existing_ix:
            op.create_index(
                "uq_invoice_business_idempotency",
                "invoices",
                ["business_id", "idempotency_key"],
                unique=True,
                sqlite_where=sa.text("idempotency_key IS NOT NULL"),
                postgresql_where=sa.text("idempotency_key IS NOT NULL"),
            )

    # 2. Enforce purchase_receipts.business_id NOT NULL after deterministic backfill
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("purchase_receipts"):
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
        orphan_cnt = bind.exec_driver_sql(
            "SELECT COUNT(*) FROM purchase_receipts WHERE business_id IS NULL"
        ).scalar()
        if orphan_cnt and int(orphan_cnt) > 0:
            raise RuntimeError(
                f"Cannot enforce NOT NULL on purchase_receipts.business_id: {orphan_cnt} orphan row(s) found"
            )
        v1.ensure_column_nullable_state(
            op,
            "purchase_receipts",
            "business_id",
            existing_type=sa.Integer(),
            target_nullable=False,
        )

    # 3. Change cash_shifts.user_id FK ondelete from CASCADE to RESTRICT
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("cash_shifts"):
        fk = v1.find_fk(inspector, "cash_shifts", ["user_id"], "users", ["id"])
        curr_ondelete = ((fk.get("options") or {}).get("ondelete") if fk else None)
        if not fk or curr_ondelete != "RESTRICT":
            if is_sqlite:
                with op.batch_alter_table(
                    "cash_shifts",
                    naming_convention=v1.V1_NAMING_CONVENTION,
                    recreate="always",
                ) as batch_op:
                    if fk:
                        drop_name = fk.get("name") or "fk_cash_shifts_user_id_users"
                        batch_op.drop_constraint(drop_name, type_="foreignkey")
                    batch_op.create_foreign_key(
                        "fk_cash_shifts_user_id_users",
                        "users",
                        ["user_id"],
                        ["id"],
                        ondelete="RESTRICT",
                    )
            else:
                if fk and fk.get("name"):
                    op.drop_constraint(fk["name"], "cash_shifts", type_="foreignkey")
                op.create_foreign_key(
                    "fk_cash_shifts_user_id_users",
                    "cash_shifts",
                    "users",
                    ["user_id"],
                    ["id"],
                    ondelete="RESTRICT",
                )


def downgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    is_sqlite = v1.is_sqlite_bind(bind)

    # 3. Revert cash_shifts.user_id FK ondelete back to CASCADE
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("cash_shifts"):
        fk = v1.find_fk(inspector, "cash_shifts", ["user_id"], "users", ["id"])
        curr_ondelete = ((fk.get("options") or {}).get("ondelete") if fk else None)
        if fk and curr_ondelete != "CASCADE":
            if is_sqlite:
                with op.batch_alter_table(
                    "cash_shifts",
                    naming_convention=v1.V1_NAMING_CONVENTION,
                    recreate="always",
                ) as batch_op:
                    drop_name = fk.get("name") or "fk_cash_shifts_user_id_users"
                    batch_op.drop_constraint(drop_name, type_="foreignkey")
                    batch_op.create_foreign_key(
                        "fk_cash_shifts_user_id_users",
                        "users",
                        ["user_id"],
                        ["id"],
                        ondelete="CASCADE",
                    )
            else:
                if fk.get("name"):
                    op.drop_constraint(fk["name"], "cash_shifts", type_="foreignkey")
                op.create_foreign_key(
                    "fk_cash_shifts_user_id_users",
                    "cash_shifts",
                    "users",
                    ["user_id"],
                    ["id"],
                    ondelete="CASCADE",
                )

    # 2. Revert purchase_receipts.business_id to nullable=True
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("purchase_receipts"):
        v1.ensure_column_nullable_state(
            op,
            "purchase_receipts",
            "business_id",
            existing_type=sa.Integer(),
            target_nullable=True,
        )

    # 1. Drop uq_invoice_business_idempotency
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("invoices"):
        existing_ix = {ix.get("name") for ix in inspector.get_indexes("invoices")}
        if "uq_invoice_business_idempotency" in existing_ix:
            op.drop_index("uq_invoice_business_idempotency", table_name="invoices")
