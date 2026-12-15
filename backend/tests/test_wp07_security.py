"""WP-07 P0 Security Remediation Verification Suite (P0-01, P0-02, P0-03)."""
from __future__ import annotations

import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.config import (
    _build_cors_origins,
    _parse_cors_origins,
    validate_runtime_security,
)
from app.models.business import Business, BusinessMembership, RoleEnum, StaffInvitation
from app.models.customer import Customer
from app.models.invoice import Invoice, InvoiceItem, InvoiceStatusEnum, PaymentMethodEnum
from app.models.product import Product
from app.models.user import User
from app.schemas.invoice import InvoiceCreate, InvoiceItemCreate
from app.services.analytics_service import export_gstr1_csv_string, get_gstr1_report
from app.services.auth_service import create_access_token, decode_access_token
from app.services.billing_service import create_sale_invoice

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent


def _register_store(client: TestClient, email: str, shop_name: str, phone: str | None = None) -> dict:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "OwnerStrongPassword!1",
            "full_name": f"Owner of {shop_name}",
            "phone": phone,
            "business_name": shop_name,
            "city": "Haveri",
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_p0_01_shop_a_cannot_attach_enumerate_or_hijack_shop_b_user(client: TestClient, db_session) -> None:
    shop_a = _register_store(client, "wp07_owner_a@smartstock.in", "WP07 Shop A", phone="9111100001")
    shop_b = _register_store(client, "wp07_owner_b@smartstock.in", "WP07 Shop B", phone="9111100002")
    h_a = {"Authorization": f"Bearer {shop_a['access_token']}"}
    h_b = {"Authorization": f"Bearer {shop_b['access_token']}"}

    bob_before = db_session.query(User).filter(User.email == "wp07_owner_b@smartstock.in").first()
    assert bob_before is not None
    bob_hash_before = bob_before.hashed_password
    bob_phone_before = bob_before.phone
    assert bob_before.origin_business_id is None

    # 1. Cannot invite someone as OWNER directly
    bad_role = client.post(
        "/api/v1/businesses/staff",
        headers=h_a,
        json={"email": "wp07_owner_b@smartstock.in", "full_name": "Bob", "role": "OWNER"},
    )
    assert bad_role.status_code == 400

    # 2. Shop A sends invite to Bob's email + tries probing phone registered to Shop B
    inv_resp = client.post(
        "/api/v1/businesses/staff",
        headers=h_a,
        json={
            "email": "wp07_owner_b@smartstock.in",
            "full_name": "Hijacked Name",
            "phone": "9111100002",
            "role": "CASHIER",
        },
    )
    assert inv_resp.status_code == 201, inv_resp.text
    inv_payload = inv_resp.json()
    assert inv_payload["status"] == "PENDING"
    assert inv_payload["invite_token"]

    # Confirm NO silent membership attachment & NO mutation of Bob's phone/name/password
    db_session.expire_all()
    bob_mid = db_session.query(User).filter(User.email == "wp07_owner_b@smartstock.in").first()
    assert bob_mid.hashed_password == bob_hash_before
    assert bob_mid.phone == bob_phone_before
    assert bob_mid.full_name == "Owner of WP07 Shop B"
    assert db_session.query(BusinessMembership).filter(BusinessMembership.user_id == bob_mid.id).count() == 1
    assert all(m["user_id"] != bob_mid.id for m in client.get("/api/v1/businesses/staff", headers=h_a).json())

    # 3. Preview does not disclose cross-tenant account existence
    prev_resp = client.get(f"/api/v1/auth/invitations/preview?token={inv_payload['invite_token']}")
    assert prev_resp.status_code == 200, prev_resp.text
    assert "account_exists" not in prev_resp.json()

    # 4. Attacker cannot unauthenticated-accept existing user's invite and overwrite password
    anon_accept = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": inv_payload["invite_token"], "full_name": "Attacker", "password": "AttackerPassword123!"},
    )
    assert anon_accept.status_code == 409

    # 5. Another unrelated user logged in cannot accept Bob's invitation
    unrelated_accept = client.post(
        "/api/v1/auth/invitations/accept",
        headers=h_a,
        json={"token": inv_payload["invite_token"]},
    )
    assert unrelated_accept.status_code == 403

    # 6. Shop B owner still works normally and Shop A cannot access Shop B via X-Business-ID or switch
    assert client.get("/api/v1/businesses/profile", headers=h_b).json()["id"] == shop_b["business_id"]
    assert (
        client.get(
            "/api/v1/businesses/profile",
            headers={"Authorization": f"Bearer {shop_a['access_token']}", "X-Business-ID": str(shop_b["business_id"])},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/auth/switch-business",
            headers=h_a,
            json={"business_id": shop_b["business_id"]},
        ).status_code
        == 403
    )


def test_p0_01_multi_business_password_reset_blocked_and_token_revoked(client: TestClient, db_session) -> None:
    shop_a = _register_store(client, "wp07_multi_a@smartstock.in", "WP07 Multi A")
    shop_b = _register_store(client, "wp07_multi_b@smartstock.in", "WP07 Multi B")
    h_a = {"Authorization": f"Bearer {shop_a['access_token']}"}
    h_b = {"Authorization": f"Bearer {shop_b['access_token']}"}

    # Shop A invites Bob; Bob consciously signs in as Bob and accepts
    inv_bob = client.post(
        "/api/v1/businesses/staff",
        headers=h_a,
        json={"email": "wp07_multi_b@smartstock.in", "full_name": "Bob Helper", "role": "CASHIER"},
    )
    assert inv_bob.status_code == 201
    bob_tok_before = shop_b["access_token"]
    acc_bob = client.post(
        "/api/v1/auth/invitations/accept",
        headers=h_b,
        json={"token": inv_bob.json()["invite_token"]},
    )
    assert acc_bob.status_code == 200, acc_bob.text

    staff_a = client.get("/api/v1/businesses/staff", headers=h_a).json()
    bob_mem_in_a = next(m for m in staff_a if m["email"] == "wp07_multi_b@smartstock.in")

    # Even though Bob is CASHIER in Shop A, Shop A CANNOT reset Bob's global password
    reset_blocked = client.post(
        f"/api/v1/businesses/staff/{bob_mem_in_a['id']}/reset-password",
        headers=h_a,
        json={"new_password": "TakeoverPassword999!"},
    )
    assert reset_blocked.status_code == 403

    # Bob's Shop B login & existing Shop B token keep working untouched
    assert client.get("/api/v1/businesses/profile", headers={"Authorization": f"Bearer {bob_tok_before}"}).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/login",
            json={"email": "wp07_multi_b@smartstock.in", "password": "OwnerStrongPassword!1"},
        ).status_code
        == 200
    )

    # Now test store-originated single-tenant cashier lifecycle & token revocation
    inv_c = client.post(
        "/api/v1/businesses/staff",
        headers=h_a,
        json={"email": "wp07_staff_a@smartstock.in", "full_name": "Local Cashier", "role": "CASHIER"},
    )
    assert inv_c.status_code == 201
    acc_c = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": inv_c.json()["invite_token"], "full_name": "Local Cashier", "password": "InitialStaffPass!1"},
    )
    assert acc_c.status_code == 200, acc_c.text
    cashier_token_1 = acc_c.json()["access_token"]
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cashier_token_1}"}).status_code == 200

    cashier_m = next(s for s in client.get("/api/v1/businesses/staff", headers=h_a).json() if s["email"] == "wp07_staff_a@smartstock.in")

    # Weak reset (< 8 chars) rejected
    assert (
        client.post(
            f"/api/v1/businesses/staff/{cashier_m['id']}/reset-password",
            headers=h_a,
            json={"new_password": "1234"},
        ).status_code
        in (400, 422)
    )

    # Valid reset by owner succeeds AND revokes cashier_token_1 immediately
    ok_reset = client.post(
        f"/api/v1/businesses/staff/{cashier_m['id']}/reset-password",
        headers=h_a,
        json={"new_password": "ResetStaffPass!2"},
    )
    assert ok_reset.status_code == 200, ok_reset.text
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cashier_token_1}"}).status_code == 401
    assert (
        client.post("/api/v1/auth/login", json={"email": "wp07_staff_a@smartstock.in", "password": "InitialStaffPass!1"}).status_code
        == 401
    )

    login_new = client.post("/api/v1/auth/login", json={"email": "wp07_staff_a@smartstock.in", "password": "ResetStaffPass!2"})
    assert login_new.status_code == 200
    cashier_token_2 = login_new.json()["access_token"]

    # Self-service change-password also increments token_version and invalidates cashier_token_2
    chg_resp = client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {cashier_token_2}"},
        json={"current_password": "ResetStaffPass!2", "new_password": "SelfChangedPass!3"},
    )
    assert chg_resp.status_code == 200, chg_resp.text
    cashier_token_3 = chg_resp.json()["access_token"]
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cashier_token_2}"}).status_code == 401
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {cashier_token_3}"}).status_code == 200

    # Legacy token lacking 'tv' claim fails closed (401); non-numeric X-Business-ID returns 400
    no_tv_tok = create_access_token({"sub": str(shop_a["user_id"]), "business_id": shop_a["business_id"], "role": "OWNER"})
    assert client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {no_tv_tok}"}).status_code == 401
    assert (
        client.get("/api/v1/businesses/profile", headers={**h_a, "X-Business-ID": "not-an-id"}).status_code == 400
    )

    # Expired or revoked invite token rejected
    inv_exp = client.post(
        "/api/v1/businesses/staff",
        headers=h_a,
        json={"email": "revoked_user@smartstock.in", "full_name": "Revoked Staff", "role": "CASHIER"},
    )
    assert inv_exp.status_code == 201
    inv_id = inv_exp.json()["id"]
    inv_tok = inv_exp.json()["invite_token"]
    assert client.delete(f"/api/v1/businesses/staff/invitations/{inv_id}", headers=h_a).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/invitations/accept",
            json={"token": inv_tok, "password": "ValidPassword123!"},
        ).status_code
        == 400
    )


def test_p0_02_rejects_foreign_customer_on_invoice_and_sync_and_blocks_gstr1_leakage(
    client: TestClient, db_session
) -> None:
    shop_a = _register_store(client, "wp07_cust_a@smartstock.in", "WP07 Cust Shop A")
    shop_b = _register_store(client, "wp07_cust_b@smartstock.in", "WP07 Cust Shop B")
    h_a = {"Authorization": f"Bearer {shop_a['access_token']}"}
    h_b = {"Authorization": f"Bearer {shop_b['access_token']}"}

    prod_a = client.post(
        "/api/v1/products/",
        headers=h_a,
        json={"name": "A Sugar 1kg", "purchase_cost": 40.0, "selling_price": 50.0, "tax_rate_percent": 5.0, "initial_stock": 20.0},
    ).json()

    cust_b = client.post(
        "/api/v1/customers/",
        headers=h_b,
        json={
            "name": "Shop B Confidential Dealer",
            "phone": "9888811111",
            "gstin": "29SHOPBSECRET1Z5",
        },
    ).json()

    # 1. API: Shop A cannot bill Shop B's customer (CASH or CREDIT)
    for pay_mode in ("CASH", "CREDIT"):
        bad_inv = client.post(
            "/api/v1/invoices/",
            headers=h_a,
            json={
                "customer_id": cust_b["id"],
                "payment_method": pay_mode,
                "items": [{"product_id": prod_a["id"], "quantity": 1.0, "unit_price": 50.0}],
            },
        )
        assert bad_inv.status_code == 404, bad_inv.text

    # Zero/negative customer_id rejected cleanly
    assert (
        client.post(
            "/api/v1/invoices/",
            headers=h_a,
            json={"customer_id": 0, "payment_method": "CASH", "items": [{"product_id": prod_a["id"], "quantity": 1.0, "unit_price": 50.0}]},
        ).status_code
        == 400
    )

    # Stock unchanged & 0 invoices created
    assert client.get(f"/api/v1/products/{prod_a['id']}", headers=h_a).json()["current_stock"] == 20.0

    # 2. Direct DB service call rejects foreign customer_id
    with pytest.raises(HTTPException) as exc_info:
        create_sale_invoice(
            db=db_session,
            business_id=shop_a["business_id"],
            user_id=shop_a["user_id"],
            data=InvoiceCreate(
                customer_id=cust_b["id"],
                payment_method=PaymentMethodEnum.CASH,
                items=[InvoiceItemCreate(product_id=prod_a["id"], quantity=1.0, unit_price=50.0)],
            ),
        )
    assert exc_info.value.status_code == 404

    # 3. Offline sync push isolates poisoned foreign customer item without corrupting valid items
    sync_resp = client.post(
        "/api/v1/sync/push",
        headers=h_a,
        json={
            "items": [
                {
                    "client_uuid": "offline-bad-foreign-cust-1",
                    "action_type": "CREATE_INVOICE",
                    "payload": {
                        "customer_id": cust_b["id"],
                        "payment_method": "CASH",
                        "items": [{"product_id": prod_a["id"], "quantity": 1.0, "unit_price": 50.0}],
                    },
                    "created_at_client": datetime.utcnow().isoformat(),
                },
                {
                    "client_uuid": "offline-good-walkin-2",
                    "action_type": "CREATE_INVOICE",
                    "payload": {
                        "payment_method": "CASH",
                        "items": [{"product_id": prod_a["id"], "quantity": 2.0, "unit_price": 50.0}],
                    },
                    "created_at_client": datetime.utcnow().isoformat(),
                },
            ]
        },
    )
    assert sync_resp.status_code == 200, sync_resp.text
    sync_data = sync_resp.json()
    assert sync_data["failed_count"] == 1
    assert sync_data["processed_count"] == 1
    assert sync_data["results"][0]["status"] == "FAILED"
    assert "404" in sync_data["results"][0]["message"]
    assert sync_data["results"][1]["status"] == "PROCESSED"

    # 4. DB-level negative defense-in-depth test for GSTR-1:
    # Even if a corrupted historical row exists in Invoice pointing to Shop B's customer_id,
    # get_gstr1_report + API JSON + CSV export MUST NEVER query or leak Shop B's customer data.
    poisoned_inv = Invoice(
        business_id=shop_a["business_id"],
        invoice_number="INV-POISON-001",
        customer_id=cust_b["id"],
        customer_name=None,
        created_by_user_id=shop_a["user_id"],
        subtotal=100.0,
        discount_amount=0.0,
        tax_amount=5.0,
        cgst_amount=2.5,
        sgst_amount=2.5,
        igst_amount=0.0,
        total_amount=105.0,
        total_cost=80.0,
        paid_amount=105.0,
        credit_amount=0.0,
        payment_method=PaymentMethodEnum.CASH,
        payment_status="PAID",
        status=InvoiceStatusEnum.COMPLETED,
    )
    db_session.add(poisoned_inv)
    db_session.flush()
    db_session.add(
        InvoiceItem(
            invoice_id=poisoned_inv.id,
            product_id=prod_a["id"],
            product_name="A Sugar 1kg",
            unit="kg",
            quantity=2.0,
            unit_price=50.0,
            unit_cost=40.0,
            discount_amount=0.0,
            tax_rate_percent=5.0,
            tax_amount=5.0,
            total_amount=105.0,
            total_cost=80.0,
        )
    )
    db_session.commit()

    report_direct = get_gstr1_report(db_session, shop_a["business_id"])
    assert "Shop B Confidential Dealer" not in str(report_direct.model_dump())
    assert "29SHOPBSECRET1Z5" not in str(report_direct.model_dump())

    api_gstr1 = client.get("/api/v1/analytics/gstr1-report", headers=h_a)
    assert api_gstr1.status_code == 200, api_gstr1.text
    assert "Shop B Confidential Dealer" not in api_gstr1.text
    assert "29SHOPBSECRET1Z5" not in api_gstr1.text

    csv_resp = client.get("/api/v1/analytics/gstr1-export/csv", headers=h_a)
    assert csv_resp.status_code == 200
    assert "Shop B Confidential Dealer" not in csv_resp.text
    assert "29SHOPBSECRET1Z5" not in csv_resp.text


def test_p0_03_production_and_staging_reject_missing_default_and_short_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    bad_secrets = [
        None,
        "",
        "short-key",
        "smartstock-in-haveri-karnataka-secure-jwt-secret-key-2026",
        "smartstock-production-jwt-secret-key-change-in-prod-2026",
        "replace-with-a-secure-random-secret-key-in-production",
    ]
    env_modes = [
        {"ENVIRONMENT": "production"},
        {"ENVIRONMENT": "staging"},
        {"VERCEL_ENV": "production"},
        {"VERCEL_ENV": "preview"},
    ]

    for mode_vars in env_modes:
        for secret in bad_secrets:
            sub_env = os.environ.copy()
            for k in ("ENVIRONMENT", "VERCEL_ENV", "SECRET_KEY"):
                sub_env.pop(k, None)
            sub_env.update(mode_vars)
            if secret is not None:
                sub_env["SECRET_KEY"] = secret

            proc = subprocess.run(
                [sys.executable, "-c", "from app.main import app"],
                cwd=BACKEND_DIR,
                env=sub_env,
                capture_output=True,
                text=True,
            )
            assert proc.returncode != 0, f"Should fail for {mode_vars} with secret case"
            combined = proc.stdout + proc.stderr
            if secret and len(secret) > 3:
                assert secret not in combined, "Secret material leaked into startup error output!"

    # In-process JWT helpers also fail closed when ENVIRONMENT=production and SECRET_KEY unset
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.delenv("SECRET_KEY", raising=False)
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_access_token({"sub": "1", "tv": 1})
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        decode_access_token("eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.e30.invalid")


def test_p0_03_cors_parsing_localhost_exclusion_and_docker_compose_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Production & staging omit localhost defaults cleanly
    monkeypatch.delenv("CORS_ORIGINS", raising=False)
    monkeypatch.delenv("VERCEL_URL", raising=False)
    monkeypatch.delenv("VERCEL_BRANCH_URL", raising=False)
    monkeypatch.delenv("VERCEL_PROJECT_PRODUCTION_URL", raising=False)

    assert _build_cors_origins("production") == []
    assert _build_cors_origins("staging") == []
    assert "http://localhost:5173" in _build_cors_origins("development")

    # 2. Both CSV and JSON arrays parse accurately without bracket artifacts
    assert _parse_cors_origins('["https://smartstock-ps.vercel.app", "https://app.example.com/"]') == [
        "https://smartstock-ps.vercel.app",
        "https://app.example.com",
    ]
    assert _parse_cors_origins("https://smartstock-ps.vercel.app, https://admin.example.com/") == [
        "https://smartstock-ps.vercel.app",
        "https://admin.example.com",
    ]

    # Wildcard '*' rejected in production with credentials
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "a-very-strong-production-secret-key-at-least-32-chars")
    monkeypatch.setenv("CORS_ORIGINS", '["*"]')
    with pytest.raises(RuntimeError, match="Wildcard"):
        validate_runtime_security(check_cors=True)

    # 3. Verify docker-compose.yml and Dockerfile match canonical config.py variables
    compose_text = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "JWT_SECRET_KEY" not in compose_text
    assert "JWT_ALGORITHM" not in compose_text
    assert "smartstock-production-jwt-secret-key" not in compose_text
    assert "ENVIRONMENT=${ENVIRONMENT:-production}" in compose_text
    assert "SECRET_KEY=${SECRET_KEY:?" in compose_text
    assert "ALGORITHM=${ALGORITHM:-HS256}" in compose_text
    assert "ACCESS_TOKEN_EXPIRE_MINUTES=${ACCESS_TOKEN_EXPIRE_MINUTES:-1440}" in compose_text
    assert "CORS_ORIGINS=${CORS_ORIGINS:-[\"https://smartstock-ps.vercel.app\"]}" in compose_text

    dockerfile_text = (BACKEND_DIR / "Dockerfile").read_text(encoding="utf-8")
    assert "alembic upgrade head" in dockerfile_text
    assert "uvicorn app.main:app" in dockerfile_text
