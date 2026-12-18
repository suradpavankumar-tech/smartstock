"""WP-05 Database Migration & Schema Governance Verification Suite."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

from app.config import normalize_database_url, resolve_migration_database_url
from app.database import Base, ensure_schema_compatibility, verify_schema_readiness
import app.models  # noqa: F401
from app.models.ai import (
    AIAgentExecution,
    AIAlert,
    AIApproval,
    AIConversation,
    AIDocument,
    AIEvaluation,
    AIMemory,
    AIMessage,
    AITask,
    AIToolExecution,
    AIWorkflow,
)


BACKEND_DIR = Path(__file__).resolve().parents[1]
ALEMBIC_VERSIONS_DIR = BACKEND_DIR / "alembic" / "versions"
V1_RECONCILE_PATH = BACKEND_DIR / "alembic" / "helpers" / "v1_reconcile.py"
EXPECTED_V1_RECONCILE_SHA256 = "3e0559ed8627b8233010b34ea0f1d19e93495d13a9b02d9fde84f8acaaa69c64"
HEAD_REVISION = "008_decimal_precision_and_refresh_tokens"
EXPECTED_ORM_TABLE_COUNT = 40


def _sqlite_url(db_path: Path) -> str:
    return "sqlite:///" + str(db_path.resolve()).replace("\\", "/")


def _run_alembic(db_url: str, *args: str, env_overrides: dict | None = None) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    env.pop("PYTEST_CURRENT_TEST", None)
    if env_overrides:
        env.update(env_overrides)
    cmd = [sys.executable, "-m", "alembic", "-x", f"db_url={db_url}", *args]
    return subprocess.run(cmd, cwd=BACKEND_DIR, env=env, capture_output=True, text=True)


def _assert_sqlite_integrity(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        integrity = conn.execute("PRAGMA integrity_check").fetchall()
    finally:
        conn.close()
    assert fk_violations == [], f"PRAGMA foreign_key_check violations: {fk_violations}"
    assert integrity == [("ok",)], f"PRAGMA integrity_check failed: {integrity}"


def _assert_37_table_orm_parity(db_path: Path) -> None:
    mig_eng = create_engine(_sqlite_url(db_path))
    orm_eng = create_engine("sqlite:///:memory:")
    try:
        Base.metadata.create_all(bind=orm_eng)
        im = inspect(mig_eng)
        io = inspect(orm_eng)

        mig_tables = sorted(t for t in im.get_table_names() if t != "alembic_version")
        orm_tables = sorted(io.get_table_names())
        assert len(orm_tables) == EXPECTED_ORM_TABLE_COUNT
        assert mig_tables == orm_tables, f"Table set diff: {set(mig_tables) ^ set(orm_tables)}"

        diffs = []
        for tbl in orm_tables:
            mc = {c["name"]: (str(c["type"]), bool(c["nullable"]), bool(c["primary_key"])) for c in im.get_columns(tbl)}
            oc = {c["name"]: (str(c["type"]), bool(c["nullable"]), bool(c["primary_key"])) for c in io.get_columns(tbl)}
            if mc != oc:
                diffs.append(f"COLS {tbl}: mig={mc} orm={oc}")

            mfk = sorted(
                (tuple(f["constrained_columns"]), f["referred_table"], tuple(f["referred_columns"]), (f.get("options") or {}).get("ondelete"))
                for f in im.get_foreign_keys(tbl)
            )
            ofk = sorted(
                (tuple(f["constrained_columns"]), f["referred_table"], tuple(f["referred_columns"]), (f.get("options") or {}).get("ondelete"))
                for f in io.get_foreign_keys(tbl)
            )
            if mfk != ofk:
                diffs.append(f"FKS {tbl}: mig={mfk} orm={ofk}")

            muq = sorted((u["name"], tuple(u["column_names"])) for u in im.get_unique_constraints(tbl))
            ouq = sorted((u["name"], tuple(u["column_names"])) for u in io.get_unique_constraints(tbl))
            if muq != ouq:
                diffs.append(f"UQS {tbl}: mig={muq} orm={ouq}")

            mix = sorted((ix["name"], tuple(ix["column_names"]), bool(ix["unique"])) for ix in im.get_indexes(tbl))
            oix = sorted((ix["name"], tuple(ix["column_names"]), bool(ix["unique"])) for ix in io.get_indexes(tbl))
            if mix != oix:
                diffs.append(f"IDXS {tbl}: mig={mix} orm={oix}")

        assert not diffs, "ORM parity mismatches:\n" + "\n".join(diffs)
    finally:
        mig_eng.dispose()
        orm_eng.dispose()


def _seed_sample_rows(db_path: Path) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute(
            "INSERT INTO businesses (id, name, tax_mode, is_active) VALUES (1, 'WP05 Mart', 'REGULAR_GST', 1)"
        )
        conn.execute(
            "INSERT INTO users (id, email, full_name, hashed_password, is_active, is_superuser) "
            "VALUES (1, 'owner@wp05.test', 'WP05 Owner', 'hashed', 1, 0)"
        )
        conn.execute(
            "INSERT INTO ai_conversations (id, business_id, user_id, title, mode, language) "
            "VALUES (1, 1, 1, 'Protected AI Session', 'QUICK_ASSIST', 'en')"
        )
        conn.commit()
    finally:
        conn.close()


def test_blank_db_upgrade_head_37_table_exact_orm_parity(tmp_path: Path) -> None:
    db_path = tmp_path / "blank_head.db"
    res = _run_alembic(_sqlite_url(db_path), "upgrade", "head")
    assert res.returncode == 0, res.stderr + res.stdout

    conn = sqlite3.connect(db_path)
    try:
        versions = conn.execute("SELECT version_num FROM alembic_version").fetchall()
    finally:
        conn.close()
    assert versions == [(HEAD_REVISION,)]
    _assert_37_table_orm_parity(db_path)
    _assert_sqlite_integrity(db_path)


def test_allowed_downgrade_to_001_ai_ultra_and_reupgrade_preserving_seeded_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "roundtrip.db"
    url = _sqlite_url(db_path)

    res = _run_alembic(url, "upgrade", "head")
    assert res.returncode == 0, res.stderr + res.stdout
    _seed_sample_rows(db_path)

    down = _run_alembic(url, "downgrade", "001_ai_ultra")
    assert down.returncode == 0, down.stderr + down.stdout

    conn = sqlite3.connect(db_path)
    try:
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchall()
        tables = sorted(
            r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version'").fetchall()
        )
        biz = conn.execute("SELECT id, name FROM businesses WHERE id=1").fetchone()
        usr = conn.execute("SELECT id, email FROM users WHERE id=1").fetchone()
        ai_conv = conn.execute("SELECT id, title FROM ai_conversations WHERE id=1").fetchone()
    finally:
        conn.close()

    assert ver == [("001_ai_ultra",)]
    assert len(tables) == 33
    assert "customer_payments" not in tables
    assert "purchase_receipt_items" not in tables
    assert "invoice_item_batch_allocations" not in tables
    assert biz == (1, "WP05 Mart")
    assert usr == (1, "owner@wp05.test")
    assert ai_conv == (1, "Protected AI Session")
    _assert_sqlite_integrity(db_path)

    reup = _run_alembic(url, "upgrade", "head")
    assert reup.returncode == 0, reup.stderr + reup.stdout
    _assert_37_table_orm_parity(db_path)
    _assert_sqlite_integrity(db_path)


def test_prohibited_downgrades_blocked_pre_execution_and_preserve_data(tmp_path: Path) -> None:
    db_path = tmp_path / "protected_floor.db"
    url = _sqlite_url(db_path)
    assert _run_alembic(url, "upgrade", "head").returncode == 0
    _seed_sample_rows(db_path)

    prohibited_from_head = [
        ("downgrade", "000_core_erp_baseline"),
        ("downgrade", "base"),
        ("downgrade", "-8"),
        ("downgrade", f"{HEAD_REVISION}:000_core_erp_baseline", "--sql"),
        ("downgrade", f"{HEAD_REVISION}:base", "--sql"),
    ]
    for args in prohibited_from_head:
        res = _run_alembic(url, *args)
        assert res.returncode != 0, f"Expected pre-execution block for {args}"
        combined = res.stdout + res.stderr
        assert "Blocked pre-execution" in combined

        conn = sqlite3.connect(db_path)
        try:
            ver = conn.execute("SELECT version_num FROM alembic_version").fetchall()
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version'").fetchall()]
            conv = conn.execute("SELECT title FROM ai_conversations WHERE id=1").fetchone()
        finally:
            conn.close()
        assert ver == [(HEAD_REVISION,)], f"Version mutated after blocked {args}: {ver}"
        assert len(tables) == EXPECTED_ORM_TABLE_COUNT, f"Tables dropped after blocked {args}: {len(tables)}"
        assert conv == ("Protected AI Session",)

    # Permitted downgrade to 001_ai_ultra succeeds, then -1/000/base must remain blocked
    assert _run_alembic(url, "downgrade", "001_ai_ultra").returncode == 0
    for args in [("downgrade", "-1"), ("downgrade", "000_core_erp_baseline"), ("downgrade", "base")]:
        res = _run_alembic(url, *args)
        assert res.returncode != 0, f"Expected block at 001 floor for {args}"
        conn = sqlite3.connect(db_path)
        try:
            ver = conn.execute("SELECT version_num FROM alembic_version").fetchall()
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name != 'alembic_version'").fetchall()]
        finally:
            conn.close()
        assert ver == [("001_ai_ultra",)]
        assert len(tables) == 33

    # Layer 2 direct fail-safe check without env.py
    for fname in ("000_core_erp_baseline.py", "001_smartstock_ai_ultra_tables.py"):
        spec = importlib.util.spec_from_file_location(f"direct_{fname}", ALEMBIC_VERSIONS_DIR / fname)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with pytest.raises(RuntimeError, match="Protected baseline revision"):
            mod.downgrade()


def test_sqlite_transactional_ddl_failure_injection_rollback(tmp_path: Path) -> None:
    """Duplicate sales_returns idempotency key fails mid-002 after table/column DDL and must roll back atomically."""
    db_path = tmp_path / "tx_rollback.db"
    url = _sqlite_url(db_path)
    assert _run_alembic(url, "upgrade", "001_ai_ultra").returncode == 0

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("INSERT INTO businesses (id, name, tax_mode) VALUES (1, 'Tx Shop', 'REGULAR_GST')")
        conn.execute(
            "INSERT INTO invoices (id, business_id, invoice_number, subtotal, discount_amount, tax_amount, "
            "cgst_amount, sgst_amount, igst_amount, total_amount, total_cost, payment_method, payment_status, status) "
            "VALUES (1, 1, 'INV-TX-1', 100, 0, 0, 0, 0, 0, 100, 60, 'CASH', 'PAID', 'COMPLETED')"
        )
        # Simulate pre-Alembic runtime idempotency_key column already present with conflicting duplicate keys
        conn.execute("ALTER TABLE sales_returns ADD COLUMN idempotency_key VARCHAR(120)")
        conn.execute(
            "INSERT INTO sales_returns (id, business_id, invoice_id, return_number, idempotency_key, refund_amount, reason) "
            "VALUES (1, 1, 1, 'RET-1', 'DUP-KEY', 50, 'Damaged'), (2, 1, 1, 'RET-2', 'DUP-KEY', 50, 'Damaged')"
        )
        conn.commit()
    finally:
        conn.close()

    res = _run_alembic(url, "upgrade", "002_wp01_fefo_batches")
    assert res.returncode != 0
    assert "uq_sales_return_idempotency" in (res.stdout + res.stderr)

    # Verify full rollback of earlier DDL inside 002 (no invoice_item_batch_allocations, no stock_movements.batch_id)
    conn = sqlite3.connect(db_path)
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        ver = conn.execute("SELECT version_num FROM alembic_version").fetchall()
        sm_cols = {r[1] for r in conn.execute("PRAGMA table_info(stock_movements)").fetchall()}
        sri_cols = {r[1] for r in conn.execute("PRAGMA table_info(sales_return_items)").fetchall()}
    finally:
        conn.close()

    assert ver == [("001_ai_ultra",)]
    assert "invoice_item_batch_allocations" not in tables
    assert "batch_id" not in sm_cols
    assert "batch_id" not in sri_cols
    _assert_sqlite_integrity(db_path)


def test_disposable_smartstock_db_copy_upgrade_preserves_data_and_real_db_untouched(tmp_path: Path) -> None:
    real_db = BACKEND_DIR / "smartstock.db"
    if not real_db.exists():
        pytest.skip("backend/smartstock.db not present in test environment")

    pre_hash = hashlib.sha256(real_db.read_bytes()).hexdigest()
    copy_db = tmp_path / "smartstock_disposable_copy.db"
    shutil.copy2(real_db, copy_db)

    src_conn = sqlite3.connect(f"file:{copy_db}?mode=ro", uri=True)
    try:
        pre_counts = {
            tbl: src_conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
            for tbl in ("businesses", "users", "products", "product_batches", "stock_movements", "invoices", "customers", "cash_shifts")
        }
        pre_null_sm = src_conn.execute("SELECT COUNT(*) FROM stock_movements WHERE batch_id IS NULL").fetchone()[0]
        pre_inv1 = src_conn.execute(
            "SELECT id, business_id, invoice_number, customer_id, payment_status, total_amount FROM invoices WHERE id=1"
        ).fetchone()
    finally:
        src_conn.close()

    res = _run_alembic(_sqlite_url(copy_db), "upgrade", "head")
    assert res.returncode == 0, res.stderr + res.stdout

    _assert_37_table_orm_parity(copy_db)
    _assert_sqlite_integrity(copy_db)

    dst_conn = sqlite3.connect(copy_db)
    try:
        assert dst_conn.execute("SELECT version_num FROM alembic_version").fetchall() == [(HEAD_REVISION,)]
        for tbl, expected_cnt in pre_counts.items():
            assert dst_conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0] == expected_cnt
        assert dst_conn.execute("SELECT COUNT(*) FROM stock_movements WHERE batch_id IS NULL").fetchone()[0] == pre_null_sm
        assert (
            dst_conn.execute("SELECT COUNT(*) FROM product_batches WHERE batch_number = 'UNBATCHED-OPENING'").fetchone()[0]
            == 0
        )
        post_inv1 = dst_conn.execute(
            "SELECT id, business_id, invoice_number, customer_id, payment_status, total_amount FROM invoices WHERE id=1"
        ).fetchone()
        assert post_inv1 == pre_inv1 == (1, 1, "INV-2026-00001", None, "DUE", 504.0)
        shift_vals = dst_conn.execute("SELECT id, cash_khata_collections FROM cash_shifts").fetchall()
        assert all(val == 0.0 for _, val in shift_vals)
        for empty_tbl in ("customer_payments", "customer_payment_allocations", "purchase_receipt_items"):
            assert dst_conn.execute(f"SELECT COUNT(*) FROM {empty_tbl}").fetchone()[0] == 0
    finally:
        dst_conn.close()

    post_hash = hashlib.sha256(real_db.read_bytes()).hexdigest()
    assert post_hash == pre_hash, "Real backend/smartstock.db was modified during disposable copy migration test!"


def test_pre_patched_runtime_compat_standalone_unique_index_reconciliation(tmp_path: Path) -> None:
    """State 4 test: DB stamped at 001_ai_ultra with ensure_schema_compatibility standalone unique indexes."""
    db_path = tmp_path / "compat_patched.db"
    url = _sqlite_url(db_path)
    assert _run_alembic(url, "upgrade", "001_ai_ultra").returncode == 0

    conn = sqlite3.connect(db_path)
    try:
        conn.execute("INSERT INTO businesses (id, name, tax_mode) VALUES (1, 'Compat Biz', 'REGULAR_GST')")
        conn.execute("ALTER TABLE stock_movements ADD COLUMN batch_id INTEGER REFERENCES product_batches(id) ON DELETE SET NULL")
        conn.execute("ALTER TABLE sales_return_items ADD COLUMN batch_id INTEGER REFERENCES product_batches(id) ON DELETE SET NULL")
        conn.execute("ALTER TABLE sales_returns ADD COLUMN idempotency_key VARCHAR(120)")
        conn.execute(
            "CREATE UNIQUE INDEX uq_sales_return_idempotency ON sales_returns (business_id, idempotency_key)"
        )
        conn.execute("ALTER TABLE purchase_receipts ADD COLUMN business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE")
        conn.execute("ALTER TABLE purchase_receipts ADD COLUMN idempotency_key VARCHAR(120)")
        conn.execute(
            "CREATE UNIQUE INDEX uq_purchase_receipt_idempotency ON purchase_receipts (business_id, idempotency_key)"
        )
        conn.execute(
            "CREATE UNIQUE INDEX uq_po_receipt_number ON purchase_receipts (purchase_order_id, receipt_number)"
        )
        conn.execute("ALTER TABLE cash_shifts ADD COLUMN cash_khata_collections FLOAT NOT NULL DEFAULT 0.0")
        conn.commit()
    finally:
        conn.close()

    res = _run_alembic(url, "upgrade", "head")
    assert res.returncode == 0, res.stderr + res.stdout
    _assert_37_table_orm_parity(db_path)
    _assert_sqlite_integrity(db_path)


def test_wp03_contract_and_immutable_helper_hash_and_url_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    actual_sha = hashlib.sha256(
        V1_RECONCILE_PATH.read_bytes().replace(b"\r\n", b"\n")
    ).hexdigest()
    assert actual_sha == EXPECTED_V1_RECONCILE_SHA256, (
        "v1_reconcile.py was modified after frozen WP-05 release! Create v2_reconcile.py instead."
    )

    spec = importlib.util.spec_from_file_location("rev_001", ALEMBIC_VERSIONS_DIR / "001_smartstock_ai_ultra_tables.py")
    assert spec is not None and spec.loader is not None
    rev_001 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rev_001)
    expected_ai_tables = {
        AIConversation.__table__.name,
        AIMessage.__table__.name,
        AITask.__table__.name,
        AIAgentExecution.__table__.name,
        AIToolExecution.__table__.name,
        AIApproval.__table__.name,
        AIMemory.__table__.name,
        AIWorkflow.__table__.name,
        AIAlert.__table__.name,
        AIDocument.__table__.name,
        AIEvaluation.__table__.name,
    }
    assert {t.name for t in rev_001.AI_TABLES} == expected_ai_tables
    assert "uq_ai_approval_idempotency" in {
        c.name for c in AIApproval.__table__.constraints if getattr(c, "name", None)
    }

    assert normalize_database_url("postgres://u:p%40ss@h:5432/db") == "postgresql+psycopg://u:p%40ss@h:5432/db"
    assert normalize_database_url("postgresql://u:p@h:5432/db") == "postgresql+psycopg://u:p@h:5432/db"

    monkeypatch.setenv("DATABASE_URL", "postgresql://pooled/db")
    monkeypatch.setenv("POSTGRES_URL_NON_POOLING", "postgresql://unpooled_pg/db")
    assert resolve_migration_database_url() == "postgresql+psycopg://unpooled_pg/db"
    monkeypatch.setenv("DATABASE_URL_UNPOOLED", "postgres://unpooled_neon/db")
    assert resolve_migration_database_url() == "postgresql+psycopg://unpooled_neon/db"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", "sqlite:///./explicit_mig.db")
    assert resolve_migration_database_url() == "sqlite:///./explicit_mig.db"


def test_production_and_staging_startup_governance_fails_without_ddl(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    blank_db = tmp_path / "prod_blank.db"
    stale_db = tmp_path / "prod_stale.db"
    assert _run_alembic(_sqlite_url(stale_db), "upgrade", "001_ai_ultra").returncode == 0

    for env_name, db_target, expected_tables in (
        ("production", blank_db, []),
        ("staging", stale_db, "keep_34"),
    ):
        script = (
            "from fastapi.testclient import TestClient\n"
            "from app.main import app\n"
            "with TestClient(app):\n"
            "    pass\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", script],
            cwd=BACKEND_DIR,
            env={
                **os.environ,
                "ENVIRONMENT": env_name,
                "DATABASE_URL": _sqlite_url(db_target),
            },
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0, f"{env_name} should reject unmigrated/stale DB"
        conn = sqlite3.connect(db_target)
        try:
            tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
        finally:
            conn.close()
        if expected_tables == []:
            assert tables == [], f"{env_name} silently created tables on blank DB: {tables}"
        else:
            assert len(tables) == 34
            assert "customer_payments" not in tables

    # Direct call to ensure_schema_compatibility must refuse production/staging
    monkeypatch.setenv("ENVIRONMENT", "production")
    with pytest.raises(RuntimeError, match="prohibited"):
        ensure_schema_compatibility()
    monkeypatch.setenv("ENVIRONMENT", "staging")
    with pytest.raises(RuntimeError, match="prohibited"):
        ensure_schema_compatibility()

    # Upgraded DB passes verify_schema_readiness and serves /health in production
    assert _run_alembic(_sqlite_url(stale_db), "upgrade", "head").returncode == 0
    eng = create_engine(_sqlite_url(stale_db))
    try:
        readiness = verify_schema_readiness(bind_engine=eng)
        assert readiness == {"status": "ready", "alembic_revision": HEAD_REVISION, "table_count": EXPECTED_ORM_TABLE_COUNT}
    finally:
        eng.dispose()

    ok_script = (
        "from fastapi.testclient import TestClient\n"
        "from app.main import app\n"
        "with TestClient(app) as tc:\n"
        "    r = tc.get('/health')\n"
        "    assert r.status_code == 200, r.text\n"
    )
    ok_proc = subprocess.run(
        [sys.executable, "-c", ok_script],
        cwd=BACKEND_DIR,
        env={
            **os.environ,
            "ENVIRONMENT": "production",
            "SECRET_KEY": "wp05-test-strong-random-jwt-secret-key-at-least-32-chars",
            "DATABASE_URL": _sqlite_url(stale_db),
        },
        capture_output=True,
        text=True,
    )
    assert ok_proc.returncode == 0, ok_proc.stderr + ok_proc.stdout
