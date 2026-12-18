from logging.config import fileConfig

import alembic as alembic_pkg
from alembic import context, util
import sqlalchemy as sa
from sqlalchemy import create_engine, event, inspect, pool

from app.config import normalize_database_url, resolve_migration_database_url
from app.database import Base
import app.models  # noqa: F401 - register all ORM models

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

DEFAULT_INI_URL = "sqlite:///./smartstock.db"
PROTECTED_BASELINE_REVISIONS = frozenset({"000_core_erp_baseline", "001_ai_ultra"})
ALLOWED_NON_MIGRATION_FNS = frozenset(
    {
        "show_current",
        "_display_current_history",
        "display_version",
        "nothing",
        "do_stamp",
        "do_ensure_version",
        "retrieve_migrations",
        "edit_current",
    }
)


def _get_target_url() -> str:
    x_args = context.get_x_argument(as_dictionary=True)
    if x_args.get("db_url"):
        return normalize_database_url(x_args["db_url"])
    configured = (config.get_main_option("sqlalchemy.url") or "").strip()
    if configured and configured != DEFAULT_INI_URL:
        return normalize_database_url(configured)
    return resolve_migration_database_url()


def _assert_downgrade_floor_safe(connection=None) -> None:
    """Fail-closed pre-execution plan guard blocking downgrades below 001_ai_ultra.

    Executes strictly BEFORE context.run_migrations() and any migration DDL so
    prohibited targets (`000_core_erp_baseline`, `base`, relative steps across them,
    or offline `--sql` downgrade ranges) abort prior to running step 1.
    """
    version_parts = tuple(
        int(part) for part in alembic_pkg.__version__.split(".")[:2] if part.isdigit()
    )
    if len(version_parts) < 2 or version_parts < (1, 13):
        raise util.CommandError(
            f"Unsupported Alembic version '{alembic_pkg.__version__}' for pre-execution downgrade guard; failing closed."
        )

    mc = context.get_context()
    migrations_fn = getattr(mc, "_migrations_fn", None)
    if not callable(migrations_fn):
        raise util.CommandError(
            "Alembic MigrationContext._migrations_fn is unavailable; failing closed to protect baseline revisions."
        )

    fn_name = getattr(migrations_fn, "__name__", "")
    if fn_name in ALLOWED_NON_MIGRATION_FNS:
        return

    if fn_name not in ("upgrade", "downgrade"):
        raise util.CommandError(
            f"Unrecognized Alembic operation callback '{fn_name}'; failing closed before execution."
        )

    heads = mc.get_current_heads()
    # Clear SQLAlchemy 2.x autobegin opened by get_current_heads() read query before run_migrations() begins root tx.
    if not mc.as_sql and connection is not None and connection.in_transaction():
        connection.rollback()

    try:
        planned_steps = list(migrations_fn(heads, mc))
    except Exception as exc:
        if isinstance(exc, util.CommandError):
            raise
        raise util.CommandError(
            f"Unable to inspect Alembic migration plan safely: {exc}"
        ) from exc

    for step in planned_steps:
        is_downgrade = getattr(step, "is_downgrade", None)
        script_obj = getattr(step, "revision", None)
        rev_id = getattr(script_obj, "revision", None) if script_obj is not None else None
        if is_downgrade is None or not rev_id:
            raise util.CommandError(
                f"Uninspectable migration step {step!r}; failing closed before execution."
            )
        if is_downgrade and rev_id in PROTECTED_BASELINE_REVISIONS:
            raise util.CommandError(
                f"Blocked pre-execution: downgrade of protected baseline revision '{rev_id}' is prohibited. "
                "Permitted downgrade floor is '001_ai_ultra'."
            )


def _configure_sqlite_migration_engine(connectable) -> None:
    @event.listens_for(connectable, "connect")
    def _on_sqlite_connect(dbapi_connection, _connection_record):
        # Enable full transactional DDL in Python sqlite3 and disable FKs outside BEGIN.
        dbapi_connection.isolation_level = None
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA busy_timeout=5000")
            cursor.execute("PRAGMA foreign_keys=OFF")
        finally:
            cursor.close()

    @event.listens_for(connectable, "begin")
    def _on_sqlite_begin(conn):
        conn.exec_driver_sql("BEGIN")


def _run_sqlite_post_commit_checks(connection) -> None:
    raw = connection.connection.dbapi_connection
    if connection.in_transaction() or raw.in_transaction:
        raise RuntimeError(
            "SQLite connection must not be in an active transaction during post-migration integrity verification."
        )
    cursor = raw.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys=ON")
        fk_state = cursor.execute("PRAGMA foreign_keys").fetchone()
        if not fk_state or fk_state[0] != 1:
            raise RuntimeError(f"Failed to re-enable PRAGMA foreign_keys=ON (got {fk_state!r})")
        fk_violations = cursor.execute("PRAGMA foreign_key_check").fetchall()
        if fk_violations:
            raise RuntimeError(f"Post-migration PRAGMA foreign_key_check violations: {fk_violations}")
        integrity = cursor.execute("PRAGMA integrity_check").fetchall()
        if integrity != [("ok",)]:
            raise RuntimeError(f"Post-migration PRAGMA integrity_check failed: {integrity}")
    finally:
        cursor.close()


def _ensure_version_column_capacity(connection=None, min_length: int = 64) -> None:
    """Ensure alembic_version.version_num supports >32-char revision IDs on PostgreSQL."""
    mc = context.get_context()
    version_col = mc._version.c.get("version_num")
    if version_col is not None and isinstance(version_col.type, sa.String):
        curr_len = getattr(version_col.type, "length", None)
        if curr_len is not None and curr_len < min_length:
            version_col.type = sa.String(min_length)

    if connection is None or connection.dialect.name != "postgresql":
        return

    insp = inspect(connection)
    if not insp.has_table(mc.version_table, schema=mc.version_table_schema):
        return

    cols = insp.get_columns(mc.version_table, schema=mc.version_table_schema)
    ver_info = next((c for c in cols if c.get("name") == "version_num"), None)
    curr_db_len = getattr(ver_info.get("type"), "length", None) if ver_info else None
    if curr_db_len is not None and curr_db_len < min_length:
        tbl_ref = (
            f'"{mc.version_table_schema}"."{mc.version_table}"'
            if mc.version_table_schema
            else f'"{mc.version_table}"'
        )
        connection.exec_driver_sql(
            f"ALTER TABLE {tbl_ref} ALTER COLUMN version_num TYPE VARCHAR({int(min_length)})"
        )


def run_migrations_offline() -> None:
    url = _get_target_url()
    is_sqlite = url.startswith("sqlite")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=is_sqlite,
        transactional_ddl=True,
        compare_type=True,
    )
    _assert_downgrade_floor_safe(connection=None)
    with context.begin_transaction():
        _ensure_version_column_capacity(connection=None)
        context.run_migrations()


def run_migrations_online() -> None:
    url = _get_target_url()
    is_sqlite = url.startswith("sqlite")
    connectable = create_engine(url, poolclass=pool.NullPool)
    if is_sqlite:
        _configure_sqlite_migration_engine(connectable)

    try:
        with connectable.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata,
                render_as_batch=is_sqlite,
                transactional_ddl=True,
                compare_type=True,
            )
            _assert_downgrade_floor_safe(connection=connection)
            with context.begin_transaction():
                _ensure_version_column_capacity(connection=connection)
                context.run_migrations()
            if is_sqlite:
                _run_sqlite_post_commit_checks(connection)
    finally:
        connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
