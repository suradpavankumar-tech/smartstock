from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import sqlite3
from typing import Tuple

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.database import get_db
from app.main import app
from app.models.inventory import MovementTypeEnum, StockMovement
from app.models.product import Product, ProductBatch
from app.models.purchase import (
    POStatusEnum,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseReceipt,
    PurchaseReceiptItem,
)
from app.schemas.purchase import POReceiptCreate, ReceiptItemInput
from app.services.purchase_service import receive_purchase_order_items
from tests.conftest import TestingSessionLocal


def _register_owner(client: TestClient, email: str, biz_name: str) -> Tuple[dict, int, int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "WP02 Owner",
            "business_name": biz_name,
            "city": "Haveri",
        },
    )
    assert resp.status_code == 200, resp.text
    payload = resp.json()
    headers = {"Authorization": f"Bearer {payload['access_token']}"}
    return headers, payload["business_id"], payload["user_id"]


def _create_supplier(client: TestClient, headers: dict, name: str = "Haveri Distributors") -> dict:
    resp = client.post(
        "/api/v1/suppliers/",
        headers=headers,
        json={"name": name, "phone": "9845000001", "lead_time_days": 2},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _create_product(
    client: TestClient,
    headers: dict,
    name: str,
    cost: float = 50.0,
    price: float = 70.0,
    initial_stock: float = 0.0,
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


def _create_po(client: TestClient, headers: dict, supplier_id: int, items: list) -> dict:
    resp = client.post(
        "/api/v1/purchases/orders",
        headers=headers,
        json={"supplier_id": supplier_id, "items": items},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _assert_inventory_invariant(db, business_id: int, product_id: int) -> float:
    db.expire_all()
    prod = (
        db.query(Product)
        .filter(Product.id == product_id, Product.business_id == business_id)
        .first()
    )
    assert prod is not None
    batches = (
        db.query(ProductBatch)
        .filter(
            ProductBatch.business_id == business_id,
            ProductBatch.product_id == product_id,
            ProductBatch.is_active == True,
        )
        .all()
    )
    batch_sum = round(sum(float(b.quantity or 0.0) for b in batches), 4)
    assert round(float(prod.current_stock), 4) == batch_sum
    return batch_sum


def _assert_po_receipt_invariant(db, po_id: int) -> None:
    db.expire_all()
    po_items = db.query(PurchaseOrderItem).filter(PurchaseOrderItem.purchase_order_id == po_id).all()
    for poi in po_items:
        assert 0.0 <= float(poi.quantity_received) <= float(poi.quantity_ordered) + 1e-6
        rcp_sum = (
            db.query(PurchaseReceiptItem)
            .filter(PurchaseReceiptItem.purchase_order_item_id == poi.id)
            .all()
        )
        line_total = round(sum(float(r.quantity_received) for r in rcp_sum), 4)
        assert round(float(poi.quantity_received), 4) == line_total


def test_wp02_partial_full_and_excess_rejection(client: TestClient, db_session):
    headers, bid, _uid = _register_owner(client, "wp02_core@smartstock.in", "WP02 Core Store")
    sup = _create_supplier(client, headers)
    prod = _create_product(client, headers, "Rice 25kg Bag", cost=100.0, price=130.0, initial_stock=10.0)

    po = _create_po(
        client,
        headers,
        sup["id"],
        [{"product_id": prod["id"], "quantity_ordered": 50.0, "unit_cost": 110.0}],
    )
    po_id = po["id"]
    po_item_id = po["items"][0]["id"]
    assert po["status"] == "ORDERED"
    assert po["items"][0]["remaining_quantity"] == 50.0

    # 1. Partial receipt: 30 of 50 -> accept
    r1 = client.post(
        f"/api/v1/purchases/orders/{po_id}/receive",
        headers=headers,
        json={
            "notes": "First partial delivery",
            "items": [{"po_item_id": po_item_id, "quantity_received_now": 30.0, "batch_number": "RICE-LOT-1"}],
        },
    )
    assert r1.status_code == 200, r1.text
    p1 = r1.json()
    assert p1["status"] == "PARTIALLY_RECEIVED"
    assert p1["received_date"] is None
    assert p1["items"][0]["quantity_received"] == 30.0
    assert p1["items"][0]["remaining_quantity"] == 20.0
    assert len(p1["receipts"]) == 1
    assert p1["receipts"][0]["items"][0]["quantity_received"] == 30.0
    assert _assert_inventory_invariant(db_session, bid, prod["id"]) == 40.0
    _assert_po_receipt_invariant(db_session, po_id)

    # 2. Excess receipt: already received 30, attempt 21 -> reject 400 with zero partial writes
    r_excess = client.post(
        f"/api/v1/purchases/orders/{po_id}/receive",
        headers=headers,
        json={"items": [{"po_item_id": po_item_id, "quantity_received_now": 21.0}]},
    )
    assert r_excess.status_code == 400
    assert "Over-receiving rejected" in r_excess.json()["detail"]
    assert _assert_inventory_invariant(db_session, bid, prod["id"]) == 40.0
    _assert_po_receipt_invariant(db_session, po_id)
    assert db_session.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id == po_id).count() == 1

    # 3. Complete remaining 20 -> accept and transition to COMPLETED
    r2 = client.post(
        f"/api/v1/purchases/orders/{po_id}/receive",
        headers=headers,
        json={
            "notes": "Final completion delivery",
            "items": [{"po_item_id": po_item_id, "quantity_received_now": 20.0, "batch_number": "RICE-LOT-2"}],
        },
    )
    assert r2.status_code == 200, r2.text
    p2 = r2.json()
    assert p2["status"] == "COMPLETED"
    assert p2["received_date"] is not None
    assert p2["items"][0]["quantity_received"] == 50.0
    assert p2["items"][0]["remaining_quantity"] == 0.0
    assert len(p2["receipts"]) == 2
    assert _assert_inventory_invariant(db_session, bid, prod["id"]) == 60.0
    _assert_po_receipt_invariant(db_session, po_id)

    # Verify WAC: ((10*100) + (30*110) = 4300 / 40 = 107.5) -> ((40*107.5) + (20*110) = 6500 / 60 = 108.33)
    prod_after = client.get(f"/api/v1/products/{prod['id']}", headers=headers).json()
    assert prod_after["purchase_cost"] == 108.33

    # 4. Attempt receive 1 after completion -> reject 400
    r_after = client.post(
        f"/api/v1/purchases/orders/{po_id}/receive",
        headers=headers,
        json={"items": [{"po_item_id": po_item_id, "quantity_received_now": 1.0}]},
    )
    assert r_after.status_code == 400
    assert "COMPLETED" in r_after.json()["detail"]
    assert _assert_inventory_invariant(db_session, bid, prod["id"]) == 60.0


def test_wp02_invalid_quantities_foreign_items_and_status_guards(client: TestClient, db_session):
    h1, bid1, uid1 = _register_owner(client, "wp02_val_a@smartstock.in", "WP02 Val A")
    h2, _bid2, _uid2 = _register_owner(client, "wp02_val_b@smartstock.in", "WP02 Val B")

    sup1 = _create_supplier(client, h1, "Sup A")
    p1 = _create_product(client, h1, "Sugar 1kg", cost=35.0, price=45.0, initial_stock=5.0)
    po1 = _create_po(client, h1, sup1["id"], [{"product_id": p1["id"], "quantity_ordered": 20.0, "unit_cost": 35.0}])
    po2 = _create_po(client, h1, sup1["id"], [{"product_id": p1["id"], "quantity_ordered": 15.0, "unit_cost": 35.0}])

    sup2 = _create_supplier(client, h2, "Sup B")
    p2 = _create_product(client, h2, "Other Tenant Item", cost=20.0, price=30.0)
    po_b = _create_po(client, h2, sup2["id"], [{"product_id": p2["id"], "quantity_ordered": 10.0, "unit_cost": 20.0}])

    # Zero and negative via API -> 422 validation reject
    for bad_qty in (0.0, -5.0):
        resp = client.post(
            f"/api/v1/purchases/orders/{po1['id']}/receive",
            headers=h1,
            json={"items": [{"po_item_id": po1["items"][0]["id"], "quantity_received_now": bad_qty}]},
        )
        assert resp.status_code == 422

    # Service-level non-positive / non-finite check directly
    for bad_svc_qty in (0.0, -3.0, float("nan"), float("inf")):
        bad_payload = POReceiptCreate.model_construct(
            notes=None,
            idempotency_key=None,
            items=[ReceiptItemInput.model_construct(po_item_id=po1["items"][0]["id"], quantity_received_now=bad_svc_qty)],
        )
        raised = False
        try:
            receive_purchase_order_items(db_session, bid1, uid1, po1["id"], bad_payload)
        except HTTPException as exc:
            assert exc.status_code == 400
            raised = True
        assert raised

    # Unknown po_item_id MUST be rejected (not silently skipped leaving empty receipt)
    r_unknown = client.post(
        f"/api/v1/purchases/orders/{po1['id']}/receive",
        headers=h1,
        json={"items": [{"po_item_id": 999999, "quantity_received_now": 5.0}]},
    )
    assert r_unknown.status_code == 400
    assert db_session.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id == po1["id"]).count() == 0

    # Foreign PO item ID belonging to PO #2 inside PO #1 receive request MUST reject cleanly
    r_foreign_po_item = client.post(
        f"/api/v1/purchases/orders/{po1['id']}/receive",
        headers=h1,
        json={"items": [{"po_item_id": po2["items"][0]["id"], "quantity_received_now": 5.0}]},
    )
    assert r_foreign_po_item.status_code == 400
    assert db_session.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id == po1["id"]).count() == 0

    # Cross-tenant isolation: tenant B cannot receive tenant A's PO
    r_cross = client.post(
        f"/api/v1/purchases/orders/{po1['id']}/receive",
        headers=h2,
        json={"items": [{"po_item_id": po1["items"][0]["id"], "quantity_received_now": 5.0}]},
    )
    assert r_cross.status_code == 404

    # DRAFT and CANCELLED PO status rejection
    po_row = db_session.query(PurchaseOrder).filter(PurchaseOrder.id == po2["id"]).first()
    po_row.status = POStatusEnum.CANCELLED
    db_session.commit()
    r_cancel = client.post(
        f"/api/v1/purchases/orders/{po2['id']}/receive",
        headers=h1,
        json={"items": [{"po_item_id": po2["items"][0]["id"], "quantity_received_now": 1.0}]},
    )
    assert r_cancel.status_code == 400
    assert "CANCELLED" in r_cancel.json()["detail"]

    po_row.status = POStatusEnum.DRAFT
    db_session.commit()
    r_draft = client.post(
        f"/api/v1/purchases/orders/{po2['id']}/receive",
        headers=h1,
        json={"items": [{"po_item_id": po2["items"][0]["id"], "quantity_received_now": 1.0}]},
    )
    assert r_draft.status_code == 400
    assert "DRAFT" in r_draft.json()["detail"]

    # Ensure Tenant B still clean
    assert _assert_inventory_invariant(db_session, bid1, p1["id"]) == 5.0
    assert db_session.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id == po_b["id"]).count() == 0


def test_wp02_duplicate_line_split_payload_and_multi_item_atomicity(client: TestClient, db_session):
    headers, bid, _uid = _register_owner(client, "wp02_split@smartstock.in", "WP02 Split Store")
    sup = _create_supplier(client, headers)
    p1 = _create_product(client, headers, "Milk Tetra 1L", cost=50.0, price=65.0)
    p2 = _create_product(client, headers, "Butter 500g", cost=200.0, price=240.0)

    po = _create_po(
        client,
        headers,
        sup["id"],
        [
            {"product_id": p1["id"], "quantity_ordered": 50.0, "unit_cost": 50.0},
            {"product_id": p2["id"], "quantity_ordered": 10.0, "unit_cost": 200.0},
        ],
    )
    item1_id = next(it["id"] for it in po["items"] if it["product_id"] == p1["id"])
    item2_id = next(it["id"] for it in po["items"] if it["product_id"] == p2["id"])

    # 1. Valid split delivery across two expiry lots within ordered 50 (20 + 15 = 35)
    r_split_ok = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "items": [
                {
                    "po_item_id": item1_id,
                    "quantity_received_now": 20.0,
                    "expiry_date": str(date.today() + timedelta(days=30)),
                },
                {
                    "po_item_id": item1_id,
                    "quantity_received_now": 15.0,
                    "expiry_date": str(date.today() + timedelta(days=60)),
                },
                {"po_item_id": item2_id, "quantity_received_now": 10.0, "batch_number": "BUTTER-01"},
            ]
        },
    )
    assert r_split_ok.status_code == 200, r_split_ok.text
    assert r_split_ok.json()["status"] == "PARTIALLY_RECEIVED"
    assert _assert_inventory_invariant(db_session, bid, p1["id"]) == 35.0
    assert _assert_inventory_invariant(db_session, bid, p2["id"]) == 10.0
    _assert_po_receipt_invariant(db_session, po["id"])

    # Verify auto-generated batch numbers are distinct when multiple split lines omit batch_number
    p1_batches = (
        db_session.query(ProductBatch)
        .filter(ProductBatch.business_id == bid, ProductBatch.product_id == p1["id"])
        .all()
    )
    assert len(p1_batches) == 2
    assert len({b.batch_number for b in p1_batches}) == 2

    # 2. Combined excess across duplicate po_item_id lines (10 + 10 = 20 > remaining 15) MUST reject atomically
    r_split_excess = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "items": [
                {"po_item_id": item1_id, "quantity_received_now": 10.0},
                {"po_item_id": item1_id, "quantity_received_now": 10.0},
            ]
        },
    )
    assert r_split_excess.status_code == 400
    assert _assert_inventory_invariant(db_session, bid, p1["id"]) == 35.0
    assert db_session.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id == po["id"]).count() == 1

    # 3. Mixed valid item1 (5) + already-complete item2 (1) MUST reject ALL lines (no partial item1 mutation)
    r_mixed_excess = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "items": [
                {"po_item_id": item1_id, "quantity_received_now": 5.0},
                {"po_item_id": item2_id, "quantity_received_now": 1.0},
            ]
        },
    )
    assert r_mixed_excess.status_code == 400
    assert _assert_inventory_invariant(db_session, bid, p1["id"]) == 35.0
    assert _assert_inventory_invariant(db_session, bid, p2["id"]) == 10.0
    _assert_po_receipt_invariant(db_session, po["id"])


def test_wp02_idempotent_duplicate_receipt_and_concurrent_submissions(client: TestClient, db_session):
    h1, bid1, _ = _register_owner(client, "wp02_idem_a@smartstock.in", "WP02 Idem A")
    h2, bid2, _ = _register_owner(client, "wp02_idem_b@smartstock.in", "WP02 Idem B")

    sup1 = _create_supplier(client, h1)
    p1 = _create_product(client, h1, "Oil 1L", cost=120.0, price=150.0)
    po1 = _create_po(client, h1, sup1["id"], [{"product_id": p1["id"], "quantity_ordered": 50.0, "unit_cost": 120.0}])
    po1_other = _create_po(client, h1, sup1["id"], [{"product_id": p1["id"], "quantity_ordered": 20.0, "unit_cost": 120.0}])
    item1_id = po1["items"][0]["id"]

    sup2 = _create_supplier(client, h2)
    p2 = _create_product(client, h2, "Oil 1L Tenant B", cost=120.0, price=150.0)
    po_b = _create_po(client, h2, sup2["id"], [{"product_id": p2["id"], "quantity_ordered": 30.0, "unit_cost": 120.0}])

    # 1. Sequential duplicate with same idempotency_key -> replayed 200 without doubling stock/receipts
    payload_partial = {
        "notes": "Partial idempotent delivery",
        "idempotency_key": "grn-idem-001",
        "items": [{"po_item_id": item1_id, "quantity_received_now": 30.0, "batch_number": "OIL-01"}],
    }
    first = client.post(f"/api/v1/purchases/orders/{po1['id']}/receive", headers=h1, json=payload_partial)
    second = client.post(f"/api/v1/purchases/orders/{po1['id']}/receive", headers=h1, json=payload_partial)
    assert first.status_code == 200 and second.status_code == 200
    assert second.json()["items"][0]["quantity_received"] == 30.0
    assert len(second.json()["receipts"]) == 1
    assert _assert_inventory_invariant(db_session, bid1, p1["id"]) == 30.0
    _assert_po_receipt_invariant(db_session, po1["id"])

    # 2. Reusing same idempotency_key on a DIFFERENT PO in same tenant -> 409 Conflict
    r_conflict = client.post(
        f"/api/v1/purchases/orders/{po1_other['id']}/receive",
        headers=h1,
        json={
            "idempotency_key": "grn-idem-001",
            "items": [{"po_item_id": po1_other["items"][0]["id"], "quantity_received_now": 5.0}],
        },
    )
    assert r_conflict.status_code == 409
    assert _assert_inventory_invariant(db_session, bid1, p1["id"]) == 30.0

    # 3. Same idempotency_key allowed for a different tenant
    r_other_tenant = client.post(
        f"/api/v1/purchases/orders/{po_b['id']}/receive",
        headers=h2,
        json={
            "idempotency_key": "grn-idem-001",
            "items": [{"po_item_id": po_b["items"][0]["id"], "quantity_received_now": 10.0}],
        },
    )
    assert r_other_tenant.status_code == 200
    assert _assert_inventory_invariant(db_session, bid2, p2["id"]) == 10.0

    # 4. Concurrent 2-thread duplicate submission for exact remaining 20 (completing PO) -> single execution, both 200
    def _thread_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = _thread_get_db
    try:
        conc_payload = {
            "idempotency_key": "grn-conc-final-002",
            "items": [{"po_item_id": item1_id, "quantity_received_now": 20.0, "batch_number": "OIL-02"}],
        }

        def _post_idem(_idx: int):
            with TestClient(app) as tc:
                return tc.post(f"/api/v1/purchases/orders/{po1['id']}/receive", headers=h1, json=conc_payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            c1, c2 = list(pool.map(_post_idem, [1, 2]))

        assert c1.status_code == 200 and c2.status_code == 200, f"{c1.text} | {c2.text}"

        # Replay AGAIN after PO is already COMPLETED -> STILL returns 200 cleanly
        c3 = client.post(f"/api/v1/purchases/orders/{po1['id']}/receive", headers=h1, json=conc_payload)
        assert c3.status_code == 200
        assert c3.json()["status"] == "COMPLETED"

        verify_db = TestingSessionLocal()
        try:
            assert _assert_inventory_invariant(verify_db, bid1, p1["id"]) == 50.0
            _assert_po_receipt_invariant(verify_db, po1["id"])
            assert verify_db.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id == po1["id"]).count() == 2
        finally:
            verify_db.close()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)


def test_wp02_concurrent_receipts_never_exceed_ordered_quantity(client: TestClient):
    headers, bid, _ = _register_owner(client, "wp02_race@smartstock.in", "WP02 Race Store")
    sup = _create_supplier(client, headers)
    prod = _create_product(client, headers, "Toor Dal 1kg", cost=140.0, price=175.0)
    po = _create_po(
        client,
        headers,
        sup["id"],
        [{"product_id": prod["id"], "quantity_ordered": 50.0, "unit_cost": 140.0}],
    )
    item_id = po["items"][0]["id"]

    def _thread_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = _thread_get_db
    try:
        # Three concurrent threads each trying to receive 25 units on a 50-unit PO (no idempotency keys)
        def _race_receive(idx: int):
            with TestClient(app) as tc:
                return tc.post(
                    f"/api/v1/purchases/orders/{po['id']}/receive",
                    headers=headers,
                    json={
                        "notes": f"Concurrent wave #{idx}",
                        "items": [{"po_item_id": item_id, "quantity_received_now": 25.0}],
                    },
                )

        with ThreadPoolExecutor(max_workers=3) as pool:
            responses = list(pool.map(_race_receive, [1, 2, 3]))

        ok = [r for r in responses if r.status_code == 200]
        rejected = [r for r in responses if r.status_code == 400]
        assert len(ok) == 2, f"Expected 2 accepted and 1 rejected, got {[r.status_code for r in responses]}"
        assert len(rejected) == 1

        verify_db = TestingSessionLocal()
        try:
            assert _assert_inventory_invariant(verify_db, bid, prod["id"]) == 50.0
            _assert_po_receipt_invariant(verify_db, po["id"])
            po_row = verify_db.query(PurchaseOrder).filter(PurchaseOrder.id == po["id"]).first()
            assert po_row.status == POStatusEnum.COMPLETED
            receipts = (
                verify_db.query(PurchaseReceipt)
                .filter(PurchaseReceipt.purchase_order_id == po["id"])
                .order_by(PurchaseReceipt.id.asc())
                .all()
            )
            assert len(receipts) == 2
            assert len({r.receipt_number for r in receipts}) == 2
        finally:
            verify_db.close()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)


def test_wp02_transaction_rollback_failure_injection_and_session_recovery(
    client: TestClient,
    db_session,
    monkeypatch,
):
    headers, bid, _ = _register_owner(client, "wp02_rollback@smartstock.in", "WP02 Rollback Store")
    sup = _create_supplier(client, headers)
    p1 = _create_product(client, headers, "Tea 500g", cost=40.0, price=60.0, initial_stock=10.0)
    p2 = _create_product(client, headers, "Coffee 200g", cost=70.0, price=100.0, initial_stock=5.0)

    po = _create_po(
        client,
        headers,
        sup["id"],
        [
            {"product_id": p1["id"], "quantity_ordered": 10.0, "unit_cost": 60.0},
            {"product_id": p2["id"], "quantity_ordered": 10.0, "unit_cost": 80.0},
        ],
    )
    it1 = next(it["id"] for it in po["items"] if it["product_id"] == p1["id"])
    it2 = next(it["id"] for it in po["items"] if it["product_id"] == p2["id"])

    import app.services.purchase_service as po_svc_mod

    orig_add_batch = po_svc_mod.add_batch_stock
    calls = {"n": 0}

    def _boom_on_second_line(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("Injected mid-receipt DB/service failure")
        return orig_add_batch(*args, **kwargs)

    monkeypatch.setattr(po_svc_mod, "add_batch_stock", _boom_on_second_line)
    raised = False
    try:
        client.post(
            f"/api/v1/purchases/orders/{po['id']}/receive",
            headers=headers,
            json={
                "idempotency_key": "grn-rollback-key",
                "items": [
                    {"po_item_id": it1, "quantity_received_now": 10.0, "batch_number": "TEA-NEW"},
                    {"po_item_id": it2, "quantity_received_now": 10.0, "batch_number": "COFFEE-NEW"},
                ],
            },
        )
    except RuntimeError:
        raised = True
    monkeypatch.setattr(po_svc_mod, "add_batch_stock", orig_add_batch)
    assert raised is True

    # Item 1 stock, WAC, batch, movement, receipt, and PO status MUST be completely rolled back
    assert _assert_inventory_invariant(db_session, bid, p1["id"]) == 10.0
    assert _assert_inventory_invariant(db_session, bid, p2["id"]) == 5.0
    p1_after = client.get(f"/api/v1/products/{p1['id']}", headers=headers).json()
    assert p1_after["purchase_cost"] == 40.0  # WAC did NOT stay at 50.0
    assert db_session.query(PurchaseReceipt).filter(PurchaseReceipt.purchase_order_id == po["id"]).count() == 0
    assert (
        db_session.query(StockMovement)
        .filter(
            StockMovement.business_id == bid,
            StockMovement.movement_type == MovementTypeEnum.PURCHASE_RECEIVE,
        )
        .count()
        == 0
    )

    # Session recovery: retrying the exact same payload + idempotency key after failure now succeeds cleanly!
    ok_resp = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "idempotency_key": "grn-rollback-key",
            "items": [
                {"po_item_id": it1, "quantity_received_now": 10.0, "batch_number": "TEA-NEW"},
                {"po_item_id": it2, "quantity_received_now": 10.0, "batch_number": "COFFEE-NEW"},
            ],
        },
    )
    assert ok_resp.status_code == 200, ok_resp.text
    assert ok_resp.json()["status"] == "COMPLETED"
    assert _assert_inventory_invariant(db_session, bid, p1["id"]) == 20.0
    assert _assert_inventory_invariant(db_session, bid, p2["id"]) == 15.0
    _assert_po_receipt_invariant(db_session, po["id"])


def test_wp02_legacy_unbatched_consistency_recommendations_and_sqlite_upgrade(
    client: TestClient,
    db_session,
    tmp_path,
):
    headers, bid, _ = _register_owner(client, "wp02_compat@smartstock.in", "WP02 Compat Store")
    sup = _create_supplier(client, headers)

    # Create product with 0 initial_stock via API, then simulate pre-WP-01 legacy unbatched stock=12.0 directly
    prod = _create_product(client, headers, "Atta 5kg Legacy", cost=200.0, price=240.0, initial_stock=0.0, supplier_id=sup["id"])
    db_prod = db_session.query(Product).filter(Product.id == prod["id"]).first()
    db_prod.current_stock = 12.0
    db_session.commit()

    # Convert-to-PO recommendation endpoint works cleanly with updated POOut schema
    conv_resp = client.post(
        "/api/v1/recommendations/convert-to-po",
        headers=headers,
        json={"supplier_id": sup["id"], "items": [{"product_id": prod["id"], "quantity": 8.0}]},
    )
    assert conv_resp.status_code == 200, conv_resp.text
    po = conv_resp.json()
    assert po["status"] == "ORDERED"
    assert po["receipts"] == []

    # Recommendations endpoint reflects 8.0 incoming pending stock (and 12 + 8 = 20 effective stock)
    recs_before = client.get("/api/v1/recommendations/?all_items=true", headers=headers).json()
    atta_before = next(r for r in recs_before if r["product_id"] == prod["id"])
    assert atta_before["incoming_po_stock"] == 8.0
    assert atta_before["effective_stock"] == 20.0

    # Receiving 8.0 materializes UNBATCHED-OPENING (12.0) + PO batch (8.0) -> 20.0 consistent batch sum
    recv_resp = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={"items": [{"po_item_id": po["items"][0]["id"], "quantity_received_now": 8.0, "batch_number": "ATTA-NEW"}]},
    )
    assert recv_resp.status_code == 200, recv_resp.text
    assert recv_resp.json()["status"] == "COMPLETED"
    assert _assert_inventory_invariant(db_session, bid, prod["id"]) == 20.0

    recs_after = client.get("/api/v1/recommendations/?all_items=true", headers=headers).json()
    atta_after = next(r for r in recs_after if r["product_id"] == prod["id"])
    assert atta_after["incoming_po_stock"] == 0.0
    assert atta_after["effective_stock"] == 20.0

    # Verify SQLite migration compatibility on an isolated pre-WP-02 temporary database file
    legacy_db_path = tmp_path / "legacy_wp02_upgrade.db"
    con = sqlite3.connect(str(legacy_db_path))
    con.executescript(
        """
        CREATE TABLE businesses (id INTEGER PRIMARY KEY, name TEXT);
        CREATE TABLE purchase_orders (id INTEGER PRIMARY KEY, business_id INTEGER NOT NULL, po_number TEXT NOT NULL);
        CREATE TABLE purchase_receipts (
            id INTEGER PRIMARY KEY,
            purchase_order_id INTEGER NOT NULL,
            receipt_number TEXT NOT NULL,
            received_date DATE,
            notes TEXT,
            created_by_user_id INTEGER,
            created_at DATETIME
        );
        INSERT INTO businesses (id, name) VALUES (7, 'Legacy Shop');
        INSERT INTO purchase_orders (id, business_id, po_number) VALUES (10, 7, 'PO-2026-00001');
        INSERT INTO purchase_receipts (id, purchase_order_id, receipt_number) VALUES (1, 10, 'RCP-PO-2026-00001-01');
        """
    )
    con.commit()
    con.close()

    iso_engine = create_engine(f"sqlite:///{legacy_db_path.as_posix()}", connect_args={"check_same_thread": False})
    try:
        with iso_engine.begin() as conn:
            cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(purchase_receipts)")}
            if "business_id" not in cols:
                conn.exec_driver_sql("ALTER TABLE purchase_receipts ADD COLUMN business_id INTEGER REFERENCES businesses(id) ON DELETE CASCADE")
                conn.exec_driver_sql(
                    "UPDATE purchase_receipts SET business_id = ("
                    "SELECT business_id FROM purchase_orders WHERE purchase_orders.id = purchase_receipts.purchase_order_id"
                    ") WHERE business_id IS NULL"
                )
            if "idempotency_key" not in cols:
                conn.exec_driver_sql("ALTER TABLE purchase_receipts ADD COLUMN idempotency_key VARCHAR(120)")
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_purchase_receipt_idempotency "
                "ON purchase_receipts (business_id, idempotency_key)"
            )
            conn.exec_driver_sql(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_po_receipt_number "
                "ON purchase_receipts (purchase_order_id, receipt_number)"
            )
            PurchaseReceiptItem.__table__.create(bind=conn, checkfirst=True)
            row = conn.execute(text("SELECT id, business_id, receipt_number, idempotency_key FROM purchase_receipts WHERE id = 1")).fetchone()
            assert tuple(row) == (1, 7, "RCP-PO-2026-00001-01", None)
    finally:
        iso_engine.dispose()
