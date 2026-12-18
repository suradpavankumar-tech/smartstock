import os
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import IntegrityError, ProgrammingError
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import NullPool
from app.config import resolve_environment, settings

database_url = settings.DATABASE_URL
if database_url.startswith("postgres://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgres://"):]
elif database_url.startswith("postgresql://"):
    database_url = "postgresql+psycopg://" + database_url[len("postgresql://"):]

is_sqlite = database_url.startswith("sqlite")

if is_sqlite:
    engine = create_engine(
        database_url,
        connect_args={"check_same_thread": False},
        pool_pre_ping=True,
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()
else:
    if settings.IS_SERVERLESS:
        engine = create_engine(
            database_url,
            poolclass=NullPool,
            pool_pre_ping=True,
        )
    else:
        engine = create_engine(
            database_url,
            pool_pre_ping=True,
            pool_recycle=300,
            pool_size=5,
            max_overflow=5,
        )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


REQUIRED_ALEMBIC_REVISION = "008_decimal_precision_and_refresh_tokens"
REQUIRED_GOVERNANCE_TABLES = (
    "alembic_version",
    "businesses",
    "users",
    "business_memberships",
    "staff_invitations",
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
    "customer_payments",
    "customer_payment_allocations",
    "cash_shifts",
    "ai_approvals",
)
REQUIRED_GOVERNANCE_COLUMNS = {
    "users": ("token_version", "origin_business_id"),
    "refresh_tokens": ("token_hash", "expires_at"),
    "promo_codes": ("code", "discount_type"),
    "customers": ("loyalty_points",),
    "invoices": ("promo_code_id", "promo_discount_amount", "loyalty_points_earned"),
    "stock_movements": ("batch_id",),
    "sales_returns": ("idempotency_key",),
    "sales_return_items": ("batch_id",),
    "purchase_receipts": ("business_id", "idempotency_key"),
    "cash_shifts": ("cash_khata_collections",),
}


def verify_schema_readiness(bind_engine=None) -> dict:
    """Strictly read-only startup check enforcing Alembic migration readiness."""
    target_engine = bind_engine or engine
    with target_engine.connect() as connection:
        inspector = inspect(connection)
        present_tables = set(inspector.get_table_names())
        if "alembic_version" not in present_tables:
            raise RuntimeError(
                "Database schema is uninitialized ('alembic_version' table missing). "
                "Run 'alembic upgrade head' before starting the application."
            )

        versions = [
            row[0]
            for row in connection.execute(text("SELECT version_num FROM alembic_version")).fetchall()
        ]
        if versions != [REQUIRED_ALEMBIC_REVISION]:
            raise RuntimeError(
                f"Database schema revision mismatch: expected '{REQUIRED_ALEMBIC_REVISION}', "
                f"found {versions!r}. Run 'alembic upgrade head' before starting the application."
            )

        missing_tables = [t for t in REQUIRED_GOVERNANCE_TABLES if t not in present_tables]
        if missing_tables:
            raise RuntimeError(
                f"Database schema missing required tables: {missing_tables}. Run 'alembic upgrade head'."
            )

        missing_columns = []
        for table_name, req_cols in REQUIRED_GOVERNANCE_COLUMNS.items():
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name in req_cols:
                if col_name not in existing_cols:
                    missing_columns.append(f"{table_name}.{col_name}")
        if missing_columns:
            raise RuntimeError(
                f"Database schema missing required columns: {missing_columns}. Run 'alembic upgrade head'."
            )

        return {
            "status": "ready",
            "alembic_revision": versions[0],
            "table_count": len(present_tables - {"alembic_version"}),
        }


def ensure_tables_initialized():
    """Verify Alembic readiness in production/staging; allow explicit dev/test bootstrap only outside them."""
    active_env = resolve_environment()
    if active_env in ("production", "staging"):
        return verify_schema_readiness()

    disable_runtime = os.getenv("DISABLE_RUNTIME_SCHEMA_INIT", "").strip().lower() in ("1", "true", "yes")
    if disable_runtime:
        return verify_schema_readiness()

    if is_sqlite:
        Base.metadata.create_all(bind=engine)
        ensure_schema_compatibility()
        return

    try:
        Base.metadata.create_all(bind=engine, checkfirst=True)
    except (IntegrityError, ProgrammingError) as exc:
        # Handle concurrent cold-start DDL races (e.g., duplicate enum/table creation)
        inspector = inspect(engine)
        if not inspector.has_table("businesses"):
            raise exc

def ensure_schema_compatibility():
    """Add columns introduced after the initial SQLite schema was created (dev/test only)."""
    if resolve_environment() in ("production", "staging"):
        raise RuntimeError(
            "Runtime compatibility DDL is prohibited in production and staging environments."
        )
    if not settings.DATABASE_URL.startswith("sqlite"):
        return
    with engine.begin() as connection:
        columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(businesses)")}
        if "tax_mode" not in columns:
            connection.exec_driver_sql(
                "ALTER TABLE businesses ADD COLUMN tax_mode VARCHAR(32) NOT NULL DEFAULT 'REGULAR_GST'"
            )
        if "upi_vpa" not in columns:
            connection.exec_driver_sql("ALTER TABLE businesses ADD COLUMN upi_vpa VARCHAR(100)")

        inv_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(invoices)")}
        if "paid_amount" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN paid_amount NUMERIC(12, 2) DEFAULT 0.0")
        if "credit_amount" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN credit_amount NUMERIC(12, 2) DEFAULT 0.0")
        if "promo_code_id" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN promo_code_id INTEGER REFERENCES promo_codes(id) ON DELETE SET NULL")
        if "promo_code" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN promo_code VARCHAR(50)")
        if "promo_discount_amount" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN promo_discount_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00")
        if "loyalty_points_earned" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN loyalty_points_earned NUMERIC(12, 2) NOT NULL DEFAULT 0.00")
        if "loyalty_points_redeemed" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN loyalty_points_redeemed NUMERIC(12, 2) NOT NULL DEFAULT 0.00")
        if "loyalty_discount_amount" not in inv_columns:
            connection.exec_driver_sql("ALTER TABLE invoices ADD COLUMN loyalty_discount_amount NUMERIC(12, 2) NOT NULL DEFAULT 0.00")

        cust_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(customers)")}
        if cust_columns and "loyalty_points" not in cust_columns:
            connection.exec_driver_sql("ALTER TABLE customers ADD COLUMN loyalty_points NUMERIC(12, 2) NOT NULL DEFAULT 0.00")

        sm_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(stock_movements)")}
        if sm_columns and "batch_id" not in sm_columns:
            connection.exec_driver_sql("ALTER TABLE stock_movements ADD COLUMN batch_id INTEGER REFERENCES product_batches(id) ON DELETE SET NULL")

        sr_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(sales_return_items)")}
        if sr_columns and "batch_id" not in sr_columns:
            connection.exec_driver_sql("ALTER TABLE sales_return_items ADD COLUMN batch_id INTEGER REFERENCES product_batches(id) ON DELETE SET NULL")

        sr_hdr_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(sales_returns)")}
        if sr_hdr_columns:
            if "idempotency_key" not in sr_hdr_columns:
                connection.exec_driver_sql("ALTER TABLE sales_returns ADD COLUMN idempotency_key VARCHAR(120)")
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_sales_return_idempotency "
                "ON sales_returns (business_id, idempotency_key)"
            )

        pr_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(purchase_receipts)")}
        if pr_columns:
            if "business_id" not in pr_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE purchase_receipts ADD COLUMN business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE"
                )
                connection.exec_driver_sql(
                    "UPDATE purchase_receipts SET business_id = ("
                    "SELECT business_id FROM purchase_orders WHERE purchase_orders.id = purchase_receipts.purchase_order_id"
                    ") WHERE business_id IS NULL"
                )
            if "idempotency_key" not in pr_columns:
                connection.exec_driver_sql("ALTER TABLE purchase_receipts ADD COLUMN idempotency_key VARCHAR(120)")
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_purchase_receipt_idempotency "
                "ON purchase_receipts (business_id, idempotency_key)"
            )
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_po_receipt_number "
                "ON purchase_receipts (purchase_order_id, receipt_number)"
            )

        cs_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(cash_shifts)")}
        if cs_columns and "cash_khata_collections" not in cs_columns:
            connection.exec_driver_sql(
                "ALTER TABLE cash_shifts ADD COLUMN cash_khata_collections FLOAT NOT NULL DEFAULT 0.0"
            )

        cp_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(customer_payments)")}
        if cp_columns:
            if "unallocated_legacy_applied" not in cp_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE customer_payments ADD COLUMN unallocated_legacy_applied FLOAT NOT NULL DEFAULT 0.0"
                )
            if "reversed_by_user_id" not in cp_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE customer_payments ADD COLUMN reversed_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL"
                )
            connection.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_payment_idempotency "
                "ON customer_payments (business_id, idempotency_key)"
            )

        user_columns = {row[1] for row in connection.exec_driver_sql("PRAGMA table_info(users)")}
        if user_columns:
            if "token_version" not in user_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE users ADD COLUMN token_version INTEGER NOT NULL DEFAULT 1"
                )
            if "origin_business_id" not in user_columns:
                connection.exec_driver_sql(
                    "ALTER TABLE users ADD COLUMN origin_business_id INTEGER REFERENCES businesses(id) ON DELETE SET NULL"
                )

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
