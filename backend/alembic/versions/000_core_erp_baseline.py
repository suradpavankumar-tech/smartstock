"""Create Core ERP Baseline Schema (22 Tables Pre-WP-01).

Revision ID: 000_core_erp_baseline
Revises: None
Create Date: 2026-12-10
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "000_core_erp_baseline"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _v1():
    helper_path = Path(__file__).resolve().parents[1] / "helpers" / "v1_reconcile.py"
    spec = importlib.util.spec_from_file_location("smartstock_alembic_v1_reconcile", helper_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ENUM_SPECS = (
    ("taxmodeenum", ("REGULAR_GST", "COMPOSITION_SCHEME", "NON_GST_RETAIL")),
    ("roleenum", ("OWNER", "MANAGER", "CASHIER")),
    (
        "movementtypeenum",
        (
            "OPENING_STOCK",
            "SALE",
            "SALE_RETURN",
            "PURCHASE_RECEIVE",
            "SUPPLIER_RETURN",
            "DAMAGE_WASTAGE",
            "RECONCILIATION_ADJUSTMENT",
            "AUDIT_CORRECTION",
            "TRANSFER",
        ),
    ),
    ("paymentmethodenum", ("CASH", "UPI", "CARD", "CREDIT", "SPLIT")),
    ("invoicestatusenum", ("COMPLETED", "CANCELLED", "REFUNDED")),
    ("postatusenum", ("DRAFT", "ORDERED", "PARTIALLY_RECEIVED", "COMPLETED", "CANCELLED")),
    (
        "expensecategoryenum",
        ("RENT", "ELECTRICITY", "SALARIES", "TRANSPORT", "PACKAGING", "MAINTENANCE", "TAX_FEES", "OTHER"),
    ),
    ("reconciliationstatusenum", ("IN_PROGRESS", "COMPLETED", "CANCELLED")),
    ("anomalyseverityenum", ("LOW", "MEDIUM", "HIGH", "CRITICAL")),
    ("anomalystatusenum", ("PENDING_REVIEW", "RESOLVED", "DISMISSED")),
)


def upgrade() -> None:
    v1 = _v1()
    bind = op.get_bind()
    for enum_name, values in ENUM_SPECS:
        v1.ensure_pg_enum(bind, enum_name, values)

    # 1. businesses
    v1.ensure_table(
        op,
        "businesses",
        lambda: op.create_table(
            "businesses",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("legal_name", sa.String(length=255), nullable=True),
            sa.Column("gstin", sa.String(length=20), nullable=True),
            sa.Column("phone", sa.String(length=20), nullable=True),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column("address_line", sa.Text(), nullable=True),
            sa.Column("city", sa.String(length=100), nullable=True),
            sa.Column("district", sa.String(length=100), nullable=True),
            sa.Column("state", sa.String(length=100), nullable=True),
            sa.Column("pincode", sa.String(length=10), nullable=True),
            sa.Column("currency", sa.String(length=10), nullable=True),
            sa.Column("timezone", sa.String(length=50), nullable=True),
            sa.Column("locale", sa.String(length=20), nullable=True),
            sa.Column(
                "tax_mode",
                v1.pg_enum(("REGULAR_GST", "COMPOSITION_SCHEME", "NON_GST_RETAIL"), "taxmodeenum"),
                nullable=False,
            ),
            sa.Column("upi_vpa", sa.String(length=100), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[("ix_businesses_id", ["id"], False)],
    )

    # 2. users
    v1.ensure_table(
        op,
        "users",
        lambda: op.create_table(
            "users",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("email", sa.String(length=255), nullable=False),
            sa.Column("phone", sa.String(length=20), nullable=True),
            sa.Column("full_name", sa.String(length=255), nullable=False),
            sa.Column("hashed_password", sa.String(length=255), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=True),
            sa.Column("is_superuser", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_users_id", ["id"], False),
            ("ix_users_email", ["email"], True),
            ("ix_users_phone", ["phone"], True),
        ],
    )

    # 3. business_memberships
    v1.ensure_table(
        op,
        "business_memberships",
        lambda: op.create_table(
            "business_memberships",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("role", v1.pg_enum(("OWNER", "MANAGER", "CASHIER"), "roleenum"), nullable=False),
            sa.Column("is_active", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_business_memberships_id", ["id"], False),
            ("ix_business_memberships_user_id", ["user_id"], False),
            ("ix_business_memberships_business_id", ["business_id"], False),
        ],
    )

    # 4. categories
    v1.ensure_table(
        op,
        "categories",
        lambda: op.create_table(
            "categories",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=100), nullable=False),
            sa.Column("section_name", sa.String(length=100), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("is_archived", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_categories_id", ["id"], False),
            ("ix_categories_business_id", ["business_id"], False),
        ],
    )

    # 5. suppliers
    v1.ensure_table(
        op,
        "suppliers",
        lambda: op.create_table(
            "suppliers",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("contact_person", sa.String(length=255), nullable=True),
            sa.Column("phone", sa.String(length=20), nullable=True),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column("gstin", sa.String(length=20), nullable=True),
            sa.Column("address", sa.Text(), nullable=True),
            sa.Column("lead_time_days", sa.Integer(), nullable=False),
            sa.Column("payment_terms_days", sa.Integer(), nullable=False),
            sa.Column("is_active", sa.String(length=10), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_suppliers_id", ["id"], False),
            ("ix_suppliers_business_id", ["business_id"], False),
            ("ix_suppliers_name", ["name"], False),
        ],
    )

    # 6. customers
    v1.ensure_table(
        op,
        "customers",
        lambda: op.create_table(
            "customers",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("phone", sa.String(length=20), nullable=True),
            sa.Column("email", sa.String(length=255), nullable=True),
            sa.Column("address", sa.Text(), nullable=True),
            sa.Column("gstin", sa.String(length=20), nullable=True),
            sa.Column("outstanding_balance", sa.Float(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_customers_id", ["id"], False),
            ("ix_customers_business_id", ["business_id"], False),
            ("ix_customers_name", ["name"], False),
            ("ix_customers_phone", ["phone"], False),
        ],
    )

    # 7. products
    v1.ensure_table(
        op,
        "products",
        lambda: op.create_table(
            "products",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=255), nullable=False),
            sa.Column("description", sa.Text(), nullable=True),
            sa.Column("sku", sa.String(length=100), nullable=True),
            sa.Column("barcode", sa.String(length=100), nullable=True),
            sa.Column("category_id", sa.Integer(), nullable=True),
            sa.Column("supplier_id", sa.Integer(), nullable=True),
            sa.Column("unit", sa.String(length=20), nullable=False),
            sa.Column("purchase_cost", sa.Float(), nullable=False),
            sa.Column("selling_price", sa.Float(), nullable=False),
            sa.Column("tax_rate_percent", sa.Float(), nullable=False),
            sa.Column("current_stock", sa.Float(), nullable=False),
            sa.Column("reorder_threshold", sa.Float(), nullable=False),
            sa.Column("min_order_qty", sa.Float(), nullable=False),
            sa.Column("is_archived", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_products_id", ["id"], False),
            ("ix_products_business_id", ["business_id"], False),
            ("ix_products_name", ["name"], False),
            ("ix_products_sku", ["sku"], False),
            ("ix_products_barcode", ["barcode"], False),
            ("ix_products_category_id", ["category_id"], False),
            ("ix_products_supplier_id", ["supplier_id"], False),
        ],
    )

    # 8. product_batches
    v1.ensure_table(
        op,
        "product_batches",
        lambda: op.create_table(
            "product_batches",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("batch_number", sa.String(length=100), nullable=False),
            sa.Column("quantity", sa.Float(), nullable=False),
            sa.Column("purchase_cost", sa.Float(), nullable=False),
            sa.Column("expiry_date", sa.Date(), nullable=True),
            sa.Column("received_date", sa.Date(), nullable=True),
            sa.Column("is_active", sa.Boolean(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_product_batches_id", ["id"], False),
            ("ix_product_batches_business_id", ["business_id"], False),
            ("ix_product_batches_product_id", ["product_id"], False),
            ("ix_product_batches_expiry_date", ["expiry_date"], False),
        ],
    )

    # 9. stock_movements (Pre-WP-01 baseline: 14 cols, without batch_id)
    v1.ensure_table(
        op,
        "stock_movements",
        lambda: op.create_table(
            "stock_movements",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column(
                "movement_type",
                v1.pg_enum(
                    (
                        "OPENING_STOCK",
                        "SALE",
                        "SALE_RETURN",
                        "PURCHASE_RECEIVE",
                        "SUPPLIER_RETURN",
                        "DAMAGE_WASTAGE",
                        "RECONCILIATION_ADJUSTMENT",
                        "AUDIT_CORRECTION",
                        "TRANSFER",
                    ),
                    "movementtypeenum",
                ),
                nullable=False,
            ),
            sa.Column("quantity", sa.Float(), nullable=False),
            sa.Column("balance_after", sa.Float(), nullable=False),
            sa.Column("unit_cost", sa.Float(), nullable=False),
            sa.Column("total_cost", sa.Float(), nullable=False),
            sa.Column("reference_type", sa.String(length=50), nullable=True),
            sa.Column("reference_id", sa.String(length=100), nullable=True),
            sa.Column("reason", sa.String(length=255), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_stock_movements_id", ["id"], False),
            ("ix_stock_movements_business_id", ["business_id"], False),
            ("ix_stock_movements_product_id", ["product_id"], False),
            ("ix_stock_movements_movement_type", ["movement_type"], False),
            ("ix_stock_movements_created_at", ["created_at"], False),
        ],
    )

    # 10. invoices
    v1.ensure_table(
        op,
        "invoices",
        lambda: op.create_table(
            "invoices",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("invoice_number", sa.String(length=100), nullable=False),
            sa.Column("customer_id", sa.Integer(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("subtotal", sa.Float(), nullable=False),
            sa.Column("discount_amount", sa.Float(), nullable=False),
            sa.Column("tax_amount", sa.Float(), nullable=False),
            sa.Column("cgst_amount", sa.Float(), nullable=False),
            sa.Column("sgst_amount", sa.Float(), nullable=False),
            sa.Column("igst_amount", sa.Float(), nullable=False),
            sa.Column("total_amount", sa.Float(), nullable=False),
            sa.Column("total_cost", sa.Float(), nullable=False),
            sa.Column("paid_amount", sa.Float(), nullable=True),
            sa.Column("credit_amount", sa.Float(), nullable=True),
            sa.Column(
                "payment_method",
                v1.pg_enum(("CASH", "UPI", "CARD", "CREDIT", "SPLIT"), "paymentmethodenum"),
                nullable=False,
            ),
            sa.Column("payment_status", sa.String(length=50), nullable=False),
            sa.Column(
                "status",
                v1.pg_enum(("COMPLETED", "CANCELLED", "REFUNDED"), "invoicestatusenum"),
                nullable=False,
            ),
            sa.Column("idempotency_key", sa.String(length=100), nullable=True),
            sa.Column("customer_name", sa.String(length=255), nullable=True),
            sa.Column("customer_phone", sa.String(length=20), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("cancelled_reason", sa.String(length=255), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("business_id", "invoice_number", name="uq_business_invoice_number"),
        ),
        indexes=[
            ("ix_invoices_id", ["id"], False),
            ("ix_invoices_business_id", ["business_id"], False),
            ("ix_invoices_invoice_number", ["invoice_number"], False),
            ("ix_invoices_customer_id", ["customer_id"], False),
            ("ix_invoices_idempotency_key", ["idempotency_key"], False),
            ("ix_invoices_created_at", ["created_at"], False),
        ],
    )

    # 11. invoice_items
    v1.ensure_table(
        op,
        "invoice_items",
        lambda: op.create_table(
            "invoice_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("invoice_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("product_name", sa.String(length=255), nullable=False),
            sa.Column("unit", sa.String(length=20), nullable=True),
            sa.Column("quantity", sa.Float(), nullable=False),
            sa.Column("unit_price", sa.Float(), nullable=False),
            sa.Column("unit_cost", sa.Float(), nullable=False),
            sa.Column("discount_amount", sa.Float(), nullable=False),
            sa.Column("tax_rate_percent", sa.Float(), nullable=False),
            sa.Column("tax_amount", sa.Float(), nullable=False),
            sa.Column("total_amount", sa.Float(), nullable=False),
            sa.Column("total_cost", sa.Float(), nullable=False),
            sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_invoice_items_id", ["id"], False),
            ("ix_invoice_items_invoice_id", ["invoice_id"], False),
            ("ix_invoice_items_product_id", ["product_id"], False),
        ],
    )

    # 12. sales_returns (Pre-WP-01 baseline: 9 cols, without idempotency_key)
    v1.ensure_table(
        op,
        "sales_returns",
        lambda: op.create_table(
            "sales_returns",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("invoice_id", sa.Integer(), nullable=False),
            sa.Column("return_number", sa.String(length=100), nullable=False),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("refund_amount", sa.Float(), nullable=False),
            sa.Column("reason", sa.String(length=255), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["invoice_id"], ["invoices.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_sales_returns_id", ["id"], False),
            ("ix_sales_returns_business_id", ["business_id"], False),
            ("ix_sales_returns_invoice_id", ["invoice_id"], False),
        ],
    )

    # 13. sales_return_items (Pre-WP-01 baseline: 7 cols, without batch_id)
    v1.ensure_table(
        op,
        "sales_return_items",
        lambda: op.create_table(
            "sales_return_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("sales_return_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("quantity", sa.Float(), nullable=False),
            sa.Column("refund_unit_price", sa.Float(), nullable=False),
            sa.Column("refund_subtotal", sa.Float(), nullable=False),
            sa.Column("restock_inventory", sa.String(length=10), nullable=True),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["sales_return_id"], ["sales_returns.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_sales_return_items_id", ["id"], False),
            ("ix_sales_return_items_sales_return_id", ["sales_return_id"], False),
            ("ix_sales_return_items_product_id", ["product_id"], False),
        ],
    )

    # 14. purchase_orders
    v1.ensure_table(
        op,
        "purchase_orders",
        lambda: op.create_table(
            "purchase_orders",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("supplier_id", sa.Integer(), nullable=False),
            sa.Column("po_number", sa.String(length=100), nullable=False),
            sa.Column(
                "status",
                v1.pg_enum(("DRAFT", "ORDERED", "PARTIALLY_RECEIVED", "COMPLETED", "CANCELLED"), "postatusenum"),
                nullable=False,
            ),
            sa.Column("order_date", sa.Date(), nullable=True),
            sa.Column("expected_delivery_date", sa.Date(), nullable=True),
            sa.Column("received_date", sa.Date(), nullable=True),
            sa.Column("subtotal", sa.Float(), nullable=False),
            sa.Column("tax_amount", sa.Float(), nullable=False),
            sa.Column("total_amount", sa.Float(), nullable=False),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("business_id", "po_number", name="uq_business_po_number"),
        ),
        indexes=[
            ("ix_purchase_orders_id", ["id"], False),
            ("ix_purchase_orders_business_id", ["business_id"], False),
            ("ix_purchase_orders_supplier_id", ["supplier_id"], False),
            ("ix_purchase_orders_po_number", ["po_number"], False),
            ("ix_purchase_orders_status", ["status"], False),
        ],
    )

    # 15. purchase_order_items
    v1.ensure_table(
        op,
        "purchase_order_items",
        lambda: op.create_table(
            "purchase_order_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("purchase_order_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("quantity_ordered", sa.Float(), nullable=False),
            sa.Column("quantity_received", sa.Float(), nullable=False),
            sa.Column("unit_cost", sa.Float(), nullable=False),
            sa.Column("tax_rate_percent", sa.Float(), nullable=False),
            sa.Column("total_cost", sa.Float(), nullable=False),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["purchase_order_id"], ["purchase_orders.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_purchase_order_items_id", ["id"], False),
            ("ix_purchase_order_items_purchase_order_id", ["purchase_order_id"], False),
            ("ix_purchase_order_items_product_id", ["product_id"], False),
        ],
    )

    # 16. purchase_receipts (Pre-WP-02 baseline: 7 cols, without business_id / idempotency_key)
    v1.ensure_table(
        op,
        "purchase_receipts",
        lambda: op.create_table(
            "purchase_receipts",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("purchase_order_id", sa.Integer(), nullable=False),
            sa.Column("receipt_number", sa.String(length=100), nullable=False),
            sa.Column("received_date", sa.Date(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.ForeignKeyConstraint(["purchase_order_id"], ["purchase_orders.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_purchase_receipts_id", ["id"], False),
            ("ix_purchase_receipts_purchase_order_id", ["purchase_order_id"], False),
        ],
    )

    # 17. expenses
    v1.ensure_table(
        op,
        "expenses",
        lambda: op.create_table(
            "expenses",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column(
                "category",
                v1.pg_enum(
                    ("RENT", "ELECTRICITY", "SALARIES", "TRANSPORT", "PACKAGING", "MAINTENANCE", "TAX_FEES", "OTHER"),
                    "expensecategoryenum",
                ),
                nullable=False,
            ),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("amount", sa.Float(), nullable=False),
            sa.Column("payment_method", sa.String(length=50), nullable=True),
            sa.Column("expense_date", sa.Date(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_expenses_id", ["id"], False),
            ("ix_expenses_business_id", ["business_id"], False),
            ("ix_expenses_expense_date", ["expense_date"], False),
        ],
    )

    # 18. stock_reconciliation_sessions
    v1.ensure_table(
        op,
        "stock_reconciliation_sessions",
        lambda: op.create_table(
            "stock_reconciliation_sessions",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("session_code", sa.String(length=100), nullable=False),
            sa.Column(
                "status",
                v1.pg_enum(("IN_PROGRESS", "COMPLETED", "CANCELLED"), "reconciliationstatusenum"),
                nullable=False,
            ),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.Column("created_by_user_id", sa.Integer(), nullable=True),
            sa.Column("started_at", sa.DateTime(), nullable=True),
            sa.Column("completed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_stock_reconciliation_sessions_id", ["id"], False),
            ("ix_stock_reconciliation_sessions_business_id", ["business_id"], False),
        ],
    )

    # 19. stock_reconciliation_items
    v1.ensure_table(
        op,
        "stock_reconciliation_items",
        lambda: op.create_table(
            "stock_reconciliation_items",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("session_id", sa.Integer(), nullable=False),
            sa.Column("product_id", sa.Integer(), nullable=False),
            sa.Column("expected_quantity", sa.Float(), nullable=False),
            sa.Column("counted_quantity", sa.Float(), nullable=False),
            sa.Column("variance_quantity", sa.Float(), nullable=False),
            sa.Column("unit_cost", sa.Float(), nullable=False),
            sa.Column("variance_value", sa.Float(), nullable=False),
            sa.Column("reason_code", sa.String(length=100), nullable=True),
            sa.Column("adjustment_applied", sa.Boolean(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=True),
            sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="RESTRICT"),
            sa.ForeignKeyConstraint(["session_id"], ["stock_reconciliation_sessions.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_stock_reconciliation_items_id", ["id"], False),
            ("ix_stock_reconciliation_items_session_id", ["session_id"], False),
            ("ix_stock_reconciliation_items_product_id", ["product_id"], False),
        ],
    )

    # 20. anomaly_alerts
    v1.ensure_table(
        op,
        "anomaly_alerts",
        lambda: op.create_table(
            "anomaly_alerts",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("alert_type", sa.String(length=100), nullable=False),
            sa.Column(
                "severity",
                v1.pg_enum(("LOW", "MEDIUM", "HIGH", "CRITICAL"), "anomalyseverityenum"),
                nullable=False,
            ),
            sa.Column("description", sa.Text(), nullable=False),
            sa.Column("entity_type", sa.String(length=50), nullable=True),
            sa.Column("entity_id", sa.String(length=100), nullable=True),
            sa.Column(
                "status",
                v1.pg_enum(("PENDING_REVIEW", "RESOLVED", "DISMISSED"), "anomalystatusenum"),
                nullable=False,
            ),
            sa.Column("resolution_notes", sa.Text(), nullable=True),
            sa.Column("reviewed_by_user_id", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_anomaly_alerts_id", ["id"], False),
            ("ix_anomaly_alerts_business_id", ["business_id"], False),
            ("ix_anomaly_alerts_created_at", ["created_at"], False),
        ],
    )

    # 21. audit_logs
    v1.ensure_table(
        op,
        "audit_logs",
        lambda: op.create_table(
            "audit_logs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=True),
            sa.Column("action", sa.String(length=100), nullable=False),
            sa.Column("entity_type", sa.String(length=50), nullable=True),
            sa.Column("entity_id", sa.String(length=100), nullable=True),
            sa.Column("details_json", sa.Text(), nullable=True),
            sa.Column("ip_address", sa.String(length=50), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_audit_logs_id", ["id"], False),
            ("ix_audit_logs_business_id", ["business_id"], False),
            ("ix_audit_logs_user_id", ["user_id"], False),
            ("ix_audit_logs_created_at", ["created_at"], False),
        ],
    )

    # 22. cash_shifts (Pre-WP-04 baseline: 13 cols, without cash_khata_collections)
    v1.ensure_table(
        op,
        "cash_shifts",
        lambda: op.create_table(
            "cash_shifts",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("business_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("opening_float", sa.Float(), nullable=False),
            sa.Column("cash_sales", sa.Float(), nullable=False),
            sa.Column("cash_expenses", sa.Float(), nullable=False),
            sa.Column("cash_refunds", sa.Float(), nullable=False),
            sa.Column("expected_cash", sa.Float(), nullable=False),
            sa.Column("counted_cash", sa.Float(), nullable=True),
            sa.Column("variance", sa.Float(), nullable=True),
            sa.Column("status", sa.String(length=10), nullable=False),
            sa.Column("opened_at", sa.DateTime(), nullable=False),
            sa.Column("closed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["business_id"], ["businesses.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        ),
        indexes=[
            ("ix_cash_shifts_id", ["id"], False),
            ("ix_cash_shifts_business_id", ["business_id"], False),
            ("ix_cash_shifts_user_id", ["user_id"], False),
            ("ix_cash_shifts_status", ["status"], False),
        ],
    )


def downgrade() -> None:
    raise RuntimeError(
        "Protected baseline revision '000_core_erp_baseline' cannot be downgraded; "
        "Core ERP tables are protected from destructive rollback."
    )
