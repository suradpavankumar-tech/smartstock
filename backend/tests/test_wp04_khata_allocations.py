from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import sqlite3
from types import SimpleNamespace
from typing import Tuple

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text

from app.database import get_db
from app.main import app
from app.models.audit import AuditLog
from app.models.business import Business, BusinessMembership, RoleEnum
from app.models.customer import (
    Customer,
    CustomerPayment,
    CustomerPaymentAllocation,
)
from app.models.invoice import Invoice, InvoiceItem, InvoiceStatusEnum, PaymentMethodEnum
from app.models.user import User
from app.services.auth_service import create_access_token, hash_password
from app.services.khata_service import reconcile_customer_khata
from app.smartstock_ai.tools.write_tools import build_khata_payment_draft
from tests.conftest import TestingSessionLocal


def _register_store(client: TestClient, email: str, biz_name: str) -> Tuple[dict, int, int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "WP04 Owner",
            "business_name": biz_name,
            "city": "Haveri",
        },
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    return headers, payload["business_id"], payload["user_id"]


def _create_product(
    client: TestClient,
    headers: dict,
    name: str,
    price: float = 100.0,
    cost: float = 70.0,
    initial_stock: float = 50.0,
) -> dict:
    resp = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": name,
            "selling_price": price,
            "purchase_cost": cost,
            "initial_stock": initial_stock,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_customer(client: TestClient, headers: dict, name: str = "Ramesh Kulkarni", phone: str = "9845001122") -> dict:
    resp = client.post(
        "/api/v1/customers/",
        headers=headers,
        json={"name": name, "phone": phone},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_credit_invoice(
    client: TestClient,
    headers: dict,
    customer_id: int,
    product_id: int,
    quantity: float,
    unit_price: float,
) -> dict:
    resp = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_id": customer_id,
            "payment_method": "CREDIT",
            "items": [{"product_id": product_id, "quantity": quantity, "unit_price": unit_price}],
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_staff_headers(db_session, business_id: int, email: str, role: RoleEnum) -> dict:
    user = User(
        email=email,
        hashed_password=hash_password("Password123!"),
        full_name=f"{role.value} Staff",
        is_active=True,
    )
    db_session.add(user)
    db_session.flush()
    mem = BusinessMembership(
        user_id=user.id,
        business_id=business_id,
        role=role,
        is_active=True,
    )
    db_session.add(mem)
    db_session.commit()
    token = create_access_token({"sub": str(user.id), "business_id": business_id, "tv": user.token_version})
    return {"Authorization": f"Bearer {token}", "X-Business-ID": str(business_id)}


def test_wp04_single_partial_and_full_invoice_payment(client: TestClient, db_session):
    headers, bid, _ = _register_store(client, "wp04_single@smartstock.in", "WP04 Single Store")
    prod = _create_product(client, headers, "Sugar 1kg", price=100.0, initial_stock=20.0)
    cust = _create_customer(client, headers, "Basappa")
    inv = _create_credit_invoice(client, headers, cust["id"], prod["id"], quantity=1.0, unit_price=100.0)

    assert inv["payment_status"] == "DUE"
    assert inv["credit_amount"] == 100.0
    assert inv["paid_amount"] == 0.0

    # Partial payment Rs 40 -> invoice becomes PARTIAL with 60 due
    r1 = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 40.0, "payment_method": "CASH", "note": "Part 1"},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["outstanding_balance"] == 60.0

    inv1_check = client.get(f"/api/v1/invoices/{inv['id']}", headers=headers).json()
    assert inv1_check["payment_status"] == "PARTIAL"
    assert inv1_check["paid_amount"] == 40.0
    assert inv1_check["credit_amount"] == 60.0

    payments = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=headers).json()
    assert len(payments) == 1
    assert payments[0]["amount"] == 40.0
    assert payments[0]["unallocated_legacy_applied"] == 0.0
    assert len(payments[0]["allocations"]) == 1
    assert payments[0]["allocations"][0]["invoice_id"] == inv["id"]
    assert payments[0]["allocations"][0]["allocated_amount"] == 40.0

    # Remaining Rs 60 -> invoice becomes PAID with 0 due
    r2 = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 60.0, "payment_method": "UPI", "note": "Part 2"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["outstanding_balance"] == 0.0

    inv2_check = client.get(f"/api/v1/invoices/{inv['id']}", headers=headers).json()
    assert inv2_check["payment_status"] == "PAID"
    assert inv2_check["paid_amount"] == 100.0
    assert inv2_check["credit_amount"] == 0.0

    rec = reconcile_customer_khata(db_session, bid, cust["id"])
    assert rec["discrepancy"] == 0.0
    assert rec["is_reconciled"] is True


def test_wp04_multi_invoice_fifo_explicit_allocation_and_validation(client: TestClient, db_session):
    headers, bid, _ = _register_store(client, "wp04_fifo@smartstock.in", "WP04 FIFO Store")
    prod = _create_product(client, headers, "Rice Bag", price=50.0, initial_stock=50.0)
    cust = _create_customer(client, headers, "Mahadev")

    inv1 = _create_credit_invoice(client, headers, cust["id"], prod["id"], quantity=2.0, unit_price=50.0)  # 100
    inv2 = _create_credit_invoice(client, headers, cust["id"], prod["id"], quantity=3.0, unit_price=50.0)  # 150
    inv3 = _create_credit_invoice(client, headers, cust["id"], prod["id"], quantity=4.0, unit_price=50.0)  # 200

    # Enforce deterministic timestamps so created_at ASC, id ASC is explicit
    t0 = datetime.utcnow() - timedelta(days=3)
    for idx, inv_id in enumerate([inv1["id"], inv2["id"], inv3["id"]]):
        row = db_session.query(Invoice).filter(Invoice.id == inv_id).first()
        row.created_at = t0 + timedelta(days=idx)
    db_session.commit()

    # 1. FIFO payment Rs 180 -> inv1 PAID (100), inv2 PARTIAL (80/70), inv3 DUE (0/200)
    p1 = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 180.0, "payment_method": "CASH"},
    )
    assert p1.status_code == 200, p1.text
    assert p1.json()["outstanding_balance"] == 270.0

    invs = {i["id"]: i for i in client.get(f"/api/v1/customers/{cust['id']}/invoices", headers=headers).json()}
    assert invs[inv1["id"]]["payment_status"] == "PAID"
    assert invs[inv1["id"]]["credit_amount"] == 0.0
    assert invs[inv2["id"]]["payment_status"] == "PARTIAL"
    assert invs[inv2["id"]]["paid_amount"] == 80.0
    assert invs[inv2["id"]]["credit_amount"] == 70.0
    assert invs[inv3["id"]]["payment_status"] == "DUE"
    assert invs[inv3["id"]]["credit_amount"] == 200.0

    # 2. Targeted single-invoice payment (bypassing FIFO for inv2 -> hits inv3 explicitly)
    p2 = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 50.0, "payment_method": "UPI", "invoice_id": inv3["id"]},
    )
    assert p2.status_code == 200, p2.text
    assert p2.json()["outstanding_balance"] == 220.0

    invs = {i["id"]: i for i in client.get(f"/api/v1/customers/{cust['id']}/invoices", headers=headers).json()}
    assert invs[inv2["id"]]["credit_amount"] == 70.0
    assert invs[inv3["id"]]["payment_status"] == "PARTIAL"
    assert invs[inv3["id"]]["paid_amount"] == 50.0
    assert invs[inv3["id"]]["credit_amount"] == 150.0

    # 3. Explicit multi-invoice allocation list: pay 70 on inv2 and 30 on inv3 = 100
    p3 = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={
            "amount": 100.0,
            "payment_method": "BANK_TRANSFER",
            "allocations": [
                {"invoice_id": inv2["id"], "amount": 70.0},
                {"invoice_id": inv3["id"], "amount": 30.0},
            ],
        },
    )
    assert p3.status_code == 200, p3.text
    assert p3.json()["outstanding_balance"] == 120.0

    invs = {i["id"]: i for i in client.get(f"/api/v1/customers/{cust['id']}/invoices", headers=headers).json()}
    assert invs[inv2["id"]]["payment_status"] == "PAID"
    assert invs[inv2["id"]]["credit_amount"] == 0.0
    assert invs[inv3["id"]]["paid_amount"] == 80.0
    assert invs[inv3["id"]]["credit_amount"] == 120.0

    # 4. Reject invalid method ("CREDIT"), overpayment (> 120), duplicate invoice_id, mismatched allocation sum
    assert client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 10.0, "payment_method": "CREDIT"},
    ).status_code == 400

    assert client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 120.01, "payment_method": "CASH"},
    ).status_code == 400

    assert client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 100.0, "payment_method": "CASH", "invoice_id": inv2["id"]},
    ).status_code == 400

    assert client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={
            "amount": 50.0,
            "payment_method": "CASH",
            "allocations": [
                {"invoice_id": inv3["id"], "amount": 25.0},
                {"invoice_id": inv3["id"], "amount": 25.0},
            ],
        },
    ).status_code == 400

    assert client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={
            "amount": 50.0,
            "payment_method": "CASH",
            "allocations": [{"invoice_id": inv3["id"], "amount": 40.0}],
        },
    ).status_code == 400

    # Confirm failed requests left outstanding_balance completely untouched
    cust_after = client.get(f"/api/v1/customers/{cust['id']}/invoices", headers=headers).json()
    inv3_after = next(i for i in cust_after if i["id"] == inv3["id"])
    assert inv3_after["credit_amount"] == 120.0
    assert reconcile_customer_khata(db_session, bid, cust["id"])["is_reconciled"] is True


def test_wp04_legacy_uninvoiced_and_unmigrated_credit_invoice(client: TestClient, db_session):
    headers, bid, _ = _register_store(client, "wp04_legacy@smartstock.in", "WP04 Legacy Store")
    prod = _create_product(client, headers, "Wheat 1kg", price=50.0, initial_stock=30.0)
    cust = _create_customer(client, headers, "Shankar")

    # Seed legacy uninvoiced balance Rs 200 directly on customer record
    cust_row = db_session.query(Customer).filter(Customer.id == cust["id"]).first()
    cust_row.outstanding_balance = 200.0

    # Seed a historical un-migrated CREDIT invoice where credit_amount=0.0, payment_status="DUE"
    hist_inv = Invoice(
        business_id=bid,
        customer_id=cust["id"],
        customer_name=cust["name"],
        invoice_number="INV-HIST-001",
        subtotal=100.0,
        discount_amount=0.0,
        tax_amount=0.0,
        total_amount=100.0,
        total_cost=70.0,
        paid_amount=0.0,
        credit_amount=0.0,
        payment_method=PaymentMethodEnum.CREDIT,
        payment_status="DUE",
        status=InvoiceStatusEnum.COMPLETED,
        created_at=datetime.utcnow() - timedelta(days=5),
    )
    db_session.add(hist_inv)
    cust_row.outstanding_balance = 300.0
    db_session.commit()

    # Pay Rs 160 FIFO: historical invoice gets 100 (PAID), remaining 60 reduces legacy uninvoiced balance -> 140 left
    r1 = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 160.0, "payment_method": "CASH", "note": "Clear old + partial legacy"},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["outstanding_balance"] == 140.0

    payments = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=headers).json()
    assert len(payments) == 1
    assert payments[0]["unallocated_legacy_applied"] == 60.0
    assert payments[0]["allocations"][0]["allocated_amount"] == 100.0

    # Overpayment above remaining legacy 140 MUST fail with 400 (no fake invoices, no truncation)
    over = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 141.0, "payment_method": "CASH"},
    )
    assert over.status_code == 400

    # Exact settlement of remaining legacy 140 succeeds
    r2 = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 140.0, "payment_method": "UPI"},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["outstanding_balance"] == 0.0
    assert reconcile_customer_khata(db_session, bid, cust["id"])["is_reconciled"] is True


def test_wp04_reversal_rbac_and_tenant_isolation(client: TestClient, db_session):
    headers_a, bid_a, _ = _register_store(client, "wp04_rev_a@smartstock.in", "WP04 Store A")
    headers_b, _, _ = _register_store(client, "wp04_rev_b@smartstock.in", "WP04 Store B")
    cashier_headers = _create_staff_headers(db_session, bid_a, "wp04_cashier@smartstock.in", RoleEnum.CASHIER)

    prod = _create_product(client, headers_a, "Oil 1L", price=100.0, initial_stock=20.0)
    cust = _create_customer(client, headers_a, "Savita")

    inv1 = _create_credit_invoice(client, headers_a, cust["id"], prod["id"], quantity=1.0, unit_price=100.0)
    inv2 = _create_credit_invoice(client, headers_a, cust["id"], prod["id"], quantity=1.0, unit_price=100.0)
    t0 = datetime.utcnow() - timedelta(days=2)
    for idx, inv_id in enumerate([inv1["id"], inv2["id"]]):
        row = db_session.query(Invoice).filter(Invoice.id == inv_id).first()
        row.created_at = t0 + timedelta(days=idx)
    db_session.commit()

    # Pay Rs 150 -> inv1 PAID (100), inv2 PARTIAL (50/50)
    pay_resp = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers_a,
        json={"amount": 150.0, "payment_method": "CASH"},
    )
    assert pay_resp.status_code == 200
    assert pay_resp.json()["outstanding_balance"] == 50.0

    payment_id = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=headers_a).json()[0]["id"]

    # CASHIER cannot reverse payments (RBAC 403)
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{payment_id}/reverse",
            headers=cashier_headers,
            json={"reason": "Unauthorized attempt"},
        ).status_code
        == 403
    )

    # Tenant B cannot access Tenant A customer/payments/reverse (404)
    assert client.get(f"/api/v1/customers/{cust['id']}/payments", headers=headers_b).status_code == 404
    assert client.get(f"/api/v1/customers/{cust['id']}/invoices", headers=headers_b).status_code == 404
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payment",
            headers=headers_b,
            json={"amount": 10.0, "payment_method": "CASH"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{payment_id}/reverse",
            headers=headers_b,
            json={"reason": "Cross tenant attempt"},
        ).status_code
        == 404
    )

    # OWNER reverses payment -> restores inv1 DUE (100) and inv2 DUE (100), balance 200
    rev_resp = client.post(
        f"/api/v1/customers/{cust['id']}/payments/{payment_id}/reverse",
        headers=headers_a,
        json={"reason": "Bounced cash check"},
    )
    assert rev_resp.status_code == 200, rev_resp.text
    rev_data = rev_resp.json()
    assert rev_data["is_reversed"] is True
    assert rev_data["reversed_reason"] == "Bounced cash check"

    invs = {i["id"]: i for i in client.get(f"/api/v1/customers/{cust['id']}/invoices", headers=headers_a).json()}
    assert invs[inv1["id"]]["payment_status"] == "DUE"
    assert invs[inv1["id"]]["paid_amount"] == 0.0
    assert invs[inv1["id"]]["credit_amount"] == 100.0
    assert invs[inv2["id"]]["payment_status"] == "DUE"
    assert invs[inv2["id"]]["paid_amount"] == 0.0
    assert invs[inv2["id"]]["credit_amount"] == 100.0

    db_session.expire_all()
    c_row = db_session.query(Customer).filter(Customer.id == cust["id"]).first()
    assert round(float(c_row.outstanding_balance), 2) == 200.0
    assert reconcile_customer_khata(db_session, bid_a, cust["id"])["is_reconciled"] is True

    # Double reversal MUST be rejected with 400
    rev_dup = client.post(
        f"/api/v1/customers/{cust['id']}/payments/{payment_id}/reverse",
        headers=headers_a,
        json={"reason": "Second reverse"},
    )
    assert rev_dup.status_code == 400
    db_session.expire_all()
    assert round(float(db_session.query(Customer).filter(Customer.id == cust["id"]).first().outstanding_balance), 2) == 200.0


def test_wp04_policy3_credit_invoice_cancellation_guard(client: TestClient, db_session):
    headers, bid, _ = _register_store(client, "wp04_cancel@smartstock.in", "WP04 Cancel Guard Store")
    prod = _create_product(client, headers, "Soap Pack", price=60.0, initial_stock=10.0)
    cust = _create_customer(client, headers, "Geeta")

    inv = _create_credit_invoice(client, headers, cust["id"], prod["id"], quantity=2.0, unit_price=60.0)  # 120
    # Pay Rs 50 -> inv PARTIAL (credit_amount 70)
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payment",
            headers=headers,
            json={"amount": 50.0, "payment_method": "CASH"},
        ).status_code
        == 200
    )

    # Cancelling invoice while active allocation exists MUST reject with HTTP 400
    blocked = client.post(
        f"/api/v1/invoices/{inv['id']}/cancel",
        headers=headers,
        json={"reason": "Customer returned goods"},
    )
    assert blocked.status_code == 400, blocked.text

    # Reverse the Rs 50 payment -> outstanding_balance back to 120
    payment_id = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=headers).json()[0]["id"]
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{payment_id}/reverse",
            headers=headers,
            json={"reason": "Reverse before invoice void"},
        ).status_code
        == 200
    )

    # Now cancelling succeeds cleanly, restores stock (10.0) and resets customer balance (0.0)
    ok = client.post(
        f"/api/v1/invoices/{inv['id']}/cancel",
        headers=headers,
        json={"reason": "Cancelled cleanly"},
    )
    assert ok.status_code == 200, ok.text
    ok_json = ok.json()
    assert ok_json["status"] == "CANCELLED"
    assert ok_json["payment_status"] == "CANCELLED"

    db_session.expire_all()
    c_row = db_session.query(Customer).filter(Customer.id == cust["id"]).first()
    assert round(float(c_row.outstanding_balance), 2) == 0.0
    p_check = client.get(f"/api/v1/products/{prod['id']}", headers=headers).json()
    assert p_check["current_stock"] == 10.0
    assert reconcile_customer_khata(db_session, bid, cust["id"])["is_reconciled"] is True


def test_wp04_policy1_cash_drawer_khata_collections_and_cross_shift_reversal(client: TestClient, db_session):
    headers, bid, _ = _register_store(client, "wp04_cash@smartstock.in", "WP04 Cash Shift Store")
    prod = _create_product(client, headers, "Coffee 200g", price=150.0, initial_stock=30.0)
    cust = _create_customer(client, headers, "Vinayak")
    _create_credit_invoice(client, headers, cust["id"], prod["id"], quantity=4.0, unit_price=150.0)  # 600 due

    # Open Shift 1 with float Rs 1000
    s1 = client.post("/api/v1/cash-drawer/open", headers=headers, json={"opening_float": 1000.0})
    assert s1.status_code == 201, s1.text

    # 1. CASH Khata payment Rs 200 -> increases cash_khata_collections & expected_cash
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payment",
            headers=headers,
            json={"amount": 200.0, "payment_method": "CASH"},
        ).status_code
        == 200
    )
    curr = client.get("/api/v1/cash-drawer/current", headers=headers).json()
    assert curr["cash_khata_collections"] == 200.0
    assert curr["expected_cash"] == 1200.0

    # 2. Non-cash UPI Khata payment Rs 150 -> excluded from physical cash drawer
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payment",
            headers=headers,
            json={"amount": 150.0, "payment_method": "UPI"},
        ).status_code
        == 200
    )
    curr = client.get("/api/v1/cash-drawer/current", headers=headers).json()
    assert curr["cash_khata_collections"] == 200.0
    assert curr["expected_cash"] == 1200.0

    # 3. CASH payment Rs 100 reversed in SAME shift -> subtracted cleanly once (still 200 / 1200)
    p_same = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=headers,
        json={"amount": 100.0, "payment_method": "CASH", "note": "Same shift voidable"},
    )
    assert p_same.status_code == 200
    payments_now = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=headers).json()
    same_shift_pay_id = next(p["id"] for p in payments_now if p["reference_note"] == "Same shift voidable")
    first_cash_pay_id = next(p["id"] for p in payments_now if p["payment_method"] == "CASH" and p["amount"] == 200.0)

    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{same_shift_pay_id}/reverse",
            headers=headers,
            json={"reason": "Voided same shift"},
        ).status_code
        == 200
    )
    curr = client.get("/api/v1/cash-drawer/current", headers=headers).json()
    assert curr["cash_khata_collections"] == 200.0
    assert curr["expected_cash"] == 1200.0

    # Close Shift 1 cleanly
    close1 = client.post("/api/v1/cash-drawer/close", headers=headers, json={"counted_cash": 1200.0})
    assert close1.status_code == 200
    assert close1.json()["variance"] == 0.0
    assert close1.json()["cash_khata_collections"] == 200.0

    # Open Shift 2 (float Rs 500) and reverse Shift 1's Rs 200 CASH payment during Shift 2
    s2 = client.post("/api/v1/cash-drawer/open", headers=headers, json={"opening_float": 500.0})
    assert s2.status_code == 201

    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{first_cash_pay_id}/reverse",
            headers=headers,
            json={"reason": "Cross-shift cash refund"},
        ).status_code
        == 200
    )
    curr2 = client.get("/api/v1/cash-drawer/current", headers=headers).json()
    assert curr2["cash_khata_collections"] == -200.0
    assert curr2["expected_cash"] == 300.0


def test_wp04_idempotency_concurrency_and_failure_rollback(client: TestClient, db_session, monkeypatch, tmp_path):
    headers, bid, uid = _register_store(client, "wp04_conc@smartstock.in", "WP04 Concurrency Store")
    prod = _create_product(client, headers, "Turmeric 500g", price=100.0, initial_stock=30.0)
    cust1 = _create_customer(client, headers, "Customer One")
    cust2 = _create_customer(client, headers, "Customer Two", phone="9845009988")

    _create_credit_invoice(client, headers, cust1["id"], prod["id"], quantity=2.0, unit_price=100.0)  # 200
    _create_credit_invoice(client, headers, cust2["id"], prod["id"], quantity=1.0, unit_price=100.0)  # 100

    # 1. Sequential idempotent replay & cross-customer 409 rejection
    r1 = client.post(
        f"/api/v1/customers/{cust1['id']}/payment",
        headers=headers,
        json={"amount": 50.0, "payment_method": "CASH", "idempotency_key": "seq-key-1"},
    )
    r2 = client.post(
        f"/api/v1/customers/{cust1['id']}/payment",
        headers=headers,
        json={"amount": 50.0, "payment_method": "CASH", "idempotency_key": "seq-key-1"},
    )
    assert r1.status_code == 200 and r2.status_code == 200
    assert r2.json()["outstanding_balance"] == 150.0
    assert len(client.get(f"/api/v1/customers/{cust1['id']}/payments", headers=headers).json()) == 1

    # Reusing the same key for a different customer MUST reject with 409
    cross_cust = client.post(
        f"/api/v1/customers/{cust2['id']}/payment",
        headers=headers,
        json={"amount": 50.0, "payment_method": "CASH", "idempotency_key": "seq-key-1"},
    )
    assert cross_cust.status_code == 409

    # 2. Concurrent execution tests (2-thread same idempotency_key + 3-thread competing over-pay race)
    def _thread_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = _thread_get_db
    try:
        def _send_idem(_i: int):
            with TestClient(app) as tc:
                return tc.post(
                    f"/api/v1/customers/{cust1['id']}/payment",
                    headers=headers,
                    json={"amount": 50.0, "payment_method": "UPI", "idempotency_key": "conc-key-1"},
                )

        with ThreadPoolExecutor(max_workers=2) as pool:
            idem_resps = list(pool.map(_send_idem, [1, 2]))
        assert all(r.status_code in (200, 409) for r in idem_resps), [r.text for r in idem_resps]
        assert any(r.status_code == 200 for r in idem_resps)

        # cust1 had 150, minus ONE concurrent 50 payment -> 100 remaining
        db_check = TestingSessionLocal()
        try:
            c1 = db_check.query(Customer).filter(Customer.id == cust1["id"]).first()
            assert round(float(c1.outstanding_balance), 2) == 100.0
        finally:
            db_check.close()

        # Competing race on cust2 (balance 100): 3 threads each try to pay Rs 80 without idempotency key
        def _send_race(_i: int):
            with TestClient(app) as tc:
                return tc.post(
                    f"/api/v1/customers/{cust2['id']}/payment",
                    headers=headers,
                    json={"amount": 80.0, "payment_method": "CASH"},
                )

        with ThreadPoolExecutor(max_workers=3) as pool:
            race_resps = list(pool.map(_send_race, [1, 2, 3]))
        successes = [r for r in race_resps if r.status_code == 200]
        rejects = [r for r in race_resps if r.status_code == 400]
        assert len(successes) == 1
        assert len(rejects) == 2
        assert reconcile_customer_khata(db_session, bid, cust2["id"])["is_reconciled"] is True
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)

    # 3. Mid-allocation failure rollback test (no partial CustomerPayment or balance corruption)
    import app.services.khata_service as ks_mod

    orig_refresh = ks_mod._refresh_invoice_payment_status

    def _boom_refresh(inv):
        orig_refresh(inv)
        raise RuntimeError("Injected allocation failure")

    monkeypatch.setattr(ks_mod, "_refresh_invoice_payment_status", _boom_refresh)
    with pytest.raises(RuntimeError, match="Injected allocation failure"):
        client.post(
            f"/api/v1/customers/{cust1['id']}/payment",
            headers=headers,
            json={"amount": 40.0, "payment_method": "CASH", "idempotency_key": "rollback-key-1"},
        )
    monkeypatch.setattr(ks_mod, "_refresh_invoice_payment_status", orig_refresh)

    db_session.expire_all()
    c1_row = db_session.query(Customer).filter(Customer.id == cust1["id"]).first()
    assert round(float(c1_row.outstanding_balance), 2) == 100.0
    assert (
        db_session.query(CustomerPayment)
        .filter(CustomerPayment.business_id == bid, CustomerPayment.idempotency_key == "rollback-key-1")
        .count()
        == 0
    )

    # 4. AI RECORD_KHATA_PAYMENT approval execution commits through shared khata_service
    biz = db_session.query(Business).filter(Business.id == bid).first()
    usr = db_session.query(User).filter(User.id == uid).first()
    mem = (
        db_session.query(BusinessMembership)
        .filter(BusinessMembership.business_id == bid, BusinessMembership.user_id == uid)
        .first()
    )
    ctx = SimpleNamespace(user=usr, business=biz, membership=mem)
    appr = build_khata_payment_draft(
        db=db_session,
        ctx=ctx,
        customer_id=cust1["id"],
        amount=60.0,
        payment_method="UPI",
    )
    ai_ok = client.post(f"/api/v1/ai/approvals/{appr.id}/approve", headers=headers, json={})
    assert ai_ok.status_code == 200, ai_ok.text
    assert ai_ok.json()["status"] == "EXECUTED"
    db_session.expire_all()
    assert round(float(db_session.query(Customer).filter(Customer.id == cust1["id"]).first().outstanding_balance), 2) == 40.0
    assert reconcile_customer_khata(db_session, bid, cust1["id"])["is_reconciled"] is True

    # 5. Isolated legacy pre-WP-04 SQLite upgrade compatibility check (tmp_path)
    legacy_db_path = tmp_path / "legacy_wp04_upgrade.db"
    con = sqlite3.connect(str(legacy_db_path))
    con.executescript(
        """
        CREATE TABLE businesses (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT);
        CREATE TABLE customers (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL, name TEXT, outstanding_balance FLOAT DEFAULT 0.0);
        CREATE TABLE invoices (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL, invoice_number TEXT);
        CREATE TABLE cash_shifts (
            id INTEGER PRIMARY KEY,
            business_id INTEGER NOT NULL,
            user_id INTEGER NOT NULL,
            opening_float FLOAT DEFAULT 0.0,
            cash_sales FLOAT DEFAULT 0.0,
            cash_expenses FLOAT DEFAULT 0.0,
            cash_refunds FLOAT DEFAULT 0.0,
            expected_cash FLOAT DEFAULT 0.0,
            status TEXT DEFAULT 'OPEN'
        );
        CREATE TABLE customer_payments (
            id INTEGER PRIMARY KEY,
            business_id INTEGER NOT NULL,
            customer_id INTEGER NOT NULL,
            amount FLOAT NOT NULL,
            payment_method TEXT DEFAULT 'CASH',
            idempotency_key VARCHAR(120)
        );
        INSERT INTO businesses (id, name) VALUES (1, 'Old Kirana');
        INSERT INTO cash_shifts (id, business_id, user_id, opening_float) VALUES (1, 1, 1, 500.0);
        INSERT INTO customer_payments (id, business_id, customer_id, amount) VALUES (1, 1, 1, 100.0);
        """
    )
    con.commit()
    con.close()

    iso_engine = create_engine(f"sqlite:///{legacy_db_path.as_posix()}", connect_args={"check_same_thread": False})
    try:
        with iso_engine.begin() as conn:
            cs_cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(cash_shifts)")}
            if "cash_khata_collections" not in cs_cols:
                conn.exec_driver_sql("ALTER TABLE cash_shifts ADD COLUMN cash_khata_collections FLOAT NOT NULL DEFAULT 0.0")
            cp_cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(customer_payments)")}
            if "unallocated_legacy_applied" not in cp_cols:
                conn.exec_driver_sql("ALTER TABLE customer_payments ADD COLUMN unallocated_legacy_applied FLOAT NOT NULL DEFAULT 0.0")
            if "reversed_by_user_id" not in cp_cols:
                conn.exec_driver_sql("ALTER TABLE customer_payments ADD COLUMN reversed_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL")
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_customer_payment_idempotency "
                "ON customer_payments (business_id, idempotency_key)"
            )
            CustomerPaymentAllocation.__table__.create(bind=conn, checkfirst=True)
            row = conn.execute(
                text("SELECT id, unallocated_legacy_applied, reversed_by_user_id FROM customer_payments WHERE id = 1")
            ).fetchone()
            assert tuple(row) == (1, 0.0, None)
    finally:
        iso_engine.dispose()


def _assert_scope_d_khata_invariants(db_session, business_id: int, customer_id: int, expected_legacy_due: float = 0.0):
    db_session.expire_all()
    cust = db_session.query(Customer).filter(Customer.id == customer_id, Customer.business_id == business_id).first()
    assert cust is not None

    invoices = (
        db_session.query(Invoice)
        .filter(Invoice.business_id == business_id, Invoice.customer_id == customer_id)
        .all()
    )
    payments = (
        db_session.query(CustomerPayment)
        .filter(CustomerPayment.business_id == business_id, CustomerPayment.customer_id == customer_id)
        .all()
    )

    for pay in payments:
        alloc_sum = round(sum(float(a.allocated_amount or 0.0) for a in pay.allocations), 2)
        legacy_part = round(float(pay.unallocated_legacy_applied or 0.0), 2)
        assert round(alloc_sum + legacy_part, 2) == round(float(pay.amount), 2), (
            f"Payment #{pay.id} allocation sum ({alloc_sum}) + legacy ({legacy_part}) != amount ({pay.amount})"
        )

    active_alloc_by_inv = {}
    for pay in payments:
        if not pay.is_reversed:
            for alloc in pay.allocations:
                active_alloc_by_inv[alloc.invoice_id] = round(
                    active_alloc_by_inv.get(alloc.invoice_id, 0.0) + float(alloc.allocated_amount or 0.0),
                    2,
                )

    open_credit_sum = 0.0
    for inv in invoices:
        if inv.status == InvoiceStatusEnum.COMPLETED and inv.payment_method == PaymentMethodEnum.CREDIT:
            assert round(float(inv.paid_amount or 0.0) + float(inv.credit_amount or 0.0), 2) <= round(float(inv.total_amount), 2) + 0.001
            assert active_alloc_by_inv.get(inv.id, 0.0) <= round(float(inv.paid_amount or 0.0), 2) + 0.001
            open_credit_sum = round(open_credit_sum + float(inv.credit_amount or 0.0), 2)

    assert round(float(cust.outstanding_balance or 0.0), 2) == round(open_credit_sum + expected_legacy_due, 2)


def test_wp04_scope_a_overlapping_cashier_shifts_and_reversal_rollback(client: TestClient, db_session, monkeypatch):
    """Verify overlapping cashier shifts A & B (collecting A vs reversing B) with zero double-subtraction."""
    owner_headers, bid, _ = _register_store(client, "wp04_scopea@smartstock.in", "WP04 Scope A Shift Store")
    cashier_a_headers = _create_staff_headers(db_session, bid, "cashier_a@smartstock.in", RoleEnum.CASHIER)
    cashier_b_headers = _create_staff_headers(db_session, bid, "cashier_b@smartstock.in", RoleEnum.MANAGER)

    prod = _create_product(client, owner_headers, "Basmati Rice 10kg", price=500.0, initial_stock=20.0)
    cust = _create_customer(client, owner_headers, "Overlapping Shift Customer")
    _create_credit_invoice(client, owner_headers, cust["id"], prod["id"], quantity=2.0, unit_price=500.0)  # 1000 due

    # 1. Cashier A opens Shift A with opening float Rs 1000
    open_a = client.post("/api/v1/cash-drawer/open", headers=cashier_a_headers, json={"opening_float": 1000.0})
    assert open_a.status_code == 201, open_a.text

    # 2. Cashier A receives Rs 500 CASH Khata payment #1
    pay_resp = client.post(
        f"/api/v1/customers/{cust['id']}/payment",
        headers=cashier_a_headers,
        json={"amount": 500.0, "payment_method": "CASH", "note": "Cashier A counter receipt"},
    )
    assert pay_resp.status_code == 200, pay_resp.text
    pay1_id = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=owner_headers).json()[0]["id"]

    shift_a_mid = client.get("/api/v1/cash-drawer/current", headers=cashier_a_headers).json()
    assert shift_a_mid["cash_khata_collections"] == 500.0
    assert shift_a_mid["expected_cash"] == 1500.0

    # 3. Cashier B opens Shift B (float Rs 800) while Shift A is STILL OPEN
    open_b = client.post("/api/v1/cash-drawer/open", headers=cashier_b_headers, json={"opening_float": 800.0})
    assert open_b.status_code == 201, open_b.text

    # 4a. Failure & rollback during reversal MUST leave both shifts, payment, and customer untouched
    import app.services.khata_service as ks_mod

    orig_audit = ks_mod.record_audit_log

    def _boom_audit_on_reverse(*args, **kwargs):
        if kwargs.get("action") == "REVERSE_CUSTOMER_PAYMENT":
            raise RuntimeError("Injected reversal audit failure")
        return orig_audit(*args, **kwargs)

    monkeypatch.setattr(ks_mod, "record_audit_log", _boom_audit_on_reverse)
    try:
        import pytest as _pytest

        with _pytest.raises(RuntimeError, match="Injected reversal audit failure"):
            client.post(
                f"/api/v1/customers/{cust['id']}/payments/{pay1_id}/reverse",
                headers=cashier_b_headers,
                json={"reason": "Should roll back cleanly"},
            )
    finally:
        monkeypatch.setattr(ks_mod, "record_audit_log", orig_audit)

    assert client.get("/api/v1/cash-drawer/current", headers=cashier_a_headers).json()["expected_cash"] == 1500.0
    assert client.get("/api/v1/cash-drawer/current", headers=cashier_b_headers).json()["expected_cash"] == 800.0
    assert (
        client.get(f"/api/v1/customers/{cust['id']}/payments", headers=owner_headers).json()[0]["is_reversed"]
        is False
    )

    # 4b. Cashier B successfully reverses the Rs 500 payment while BOTH Shift A and Shift B are open
    rev_resp = client.post(
        f"/api/v1/customers/{cust['id']}/payments/{pay1_id}/reverse",
        headers=cashier_b_headers,
        json={"reason": "Customer disputed Khata entry at Desk B"},
    )
    assert rev_resp.status_code == 200, rev_resp.text
    assert rev_resp.json()["is_reversed"] is True

    # Repeated reversal by B MUST fail HTTP 400 with zero extra cash movement
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{pay1_id}/reverse",
            headers=cashier_b_headers,
            json={"reason": "Duplicate reversal click"},
        ).status_code
        == 400
    )

    # Verify attribution: Shift A holds +500 received cash (1500), Shift B holds -500 refund paid out (300) -> net store 0!
    shift_a_after = client.get("/api/v1/cash-drawer/current", headers=cashier_a_headers).json()
    shift_b_after = client.get("/api/v1/cash-drawer/current", headers=cashier_b_headers).json()
    assert shift_a_after["cash_khata_collections"] == 500.0
    assert shift_a_after["expected_cash"] == 1500.0
    assert shift_b_after["cash_khata_collections"] == -500.0
    assert shift_b_after["expected_cash"] == 300.0
    assert round(shift_a_after["cash_khata_collections"] + shift_b_after["cash_khata_collections"], 2) == 0.0

    # 5. Reconcile and close BOTH Shift A and Shift B cleanly with 0 variance
    close_a = client.post("/api/v1/cash-drawer/close", headers=cashier_a_headers, json={"counted_cash": 1500.0})
    close_b = client.post("/api/v1/cash-drawer/close", headers=cashier_b_headers, json={"counted_cash": 300.0})
    assert close_a.status_code == 200 and close_a.json()["variance"] == 0.0
    assert close_b.status_code == 200 and close_b.json()["variance"] == 0.0

    # Audit trail contains both the original collection and the reversal attributed cleanly
    db_session.expire_all()
    rec_log = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.business_id == bid,
            AuditLog.action == "RECORD_CUSTOMER_PAYMENT",
            AuditLog.entity_id == str(pay1_id),
        )
        .first()
    )
    rev_log = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.business_id == bid,
            AuditLog.action == "REVERSE_CUSTOMER_PAYMENT",
            AuditLog.entity_id == str(pay1_id),
        )
        .first()
    )
    assert rec_log is not None
    assert rev_log is not None
    assert rec_log.user_id != rev_log.user_id

    # 6. Reverse order: B opens Shift B2 FIRST, A opens Shift A2, A collects Rs 500, A closes Shift A2 (+500), B reverses in B2 (-500)
    assert client.post("/api/v1/cash-drawer/open", headers=cashier_b_headers, json={"opening_float": 900.0}).status_code == 201
    assert client.post("/api/v1/cash-drawer/open", headers=cashier_a_headers, json={"opening_float": 500.0}).status_code == 201
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payment",
            headers=cashier_a_headers,
            json={"amount": 500.0, "payment_method": "CASH", "note": "Shift A2 receipt"},
        ).status_code
        == 200
    )
    pay2_id = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=owner_headers).json()[0]["id"]
    close_a2 = client.post("/api/v1/cash-drawer/close", headers=cashier_a_headers, json={"counted_cash": 1000.0})
    assert close_a2.status_code == 200
    assert close_a2.json()["cash_khata_collections"] == 500.0
    assert close_a2.json()["variance"] == 0.0

    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{pay2_id}/reverse",
            headers=cashier_b_headers,
            json={"reason": "Post-close reversal at Desk B"},
        ).status_code
        == 200
    )
    close_b2 = client.post("/api/v1/cash-drawer/close", headers=cashier_b_headers, json={"counted_cash": 400.0})
    assert close_b2.status_code == 200
    assert close_b2.json()["cash_khata_collections"] == -500.0
    assert close_b2.json()["variance"] == 0.0
    _assert_scope_d_khata_invariants(db_session, bid, cust["id"])


def test_wp04_scope_d_accounting_invariants_and_partial_pos_credit(client: TestClient, db_session):
    """Verify Scope D accounting invariants across partial POS credit, Khata payments, reversals, non-cash, and full refund."""
    headers, bid, _ = _register_store(client, "wp04_scoped@smartstock.in", "WP04 Scope D Invariants")
    prod = _create_product(client, headers, "Organic Honey 500g", price=200.0, initial_stock=20.0)
    cust = _create_customer(client, headers, "Invariant Check Customer")

    # Open cash drawer shift to verify UPI/CARD never pollute cash_khata_collections
    assert client.post("/api/v1/cash-drawer/open", headers=headers, json={"opening_float": 500.0}).status_code == 201

    # Credit invoice at POS with initial partial payment Rs 50 -> total=200, paid=50, credit=150 (PARTIAL)
    inv_resp = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "payment_method": "CREDIT",
            "paid_amount": 50.0,
            "items": [{"product_id": prod["id"], "quantity": 1.0, "unit_price": 200.0}],
        },
    )
    assert inv_resp.status_code == 200, inv_resp.text
    inv = inv_resp.json()
    assert inv["payment_status"] == "PARTIAL"
    assert inv["paid_amount"] == 50.0
    assert inv["credit_amount"] == 150.0
    _assert_scope_d_khata_invariants(db_session, bid, cust["id"])

    # Pay Rs 70 via CARD -> paid=120, credit=80; drawer cash untouched
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payment",
            headers=headers,
            json={"amount": 70.0, "payment_method": "CARD"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/cash-drawer/current", headers=headers).json()["cash_khata_collections"] == 0.0
    _assert_scope_d_khata_invariants(db_session, bid, cust["id"])

    # Pay remaining Rs 80 via CASH -> paid=200, credit=0 (PAID); cash_khata_collections = 80
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payment",
            headers=headers,
            json={"amount": 80.0, "payment_method": "CASH"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/cash-drawer/current", headers=headers).json()["cash_khata_collections"] == 80.0
    _assert_scope_d_khata_invariants(db_session, bid, cust["id"])

    # Reverse CASH Rs 80 -> invoice reverts cleanly back to original PARTIAL state (paid=120, credit=80)
    payments = client.get(f"/api/v1/customers/{cust['id']}/payments", headers=headers).json()
    cash_pay_id = next(p["id"] for p in payments if p["payment_method"] == "CASH")
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{cash_pay_id}/reverse",
            headers=headers,
            json={"reason": "Reversed cash payment"},
        ).status_code
        == 200
    )
    assert client.get("/api/v1/cash-drawer/current", headers=headers).json()["cash_khata_collections"] == 0.0
    inv_after_rev = client.get(f"/api/v1/invoices/{inv['id']}", headers=headers).json()
    assert inv_after_rev["payment_status"] == "PARTIAL"
    assert inv_after_rev["paid_amount"] == 120.0
    assert inv_after_rev["credit_amount"] == 80.0
    _assert_scope_d_khata_invariants(db_session, bid, cust["id"])

    # Full sales return marks invoice REFUNDED -> active CARD payment cannot subsequently reverse onto REFUNDED invoice
    ret_resp = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv["id"],
            "reason": "Damaged jar returned",
            "items": [{"product_id": prod["id"], "quantity": 1.0, "restock_inventory": "NO"}],
        },
    )
    assert ret_resp.status_code == 200, ret_resp.text
    card_pay_id = next(p["id"] for p in payments if p["payment_method"] == "CARD")
    assert (
        client.post(
            f"/api/v1/customers/{cust['id']}/payments/{card_pay_id}/reverse",
            headers=headers,
            json={"reason": "Should fail on refunded invoice"},
        ).status_code
        == 400
    )
    _assert_scope_d_khata_invariants(db_session, bid, cust["id"])

