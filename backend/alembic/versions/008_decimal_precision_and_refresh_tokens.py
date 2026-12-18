"""WP-05 / v2 Migration 008: Financial Numeric Precision, Refresh Tokens, Promo Codes & Loyalty Points.

Revision ID: 008_decimal_precision_and_refresh_tokens
Revises: 007_p0_hardening_and_constraints
Create Date: 2026-12-17
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Dict, List, Sequence, Tuple, Union

from alembic import op
import sqlalchemy as sa


revision: str = "008_decimal_precision_and_refresh_tokens"
down_revision: Union[str, None] = "007_p0_hardening_and_constraints"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _v1():
    helper_path = Path(__file__).resolve().parents[1] / "helpers" / "v1_reconcile.py"
    spec = importlib.util.spec_from_file_location("smartstock_alembic_v1_reconcile", helper_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# (table_name, [(col_name, numeric_scale, nullable)])
_NUMERIC_COLUMN_SPECS: List[Tuple[str, List[Tuple[str, int, bool]]]] = [
    (
        "invoice_items",
        [
            ("quantity", 3, False),
            ("unit_price", 2, False),
            ("unit_cost", 2, False),
            ("discount_amount", 2, False),
            ("tax_rate_percent", 2, False),
            ("tax_amount", 2, False),
            ("total_amount", 2, False),
            ("total_cost", 2, False),
        ],
    ),
    (
        "invoice_item_batch_allocations",
        [
            ("quantity_allocated", 3, False),
            ("quantity_returned", 3, False),
            ("unit_cost", 2, False),
        ],
    ),
    (
        "sales_returns",
        [
            ("refund_amount", 2, False),
        ],
    ),
    (
        "sales_return_items",
        [
            ("quantity", 3, False),
            ("refund_unit_price", 2, False),
            ("refund_subtotal", 2, False),
        ],
    ),
    (
        "customer_payments",
        [
            ("amount", 2, False),
            ("unallocated_legacy_applied", 2, False),
        ],
    ),
    (
        "customer_payment_allocations",
        [
            ("allocated_amount", 2, False),
        ],
    ),
    (
        "purchase_orders",
        [
            ("subtotal", 2, False),
            ("tax_amount", 2, False),
            ("total_amount", 2, False),
        ],
    ),
    (
        "purchase_order_items",
        [
            ("quantity_ordered", 3, False),
            ("quantity_received", 3, False),
            ("unit_cost", 2, False),
            ("tax_rate_percent", 2, False),
            ("total_cost", 2, False),
        ],
    ),
    (
        "purchase_receipt_items",
        [
            ("quantity_received", 3, False),
            ("unit_cost", 2, False),
        ],
    ),
    (
        "expenses",
        [
            ("amount", 2, False),
        ],
    ),
    (
        "cash_shifts",
        [
            ("opening_float", 2, False),
            ("cash_sales", 2, False),
            ("cash_khata_collections", 2, False),
            ("cash_expenses", 2, False),
            ("cash_refunds", 2, False),
            ("expected_cash", 2, False),
            ("counted_cash", 2, True),
            ("variance", 2, True),
        ],
    ),
]


def _alter_columns_precision(
    v1,
    table_name: str,
    specs: List[Tuple[str, int, bool]],
    *,
    to_numeric: bool,
) -> None:
    bind = op.get_bind()
    inspector = v1.fresh_inspector(op)
    if not inspector.has_table(table_name):
        return
    cols_info = v1.column_map(inspector, table_name)
    valid_specs = [(c, scale, nullable) for c, scale, nullable in specs if c in cols_info]
    if not valid_specs:
        return

    if v1.is_sqlite_bind(bind):
        with op.batch_alter_table(
            table_name,
            naming_convention=v1.V1_NAMING_CONVENTION,
            recreate="always",
        ) as batch_op:
            for col_name, scale, nullable in valid_specs:
                target_type = sa.Numeric(12, scale) if to_numeric else sa.Float()
                prev_type = sa.Float() if to_numeric else sa.Numeric(12, scale)
                batch_op.alter_column(
                    col_name,
                    existing_type=prev_type,
                    type_=target_type,
                    existing_nullable=nullable,
                    nullable=nullable,
                )
    else:
        for col_name, scale, nullable in valid_specs:
            target_type = sa.Numeric(12, scale) if to_numeric else sa.Float()
            prev_type = sa.Float() if to_numeric else sa.Numeric(12, scale)
            op.alter_column(
                table_name,
                col_name,
                existing_type=prev_type,
                type_=target_type,
                existing_nullable=nullable,
                nullable=nullable,
            )


def upgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    is_sqlite = v1.is_sqlite_bind(bind)

    # 1. Create refresh_tokens
    v1.ensure_table(
        op,
        "refresh_tokens",
        lambda: op.create_table(
            "refresh_tokens",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("token_hash", sa.String(length=128), nullable=False),
            sa.Column("expires_at", sa.DateTime(), nullable=False),
            sa.Column("revoked_at", sa.DateTime(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("user_agent", sa.String(length=255), nullable=True),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_refresh_tokens_id", ["id"], False),
            ("ix_refresh_tokens_user_id", ["user_id"], False),
            ("ix_refresh_tokens_token_hash", ["token_hash"], True),
            ("ix_refresh_tokens_expires_at", ["expires_at"], False),
        ],
    )

    # 2. Create promo_codes
    v1.ensure_table(
        op,
        "promo_codes",
        lambda: op.create_table(
            "promo_codes",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("code", sa.String(length=50), nullable=False),
            sa.Column("description", sa.String(length=255), nullable=True),
            sa.Column("discount_type", sa.String(length=20), nullable=False),
            sa.Column("discount_value", sa.Numeric(12, 2), nullable=False),
            sa.Column("min_order_amount", sa.Numeric(12, 2), nullable=False),
            sa.Column("max_discount", sa.Numeric(12, 2), nullable=True),
            sa.Column("valid_from", sa.DateTime(), nullable=True),
            sa.Column("valid_until", sa.DateTime(), nullable=True),
            sa.Column("usage_limit", sa.Integer(), nullable=True),
            sa.Column("times_used", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("business_id", "code", name="uq_promo_code_business_code"),
        ),
        indexes=[
            ("ix_promo_codes_id", ["id"], False),
            ("ix_promo_codes_business_id", ["business_id"], False),
            ("ix_promo_codes_code", ["code"], False),
        ],
    )

    # 3. Customers: loyalty_points + Numeric(12, 2) outstanding_balance
    v1.reconcile_table_additions(
        op,
        "customers",
        columns=[lambda: sa.Column("loyalty_points", sa.Numeric(12, 2), nullable=True)],
    )
    bind.execute(sa.text("UPDATE customers SET loyalty_points = 0.00 WHERE loyalty_points IS NULL"))
    if is_sqlite:
        with op.batch_alter_table(
            "customers",
            naming_convention=v1.V1_NAMING_CONVENTION,
            recreate="always",
        ) as batch_op:
            batch_op.alter_column(
                "outstanding_balance",
                existing_type=sa.Float(),
                type_=sa.Numeric(12, 2),
                existing_nullable=True,
                nullable=True,
            )
            batch_op.alter_column(
                "loyalty_points",
                existing_type=sa.Numeric(12, 2),
                type_=sa.Numeric(12, 2),
                existing_nullable=True,
                nullable=False,
            )
    else:
        op.alter_column(
            "customers",
            "outstanding_balance",
            existing_type=sa.Float(),
            type_=sa.Numeric(12, 2),
            existing_nullable=True,
            nullable=True,
        )
        op.alter_column(
            "customers",
            "loyalty_points",
            existing_type=sa.Numeric(12, 2),
            type_=sa.Numeric(12, 2),
            existing_nullable=True,
            nullable=False,
        )

    # 4. Invoices: promo/loyalty tracking columns + Numeric(12, 2) monetary columns
    v1.reconcile_table_additions(
        op,
        "invoices",
        columns=[
            lambda: sa.Column("promo_code_id", sa.Integer(), nullable=True),
            lambda: sa.Column("promo_code", sa.String(length=50), nullable=True),
            lambda: sa.Column("promo_discount_amount", sa.Numeric(12, 2), nullable=True),
            lambda: sa.Column("loyalty_points_earned", sa.Numeric(12, 2), nullable=True),
            lambda: sa.Column("loyalty_points_redeemed", sa.Numeric(12, 2), nullable=True),
            lambda: sa.Column("loyalty_discount_amount", sa.Numeric(12, 2), nullable=True),
        ],
        fks=[
            {
                "name": "fk_invoices_promo_code_id_promo_codes",
                "cols": ["promo_code_id"],
                "ref_table": "promo_codes",
                "ref_cols": ["id"],
                "ondelete": "SET NULL",
            }
        ],
        indexes=[("ix_invoices_promo_code_id", ["promo_code_id"], False)],
    )
    bind.execute(sa.text("UPDATE invoices SET promo_discount_amount = 0.00 WHERE promo_discount_amount IS NULL"))
    bind.execute(sa.text("UPDATE invoices SET loyalty_points_earned = 0.00 WHERE loyalty_points_earned IS NULL"))
    bind.execute(sa.text("UPDATE invoices SET loyalty_points_redeemed = 0.00 WHERE loyalty_points_redeemed IS NULL"))
    bind.execute(sa.text("UPDATE invoices SET loyalty_discount_amount = 0.00 WHERE loyalty_discount_amount IS NULL"))

    invoice_numeric_cols = [
        ("subtotal", False),
        ("discount_amount", False),
        ("tax_amount", False),
        ("cgst_amount", False),
        ("sgst_amount", False),
        ("igst_amount", False),
        ("total_amount", False),
        ("total_cost", False),
        ("paid_amount", True),
        ("credit_amount", True),
    ]
    invoice_added_nonnull = [
        "promo_discount_amount",
        "loyalty_points_earned",
        "loyalty_points_redeemed",
        "loyalty_discount_amount",
    ]
    if is_sqlite:
        with op.batch_alter_table(
            "invoices",
            naming_convention=v1.V1_NAMING_CONVENTION,
            recreate="always",
        ) as batch_op:
            for col_name, col_nullable in invoice_numeric_cols:
                batch_op.alter_column(
                    col_name,
                    existing_type=sa.Float(),
                    type_=sa.Numeric(12, 2),
                    existing_nullable=col_nullable,
                    nullable=col_nullable,
                )
            for col_name in invoice_added_nonnull:
                batch_op.alter_column(
                    col_name,
                    existing_type=sa.Numeric(12, 2),
                    type_=sa.Numeric(12, 2),
                    existing_nullable=True,
                    nullable=False,
                )
    else:
        for col_name, col_nullable in invoice_numeric_cols:
            op.alter_column(
                "invoices",
                col_name,
                existing_type=sa.Float(),
                type_=sa.Numeric(12, 2),
                existing_nullable=col_nullable,
                nullable=col_nullable,
            )
        for col_name in invoice_added_nonnull:
            op.alter_column(
                "invoices",
                col_name,
                existing_type=sa.Numeric(12, 2),
                type_=sa.Numeric(12, 2),
                existing_nullable=True,
                nullable=False,
            )

    # 5. Remaining monetary and quantity tables -> Numeric(12, 2) / Numeric(12, 3)
    for tbl_name, specs in _NUMERIC_COLUMN_SPECS:
        _alter_columns_precision(v1, tbl_name, specs, to_numeric=True)


def downgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    is_sqlite = v1.is_sqlite_bind(bind)

    # 5. Revert Numeric columns back to Float in reverse order
    for tbl_name, specs in reversed(_NUMERIC_COLUMN_SPECS):
        _alter_columns_precision(v1, tbl_name, specs, to_numeric=False)

    # 4. Revert invoices promo/loyalty columns + Numeric columns -> Float
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("invoices"):
        if any(ix.get("name") == "ix_invoices_promo_code_id" for ix in inspector.get_indexes("invoices")):
            op.drop_index("ix_invoices_promo_code_id", table_name="invoices")
        inspector = v1.fresh_inspector(op)
        fk = v1.find_fk(inspector, "invoices", ["promo_code_id"], "promo_codes")
        inv_cols = v1.column_map(inspector, "invoices")
        drop_cols = [
            c
            for c in (
                "promo_code_id",
                "promo_code",
                "promo_discount_amount",
                "loyalty_points_earned",
                "loyalty_points_redeemed",
                "loyalty_discount_amount",
            )
            if c in inv_cols
        ]
        invoice_numeric_cols = [
            ("subtotal", False),
            ("discount_amount", False),
            ("tax_amount", False),
            ("cgst_amount", False),
            ("sgst_amount", False),
            ("igst_amount", False),
            ("total_amount", False),
            ("total_cost", False),
            ("paid_amount", True),
            ("credit_amount", True),
        ]
        if is_sqlite:
            with op.batch_alter_table(
                "invoices",
                naming_convention=v1.V1_NAMING_CONVENTION,
                recreate="always",
            ) as batch_op:
                if fk:
                    batch_op.drop_constraint(fk.get("name") or "fk_invoices_promo_code_id_promo_codes", type_="foreignkey")
                for col_name in drop_cols:
                    batch_op.drop_column(col_name)
                for col_name, col_nullable in invoice_numeric_cols:
                    if col_name in inv_cols:
                        batch_op.alter_column(
                            col_name,
                            existing_type=sa.Numeric(12, 2),
                            type_=sa.Float(),
                            existing_nullable=col_nullable,
                            nullable=col_nullable,
                        )
        else:
            if fk and fk.get("name"):
                op.drop_constraint(fk["name"], "invoices", type_="foreignkey")
            for col_name in drop_cols:
                op.drop_column("invoices", col_name)
            for col_name, col_nullable in invoice_numeric_cols:
                if col_name in inv_cols:
                    op.alter_column(
                        "invoices",
                        col_name,
                        existing_type=sa.Numeric(12, 2),
                        type_=sa.Float(),
                        existing_nullable=col_nullable,
                        nullable=col_nullable,
                    )

    # 3. Revert customers.loyalty_points and outstanding_balance -> Float
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("customers"):
        cust_cols = v1.column_map(inspector, "customers")
        if is_sqlite:
            with op.batch_alter_table(
                "customers",
                naming_convention=v1.V1_NAMING_CONVENTION,
                recreate="always",
            ) as batch_op:
                if "loyalty_points" in cust_cols:
                    batch_op.drop_column("loyalty_points")
                if "outstanding_balance" in cust_cols:
                    batch_op.alter_column(
                        "outstanding_balance",
                        existing_type=sa.Numeric(12, 2),
                        type_=sa.Float(),
                        existing_nullable=True,
                        nullable=True,
                    )
        else:
            if "loyalty_points" in cust_cols:
                op.drop_column("customers", "loyalty_points")
            if "outstanding_balance" in cust_cols:
                op.alter_column(
                    "customers",
                    "outstanding_balance",
                    existing_type=sa.Numeric(12, 2),
                    type_=sa.Float(),
                    existing_nullable=True,
                    nullable=True,
                )

    # 2. Drop promo_codes
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("promo_codes"):
        op.drop_table("promo_codes")

    # 1. Drop refresh_tokens
    inspector = v1.fresh_inspector(op)
    if inspector.has_table("refresh_tokens"):
        op.drop_table("refresh_tokens")
