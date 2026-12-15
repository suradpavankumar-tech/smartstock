"""Frozen WP-05 v1 idempotent schema reconciliation helpers.

IMMUTABILITY POLICY:
This file is contract-locked by SHA-256 verification in WP-05 tests once finalized.
Released revisions import it via importlib by exact file path to avoid shadowing
with the installed `alembic` PyPI package. Do not modify after release; create
`v2_reconcile.py` if future schema primitives are ever needed.
"""
from __future__ import annotations

from typing import Callable, Iterable, Sequence, Tuple
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


V1_NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def dialect_name(bind) -> str:
    return getattr(getattr(bind, "dialect", None), "name", "") or ""


def is_sqlite_bind(bind) -> bool:
    return dialect_name(bind) == "sqlite"


def pg_enum(values: Sequence[str], enum_name: str):
    """Return a SQLAlchemy Enum compatible with pre-created PostgreSQL native ENUMs and SQLite."""
    return sa.Enum(*values, name=enum_name).with_variant(
        postgresql.ENUM(*values, name=enum_name, create_type=False),
        "postgresql",
    )


def ensure_pg_enum(bind, enum_name: str, values: Sequence[str]) -> None:
    """Create PostgreSQL native ENUM type idempotently when running against PostgreSQL."""
    if dialect_name(bind) != "postgresql":
        return
    exists = bind.execute(
        sa.text("SELECT 1 FROM pg_type WHERE typname = :name"),
        {"name": enum_name},
    ).scalar()
    if not exists:
        postgresql.ENUM(*values, name=enum_name).create(bind, checkfirst=True)


def fresh_inspector(op):
    return sa.inspect(op.get_bind())


def column_map(inspector, table_name: str) -> dict[str, dict]:
    return {col["name"]: col for col in inspector.get_columns(table_name)}


def find_fk(
    inspector,
    table_name: str,
    cols: Sequence[str],
    referred_table: str,
    referred_cols: Sequence[str] = ("id",),
) -> dict | None:
    target_cols = tuple(cols)
    target_ref_cols = tuple(referred_cols)
    for fk in inspector.get_foreign_keys(table_name):
        if (
            tuple(fk.get("constrained_columns") or ()) == target_cols
            and fk.get("referred_table") == referred_table
            and tuple(fk.get("referred_columns") or ()) == target_ref_cols
        ):
            return fk
    return None


def sqlite_pragma_fk_ondelete(bind, table_name: str, col_name: str, referred_table: str) -> str | None:
    """Return PRAGMA foreign_key_list on_delete rule for SQLite inline or table-level FKs."""
    if not is_sqlite_bind(bind):
        return None
    rows = bind.exec_driver_sql(f'PRAGMA foreign_key_list("{table_name}")').fetchall()
    for row in rows:
        # (id, seq, table, from, to, on_update, on_delete, match)
        if row[2] == referred_table and row[3] == col_name:
            return (row[6] or "").upper()
    return None


def find_unique_constraint(
    inspector,
    table_name: str,
    uq_name: str,
    cols: Sequence[str],
) -> dict | None:
    target_cols = tuple(cols)
    for uc in inspector.get_unique_constraints(table_name):
        if uc.get("name") == uq_name or tuple(uc.get("column_names") or ()) == target_cols:
            return uc
    return None


def find_standalone_unique_index(
    inspector,
    table_name: str,
    cols: Sequence[str],
    preferred_name: str | None = None,
) -> list[str]:
    target_cols = tuple(cols)
    matches: list[str] = []
    for ix in inspector.get_indexes(table_name):
        if not ix.get("unique"):
            continue
        ix_name = ix.get("name")
        if not ix_name:
            continue
        if ix_name == preferred_name or tuple(ix.get("column_names") or ()) == target_cols:
            matches.append(ix_name)
    return matches


def assert_no_duplicate_keys(
    bind,
    table_name: str,
    cols: Sequence[str],
    constraint_label: str,
    ignore_nulls: bool = True,
) -> None:
    """Fail loudly with diagnostics before creating a unique constraint if conflicting data exists."""
    quoted_cols = ", ".join(f'"{c}"' for c in cols)
    where_clause = ""
    if ignore_nulls:
        where_clause = "WHERE " + " AND ".join(f'"{c}" IS NOT NULL' for c in cols)
    sql = (
        f'SELECT {quoted_cols}, COUNT(*) AS dup_cnt '
        f'FROM "{table_name}" {where_clause} '
        f'GROUP BY {quoted_cols} HAVING COUNT(*) > 1 LIMIT 5'
    )
    rows = bind.exec_driver_sql(sql).fetchall()
    if rows:
        raise RuntimeError(
            f"Cannot apply unique constraint '{constraint_label}' on '{table_name}' ({', '.join(cols)}): "
            f"found conflicting duplicate rows: {rows!r}. Resolve duplicates manually before migrating."
        )


def ensure_table(
    op,
    table_name: str,
    create_fn: Callable[[], None],
    indexes: Sequence[Tuple[str, Sequence[str], bool]] = (),
) -> bool:
    """Create a table if absent and ensure all listed indexes exist. Returns True if table was created."""
    inspector = fresh_inspector(op)
    created = False
    if not inspector.has_table(table_name):
        create_fn()
        created = True
    for idx_name, cols, unique in indexes:
        ensure_index(op, table_name, idx_name, cols, unique=unique)
    return created


def ensure_index(
    op,
    table_name: str,
    index_name: str,
    cols: Sequence[str],
    unique: bool = False,
) -> bool:
    """Create index idempotently if absent by name (or matching unique signature)."""
    inspector = fresh_inspector(op)
    if not inspector.has_table(table_name):
        return False
    existing_names = {ix.get("name") for ix in inspector.get_indexes(table_name)}
    if index_name in existing_names:
        return False
    op.create_index(index_name, table_name, list(cols), unique=unique)
    return True


def reconcile_table_additions(
    op,
    table_name: str,
    columns: Sequence[Callable[[], sa.Column]] = (),
    fks: Sequence[dict] = (),
    uqs: Sequence[dict] = (),
    indexes: Sequence[Tuple[str, Sequence[str], bool]] = (),
    pre_uq_conflict_ignore_nulls: bool = True,
) -> None:
    """Idempotently ensure columns, foreign keys, named unique constraints, and indexes exist.

    Each FK dict: {"name": str, "cols": list[str], "ref_table": str, "ref_cols": list[str], "ondelete": str | None}
    Each UQ dict: {"name": str, "cols": list[str]}
    """
    bind = op.get_bind()
    inspector = fresh_inspector(op)
    if not inspector.has_table(table_name):
        raise RuntimeError(f"Expected table '{table_name}' to exist before column reconciliation.")

    existing_cols = column_map(inspector, table_name)
    cols_to_add = []
    for col_factory in columns:
        col = col_factory()
        if col.name not in existing_cols:
            cols_to_add.append(col)

    fks_to_drop: list[str] = []
    fks_to_add: list[dict] = []
    for fk_spec in fks:
        matched = find_fk(
            inspector,
            table_name,
            fk_spec["cols"],
            fk_spec["ref_table"],
            fk_spec.get("ref_cols", ["id"]),
        )
        req_ondelete = fk_spec.get("ondelete")
        if matched is None:
            fks_to_add.append(fk_spec)
        elif req_ondelete:
            reflected_ondelete = (matched.get("options") or {}).get("ondelete")
            if (reflected_ondelete or "").upper() != req_ondelete.upper():
                drop_name = matched.get("name") or (
                    f"fk_{table_name}_{fk_spec['cols'][0]}_{fk_spec['ref_table']}"
                )
                fks_to_drop.append(drop_name)
                fks_to_add.append(fk_spec)

    # Handle State 4: pre-flight conflict check + drop standalone unique indexes before named UQ
    uqs_to_add: list[dict] = []
    standalone_idxs_to_drop: list[str] = []
    for uq_spec in uqs:
        matched_uq = find_unique_constraint(inspector, table_name, uq_spec["name"], uq_spec["cols"])
        if matched_uq is None:
            # Verify no duplicates only if columns already exist or will be checked cleanly
            if all(c in existing_cols for c in uq_spec["cols"]):
                assert_no_duplicate_keys(
                    bind,
                    table_name,
                    uq_spec["cols"],
                    uq_spec["name"],
                    ignore_nulls=pre_uq_conflict_ignore_nulls,
                )
            standalone = find_standalone_unique_index(
                inspector,
                table_name,
                uq_spec["cols"],
                preferred_name=uq_spec["name"],
            )
            standalone_idxs_to_drop.extend(standalone)
            uqs_to_add.append(uq_spec)

    for ix_name in dict.fromkeys(standalone_idxs_to_drop):
        op.drop_index(ix_name, table_name=table_name)

    if is_sqlite_bind(bind):
        if cols_to_add or fks_to_drop or fks_to_add or uqs_to_add:
            recreate_mode = "always" if (fks_to_drop or fks_to_add or uqs_to_add) else "auto"
            with op.batch_alter_table(
                table_name,
                naming_convention=V1_NAMING_CONVENTION,
                recreate=recreate_mode,
            ) as batch_op:
                for col in cols_to_add:
                    batch_op.add_column(col)
                for fk_name in dict.fromkeys(fks_to_drop):
                    batch_op.drop_constraint(fk_name, type_="foreignkey")
                for fk_spec in fks_to_add:
                    batch_op.create_foreign_key(
                        fk_spec["name"],
                        fk_spec["ref_table"],
                        list(fk_spec["cols"]),
                        list(fk_spec.get("ref_cols", ["id"])),
                        ondelete=fk_spec.get("ondelete"),
                    )
                for uq_spec in uqs_to_add:
                    batch_op.create_unique_constraint(uq_spec["name"], list(uq_spec["cols"]))
    else:
        for col in cols_to_add:
            op.add_column(table_name, col)
        for fk_name in dict.fromkeys(fks_to_drop):
            op.drop_constraint(fk_name, table_name, type_="foreignkey")
        for fk_spec in fks_to_add:
            op.create_foreign_key(
                fk_spec["name"],
                table_name,
                fk_spec["ref_table"],
                list(fk_spec["cols"]),
                list(fk_spec.get("ref_cols", ["id"])),
                ondelete=fk_spec.get("ondelete"),
            )
        for uq_spec in uqs_to_add:
            op.create_unique_constraint(uq_spec["name"], table_name, list(uq_spec["cols"]))

    for idx_name, cols, unique in indexes:
        ensure_index(op, table_name, idx_name, cols, unique=unique)


def ensure_column_nullable_state(
    op,
    table_name: str,
    col_name: str,
    existing_type: sa.types.TypeEngine,
    target_nullable: bool,
    server_default=None,
) -> bool:
    """Reconcile column nullability safely if a legacy DB drifted from ORM nullability."""
    bind = op.get_bind()
    inspector = fresh_inspector(op)
    cols = column_map(inspector, table_name)
    col_info = cols.get(col_name)
    if col_info is None:
        raise RuntimeError(f"Column '{table_name}.{col_name}' is missing during nullability check.")
    if bool(col_info.get("nullable")) == bool(target_nullable):
        return False

    if not target_nullable:
        null_count = bind.exec_driver_sql(
            f'SELECT COUNT(*) FROM "{table_name}" WHERE "{col_name}" IS NULL'
        ).scalar()
        if null_count and int(null_count) > 0:
            raise RuntimeError(
                f"Cannot set '{table_name}.{col_name}' NOT NULL: found {null_count} NULL rows. "
                "Reconcile missing values explicitly before migration."
            )

    if is_sqlite_bind(bind):
        with op.batch_alter_table(
            table_name,
            naming_convention=V1_NAMING_CONVENTION,
            recreate="always",
        ) as batch_op:
            batch_op.alter_column(
                col_name,
                existing_type=existing_type,
                nullable=target_nullable,
                existing_server_default=server_default,
            )
    else:
        op.alter_column(
            table_name,
            col_name,
            existing_type=existing_type,
            nullable=target_nullable,
            existing_server_default=server_default,
        )
    return True
