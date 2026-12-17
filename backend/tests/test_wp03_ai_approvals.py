from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Tuple

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

from app.database import get_db
from app.main import app
from app.models.ai import AIApproval
from app.models.audit import AuditLog
from app.models.business import Business, BusinessMembership, RoleEnum
from app.models.customer import Customer
from app.models.inventory import StockMovement
from app.models.product import Product, ProductBatch
from app.models.purchase import PurchaseOrder, PurchaseOrderItem
from app.models.user import User
from app.smartstock_ai.tools.write_tools import (
    build_khata_payment_draft,
    build_purchase_order_approval_draft,
    build_stock_adjustment_draft,
    create_approval_request,
)
from tests.conftest import TestingSessionLocal


def _register_store(client: TestClient, email: str, biz_name: str) -> Tuple[dict, int, int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "WP03 Owner",
            "business_name": biz_name,
            "city": "Haveri",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    headers = {"Authorization": f"Bearer {data['access_token']}"}
    return headers, data["business_id"], data["user_id"]


def _tenant_ctx(db_session, business_id: int, user_id: int):
    biz = db_session.query(Business).filter(Business.id == business_id).first()
    usr = db_session.query(User).filter(User.id == user_id).first()
    mem = (
        db_session.query(BusinessMembership)
        .filter(
            BusinessMembership.business_id == business_id,
            BusinessMembership.user_id == user_id,
        )
        .first()
    )
    return SimpleNamespace(user=usr, business=biz, membership=mem)


def _create_supplier(client: TestClient, headers: dict, name: str = "WP03 Vendor") -> dict:
    resp = client.post(
        "/api/v1/suppliers/",
        headers=headers,
        json={"name": name, "phone": "9845000010", "lead_time_days": 2},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_product(
    client: TestClient,
    headers: dict,
    name: str,
    cost: float = 50.0,
    price: float = 70.0,
    initial_stock: float = 10.0,
    supplier_id: int = None,
) -> dict:
    resp = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": name,
            "selling_price": price,
            "purchase_cost": cost,
            "initial_stock": initial_stock,
            "supplier_id": supplier_id,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_wp03_normal_and_repeated_idempotent_approval(client: TestClient, db_session):
    headers, bid, uid = _register_store(client, "wp03_idem@smartstock.in", "WP03 Idem Store")
    sup = _create_supplier(client, headers)
    prod = _create_product(client, headers, "Refined Oil 1L", cost=100.0, price=130.0, initial_stock=5.0, supplier_id=sup["id"])

    ctx = _tenant_ctx(db_session, bid, uid)
    appr = build_purchase_order_approval_draft(
        db=db_session,
        ctx=ctx,
        supplier_id=sup["id"],
        items=[{"product_id": prod["id"], "quantity_ordered": 25.0, "unit_cost": 100.0}],
        notes="WP03 Po draft",
    )
    assert appr.status == "PENDING"

    # Normal first approval -> EXECUTED + 1 PO + 1 AuditLog
    r1 = client.post(
        f"/api/v1/ai/approvals/{appr.id}/approve",
        headers=headers,
        json={"note": "Approved batch 1"},
    )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["status"] == "EXECUTED"
    assert d1["executed_at"] is not None
    po_num = d1["execution_result"]["po_number"]

    # Repeated approval -> 200 idempotent replay with ZERO duplicate PO or AuditLog
    r2 = client.post(
        f"/api/v1/ai/approvals/{appr.id}/approve",
        headers=headers,
        json={"note": "Duplicate click retry"},
    )
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["status"] == "EXECUTED"
    assert d2["execution_result"]["po_number"] == po_num

    db_session.expire_all()
    assert db_session.query(PurchaseOrder).filter(PurchaseOrder.business_id == bid).count() == 1
    exec_logs = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.business_id == bid,
            AuditLog.action == "AI_EXECUTE_CREATE_PURCHASE_ORDER",
            AuditLog.entity_id == str(appr.id),
        )
        .all()
    )
    assert len(exec_logs) == 1


def test_wp03_concurrent_multi_thread_approval_and_approve_vs_reject_race(client: TestClient, db_session):
    headers, bid, uid = _register_store(client, "wp03_conc@smartstock.in", "WP03 Concurrent Store")
    sup = _create_supplier(client, headers)
    prod = _create_product(client, headers, "Sugar 1kg", cost=40.0, price=55.0, initial_stock=10.0, supplier_id=sup["id"])

    ctx = _tenant_ctx(db_session, bid, uid)
    po_appr = build_purchase_order_approval_draft(
        db=db_session,
        ctx=ctx,
        supplier_id=sup["id"],
        items=[{"product_id": prod["id"], "quantity_ordered": 30.0, "unit_cost": 40.0}],
    )
    stock_appr = build_stock_adjustment_draft(
        db=db_session,
        ctx=ctx,
        product_id=prod["id"],
        quantity_delta=-4.0,
        reason="Spillage check",
        movement_type="DAMAGE_WASTAGE",
    )
    race_rej_appr = build_purchase_order_approval_draft(
        db=db_session,
        ctx=ctx,
        supplier_id=sup["id"],
        items=[{"product_id": prod["id"], "quantity_ordered": 10.0, "unit_cost": 40.0}],
    )
    po_appr_id = int(po_appr.id)
    stock_appr_id = int(stock_appr.id)
    race_rej_appr_id = int(race_rej_appr.id)
    prod_id = int(prod["id"])

    def _thread_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = _thread_get_db
    try:
        # 1. 4 concurrent threads approve the same PO draft
        def _approve_po(_idx: int):
            with TestClient(app) as tc:
                return tc.post(f"/api/v1/ai/approvals/{po_appr_id}/approve", headers=headers, json={})

        with ThreadPoolExecutor(max_workers=4) as pool:
            po_resps = list(pool.map(_approve_po, [1, 2, 3, 4]))

        assert all(r.status_code == 200 for r in po_resps), [r.text for r in po_resps]
        po_nums = {r.json()["execution_result"]["po_number"] for r in po_resps}
        assert len(po_nums) == 1

        # 2. 2 concurrent threads approve the same negative stock FEFO draft
        def _approve_stock(_idx: int):
            with TestClient(app) as tc:
                return tc.post(f"/api/v1/ai/approvals/{stock_appr_id}/approve", headers=headers, json={})

        with ThreadPoolExecutor(max_workers=2) as pool:
            st_resps = list(pool.map(_approve_stock, [1, 2]))

        assert all(r.status_code == 200 for r in st_resps), [r.text for r in st_resps]

        # 3. Concurrent approve vs reject race cleanly settles to one terminal state
        def _race_approve_or_reject(action: str):
            with TestClient(app) as tc:
                return tc.post(f"/api/v1/ai/approvals/{race_rej_appr_id}/{action}", headers=headers, json={})

        with ThreadPoolExecutor(max_workers=2) as pool:
            race_resps = list(pool.map(_race_approve_or_reject, ["approve", "reject"]))

        assert {r.status_code for r in race_resps} <= {200, 409}

        verify_db = TestingSessionLocal()
        try:
            db_pos = verify_db.query(PurchaseOrder).filter(PurchaseOrder.business_id == bid).all()
            final_race = verify_db.query(AIApproval).filter(AIApproval.id == race_rej_appr_id).first()
            assert final_race.status in ("EXECUTED", "REJECTED")
            expected_pos = 2 if final_race.status == "EXECUTED" else 1
            assert len(db_pos) == expected_pos

            # Product stock deducted ONCE (10 - 4 = 6.0) and matches active ProductBatch sum
            p_row = verify_db.query(Product).filter(Product.id == prod_id).first()
            assert round(float(p_row.current_stock), 4) == 6.0
            batch_sum = round(
                sum(
                    float(b.quantity)
                    for b in verify_db.query(ProductBatch)
                    .filter(ProductBatch.product_id == prod_id, ProductBatch.is_active == True)
                    .all()
                ),
                4,
            )
            assert batch_sum == 6.0

            exec_logs = (
                verify_db.query(AuditLog)
                .filter(
                    AuditLog.business_id == bid,
                    AuditLog.action == "AI_EXECUTE_CREATE_PURCHASE_ORDER",
                    AuditLog.entity_id == str(po_appr_id),
                )
                .all()
            )
            assert len(exec_logs) == 1
        finally:
            verify_db.close()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)


def test_wp03_failure_injection_atomic_rollback_and_failed_retry(client: TestClient, db_session, monkeypatch):
    headers, bid, uid = _register_store(client, "wp03_fail@smartstock.in", "WP03 Rollback Store")
    sup = _create_supplier(client, headers)
    p1 = _create_product(client, headers, "Toor Dal 1kg", cost=130.0, price=165.0, initial_stock=8.0, supplier_id=sup["id"])
    p2 = _create_product(client, headers, "Moong Dal 1kg", cost=120.0, price=150.0, initial_stock=6.0, supplier_id=sup["id"])

    ctx = _tenant_ctx(db_session, bid, uid)
    po_appr = build_purchase_order_approval_draft(
        db=db_session,
        ctx=ctx,
        supplier_id=sup["id"],
        items=[{"product_id": p1["id"], "quantity_ordered": 20.0, "unit_cost": 130.0}],
    )

    # Part A: Failure after create_purchase_order(..., commit=False) runs inside the same tx MUST roll back PO
    import app.smartstock_ai.tools.write_tools as wt_mod

    orig_exec_writes = wt_mod._execute_action_domain_writes

    def _boom_after_po_flush(*, db, ctx, idempotency_key, action_type, payload):
        res = orig_exec_writes(
            db=db,
            ctx=ctx,
            idempotency_key=idempotency_key,
            action_type=action_type,
            payload=payload,
        )
        if action_type == "CREATE_PURCHASE_ORDER":
            raise RuntimeError("Injected post-PO write failure")
        return res

    monkeypatch.setattr(wt_mod, "_execute_action_domain_writes", _boom_after_po_flush)
    fail_resp = client.post(
        f"/api/v1/ai/approvals/{po_appr.id}/approve",
        headers=headers,
        json={"note": "Trigger failure"},
    )
    monkeypatch.setattr(wt_mod, "_execute_action_domain_writes", orig_exec_writes)

    assert fail_resp.status_code == 400
    assert "Execution failed safely" in fail_resp.json()["detail"]

    db_session.expire_all()
    # Zero split-brain PO or PO lines created; AIApproval safely persisted as FAILED
    assert db_session.query(PurchaseOrder).filter(PurchaseOrder.business_id == bid).count() == 0
    assert (
        db_session.query(PurchaseOrderItem)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderItem.purchase_order_id)
        .filter(PurchaseOrder.business_id == bid)
        .count()
        == 0
    )
    assert "Injected post-PO write failure" not in fail_resp.json()["detail"]
    failed_row = db_session.query(AIApproval).filter(AIApproval.id == po_appr.id).first()
    assert failed_row.status == "FAILED"
    assert "Injected post-PO write failure" not in (failed_row.decision_note or "")
    assert "Execution failed" in (failed_row.decision_note or "")

    # Explicit retry of FAILED approval -> transitions cleanly to EXECUTED with 1 PO
    retry_resp = client.post(
        f"/api/v1/ai/approvals/{po_appr.id}/approve",
        headers=headers,
        json={"note": "Recovered retry approval"},
    )
    assert retry_resp.status_code == 200, retry_resp.text
    assert retry_resp.json()["status"] == "EXECUTED"
    assert db_session.query(PurchaseOrder).filter(PurchaseOrder.business_id == bid).count() == 1

    # Part B: Multi-item IMPORT_DOCUMENT_ITEMS rollback when item 2 is invalid (no silent skip of bad SKU)
    imp_appr = create_approval_request(
        db=db_session,
        ctx=ctx,
        action_type="IMPORT_DOCUMENT_ITEMS",
        title="Import bill test",
        summary="Test multi-line atomic import",
        preview={"items": []},
        payload={
            "document_id": 101,
            "items": [
                {"product_id": p1["id"], "quantity": 5.0, "unit_cost": 130.0},
                {"product_id": 999999, "quantity": 4.0, "unit_cost": 100.0},
            ],
        },
    )
    db_session.commit()
    imp_fail = client.post(f"/api/v1/ai/approvals/{imp_appr.id}/approve", headers=headers, json={})
    assert imp_fail.status_code == 404
    db_session.expire_all()
    # p1 MUST remain at 8.0 (item 1 did not partially commit)
    p1_row = db_session.query(Product).filter(Product.id == p1["id"]).first()
    assert float(p1_row.current_stock) == 8.0
    assert db_session.query(StockMovement).filter(
        StockMovement.business_id == bid, StockMovement.reference_type == "ai_document"
    ).count() == 0

    # Part C: Simulated concurrent EXECUTING lock guard returns 409 Conflict
    exec_lock_appr = create_approval_request(
        db=db_session,
        ctx=ctx,
        action_type="UPDATE_PRODUCT_PRICE",
        title="Price adjust",
        summary="Test EXECUTING guard",
        preview={},
        payload={"product_id": p2["id"], "new_selling_price": 155.0},
    )
    exec_lock_appr.status = "EXECUTING"
    db_session.commit()

    assert client.post(f"/api/v1/ai/approvals/{exec_lock_appr.id}/approve", headers=headers, json={}).status_code == 409
    assert client.post(f"/api/v1/ai/approvals/{exec_lock_appr.id}/reject", headers=headers, json={}).status_code == 409


def test_wp03_payload_validation_rbac_cross_tenant_and_db_idempotency(client: TestClient, db_session):
    h_a, bid_a, uid_a = _register_store(client, "wp03_sec_a@smartstock.in", "WP03 Sec A")
    h_b, bid_b, uid_b = _register_store(client, "wp03_sec_b@smartstock.in", "WP03 Sec B")

    # Add CASHIER in Store A via invite + acceptance
    inv_c = client.post(
        "/api/v1/businesses/staff",
        headers=h_a,
        json={"full_name": "Cashier User", "email": "wp03_cashier@smartstock.in", "role": "CASHIER"},
    )
    assert inv_c.status_code == 201, inv_c.text
    acc_c = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": inv_c.json()["invite_token"], "full_name": "Cashier User", "password": "Password123!"},
    )
    assert acc_c.status_code == 200, acc_c.text
    tok_c = client.post("/api/v1/auth/login", json={"email": "wp03_cashier@smartstock.in", "password": "Password123!"}).json()["access_token"]
    h_c = {"Authorization": f"Bearer {tok_c}"}

    cust = client.post("/api/v1/customers/", headers=h_a, json={"name": "Ramesh", "phone": "9000000011"}).json()
    c_row = db_session.query(Customer).filter(Customer.id == cust["id"]).first()
    c_row.outstanding_balance = 500.0
    db_session.commit()

    ctx_a = _tenant_ctx(db_session, bid_a, uid_a)
    ctx_b = _tenant_ctx(db_session, bid_b, uid_b)

    khata_appr = build_khata_payment_draft(db=db_session, ctx=ctx_a, customer_id=cust["id"], amount=200.0)

    # Edited payload with non-positive / non-numeric RECORD_KHATA_PAYMENT amount rejected 400 BEFORE claiming
    for bad_amt in (0, -100, "invalid-num"):
        bad = client.post(
            f"/api/v1/ai/approvals/{khata_appr.id}/approve",
            headers=h_a,
            json={"edited_payload": {"amount": bad_amt}},
        )
        assert bad.status_code == 400
    db_session.expire_all()
    assert db_session.query(AIApproval).filter(AIApproval.id == khata_appr.id).first().status == "PENDING"
    assert float(db_session.query(Customer).filter(Customer.id == cust["id"]).first().outstanding_balance) == 500.0

    # Cross-tenant reject & approve blocked (404), Cashier reject & approve blocked (403)
    assert client.post(f"/api/v1/ai/approvals/{khata_appr.id}/approve", headers=h_b, json={}).status_code == 404
    assert client.post(f"/api/v1/ai/approvals/{khata_appr.id}/reject", headers=h_b, json={}).status_code == 404
    assert client.post(f"/api/v1/ai/approvals/{khata_appr.id}/approve", headers=h_c, json={}).status_code == 403
    assert client.post(f"/api/v1/ai/approvals/{khata_appr.id}/reject", headers=h_c, json={}).status_code == 403

    # Reject PENDING -> REJECTED; subsequent approve -> 409; repeated reject -> 200 idempotent
    rej = client.post(f"/api/v1/ai/approvals/{khata_appr.id}/reject", headers=h_a, json={"note": "Not verified"})
    assert rej.status_code == 200 and rej.json()["status"] == "REJECTED"
    assert client.post(f"/api/v1/ai/approvals/{khata_appr.id}/approve", headers=h_a, json={}).status_code == 409
    assert client.post(f"/api/v1/ai/approvals/{khata_appr.id}/reject", headers=h_a, json={}).status_code == 200

    # DB-level unique idempotency constraint per (business_id, idempotency_key)
    create_approval_request(
        db=db_session,
        ctx=ctx_a,
        action_type="RECORD_EXPENSE",
        title="Tea bill",
        summary="Staff tea",
        preview={},
        payload={"title": "Tea bill", "amount": 50.0},
        idempotency_key="fixed-wp03-idem-key",
    )
    # Same key in a DIFFERENT tenant MUST succeed
    create_approval_request(
        db=db_session,
        ctx=ctx_b,
        action_type="RECORD_EXPENSE",
        title="Tea bill B",
        summary="Staff tea",
        preview={},
        payload={"title": "Tea bill B", "amount": 50.0},
        idempotency_key="fixed-wp03-idem-key",
    )
    # Duplicate key inside SAME tenant MUST fail with DB IntegrityError
    with pytest.raises(IntegrityError):
        create_approval_request(
            db=db_session,
            ctx=ctx_a,
            action_type="RECORD_EXPENSE",
            title="Duplicate tea bill",
            summary="Staff tea",
            preview={},
            payload={"title": "Tea bill", "amount": 50.0},
            idempotency_key="fixed-wp03-idem-key",
        )
    db_session.rollback()
