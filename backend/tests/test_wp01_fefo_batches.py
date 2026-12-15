from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from fastapi.testclient import TestClient

from app.database import get_db
from app.main import app
from app.models.inventory import MovementTypeEnum, StockMovement
from app.models.invoice import Invoice, InvoiceItemBatchAllocation, SalesReturn
from app.models.product import Product, ProductBatch
from tests.conftest import TestingSessionLocal


def _auth_headers(client: TestClient, email: str, biz_name: str):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "Password123!",
            "full_name": "FEFO Tester",
            "business_name": biz_name,
            "city": "Haveri",
        },
    )
    assert reg.status_code == 200, reg.text
    data = reg.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data["business_id"]


def _assert_batch_aggregate_invariant(db_session, business_id: int, product_id: int) -> float:
    db_session.expire_all()
    product = db_session.query(Product).filter(
        Product.id == product_id, Product.business_id == business_id
    ).first()
    assert product is not None
    batches = db_session.query(ProductBatch).filter(
        ProductBatch.business_id == business_id,
        ProductBatch.product_id == product_id,
        ProductBatch.is_active == True,
    ).all()
    active_sum = round(sum(float(b.quantity) for b in batches), 4)
    assert round(float(product.current_stock), 4) == active_sum, (
        f"Aggregate stock ({product.current_stock}) != active batch sum ({active_sum})"
    )
    return active_sum


def test_wp01_single_batch_deduction_and_invariant(client: TestClient, db_session):
    headers, bid = _auth_headers(client, "wp01_single@smartstock.in", "WP01 Single Store")
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Milk 500ml",
            "selling_price": 30.0,
            "purchase_cost": 22.0,
            "initial_stock": 12.0,
            "batch_number": "MLK-001",
            "expiry_date": str(date.today() + timedelta(days=5)),
        },
    ).json()
    pid = prod["id"]

    inv = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 4.0, "unit_price": 30.0}]},
    )
    assert inv.status_code == 200, inv.text
    inv_id = inv.json()["id"]

    _assert_batch_aggregate_invariant(db_session, bid, pid)
    batches = client.get(f"/api/v1/inventory/batches?product_id={pid}", headers=headers).json()
    assert len(batches) == 1
    assert batches[0]["quantity"] == 8.0

    allocs = db_session.query(InvoiceItemBatchAllocation).filter(
        InvoiceItemBatchAllocation.invoice_id == inv_id
    ).all()
    assert len(allocs) == 1
    assert allocs[0].quantity_allocated == 4.0


def test_wp01_fefo_multiple_expiry_and_undated_order(client: TestClient, db_session):
    headers, bid = _auth_headers(client, "wp01_fefo@smartstock.in", "WP01 FEFO Store")
    # Undated opening stock of 5 units first
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Curd Cup 200g",
            "selling_price": 25.0,
            "purchase_cost": 18.0,
            "initial_stock": 5.0,
        },
    ).json()
    pid = prod["id"]
    sup = client.post("/api/v1/suppliers/", headers=headers, json={"name": "Dairy Co"}).json()
    po = client.post(
        "/api/v1/purchases/orders",
        headers=headers,
        json={
            "supplier_id": sup["id"],
            "items": [{"product_id": pid, "quantity_ordered": 15.0, "unit_cost": 18.0}],
        },
    ).json()
    po_item_id = po["items"][0]["id"]

    # Receive two dated batches: later expiry (10d) first, earlier expiry (3d) second
    later_exp = date.today() + timedelta(days=10)
    earlier_exp = date.today() + timedelta(days=3)
    rcp = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "items": [
                {
                    "po_item_id": po_item_id,
                    "quantity_received_now": 6.0,
                    "batch_number": "CURD-LATER",
                    "expiry_date": str(later_exp),
                },
            ]
        },
    )
    assert rcp.status_code == 200, rcp.text
    rcp2 = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "items": [
                {
                    "po_item_id": po_item_id,
                    "quantity_received_now": 4.0,
                    "batch_number": "CURD-EARLIER",
                    "expiry_date": str(earlier_exp),
                },
            ]
        },
    )
    assert rcp2.status_code == 200, rcp2.text

    # Total = 5 (undated) + 6 (later) + 4 (earlier) = 15
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 15.0

    # Sell 12 units -> MUST take 4 from CURD-EARLIER, 6 from CURD-LATER, then 2 from OPENING-STOCK
    sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 12.0, "unit_price": 25.0}]},
    )
    assert sale.status_code == 200, sale.text
    inv_id = sale.json()["id"]

    _assert_batch_aggregate_invariant(db_session, bid, pid)
    batches = {
        b["batch_number"]: b["quantity"]
        for b in client.get(f"/api/v1/inventory/batches?product_id={pid}", headers=headers).json()
    }
    assert batches["CURD-EARLIER"] == 0.0
    assert batches["CURD-LATER"] == 0.0
    assert batches["OPENING-STOCK"] == 3.0

    # Verify movement trace recorded batch_ids
    mvs = db_session.query(StockMovement).filter(
        StockMovement.business_id == bid,
        StockMovement.reference_id == sale.json()["invoice_number"],
    ).all()
    assert len(mvs) == 3
    assert all(m.batch_id is not None for m in mvs)

    # Cancel invoice -> exact 4, 6, 2 restored back onto original batches!
    cancel = client.post(
        f"/api/v1/invoices/{inv_id}/cancel",
        headers=headers,
        json={"reason": "Customer cancelled full FEFO bill"},
    )
    assert cancel.status_code == 200, cancel.text
    _assert_batch_aggregate_invariant(db_session, bid, pid)
    batches_after = {
        b["batch_number"]: b["quantity"]
        for b in client.get(f"/api/v1/inventory/batches?product_id={pid}", headers=headers).json()
    }
    assert batches_after["CURD-EARLIER"] == 4.0
    assert batches_after["CURD-LATER"] == 6.0
    assert batches_after["OPENING-STOCK"] == 5.0


def test_wp01_expired_batch_excluded_and_wastage_disposal(client: TestClient, db_session):
    headers, bid = _auth_headers(client, "wp01_exp@smartstock.in", "WP01 Expiry Store")
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Paneer 200g",
            "selling_price": 90.0,
            "purchase_cost": 65.0,
            "initial_stock": 0.0,
        },
    ).json()
    pid = prod["id"]

    # Receive/add 5 expired units + 3 non-expired units directly
    sup = client.post("/api/v1/suppliers/", headers=headers, json={"name": "Fresh Supplier"}).json()
    po = client.post(
        "/api/v1/purchases/orders",
        headers=headers,
        json={"supplier_id": sup["id"], "items": [{"product_id": pid, "quantity_ordered": 8.0, "unit_cost": 65.0}]},
    ).json()
    client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "items": [
                {
                    "po_item_id": po["items"][0]["id"],
                    "quantity_received_now": 5.0,
                    "batch_number": "PNR-EXPIRED",
                    "expiry_date": str(date.today() - timedelta(days=2)),
                },
                {
                    "po_item_id": po["items"][0]["id"],
                    "quantity_received_now": 3.0,
                    "batch_number": "PNR-VALID",
                    "expiry_date": str(date.today() + timedelta(days=4)),
                },
            ]
        },
    )

    # Product listing reflects saleable=3, expired=5
    p_info = client.get(f"/api/v1/products/{pid}", headers=headers).json()
    assert p_info["current_stock"] == 8.0
    assert p_info["saleable_stock"] == 3.0
    assert p_info["expired_stock"] == 5.0

    # Selling 4 MUST FAIL because only 3 are non-expired!
    bad_sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 4.0, "unit_price": 90.0}]},
    )
    assert bad_sale.status_code == 400
    assert "non-expired" in bad_sale.json()["detail"].lower()

    # Duplicate-line invoice totaling 4 on same product (2 + 2) MUST ALSO FAIL!
    dup_line_sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "items": [
                {"product_id": pid, "quantity": 2.0, "unit_price": 90.0},
                {"product_id": pid, "quantity": 2.0, "unit_price": 90.0},
            ]
        },
    )
    assert dup_line_sale.status_code == 400

    # Selling 2 succeeds and deducts strictly from PNR-VALID
    good_sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 2.0, "unit_price": 90.0}]},
    )
    assert good_sale.status_code == 200
    batches = {
        b["batch_number"]: b
        for b in client.get(f"/api/v1/inventory/batches?product_id={pid}", headers=headers).json()
    }
    assert batches["PNR-VALID"]["quantity"] == 1.0
    assert batches["PNR-EXPIRED"]["quantity"] == 5.0

    # Dispose expired batch via DAMAGE_WASTAGE
    wastage = client.post(
        "/api/v1/inventory/adjust",
        headers=headers,
        json={
            "product_id": pid,
            "quantity_change": -5.0,
            "movement_type": MovementTypeEnum.DAMAGE_WASTAGE.value,
            "batch_id": batches["PNR-EXPIRED"]["id"],
            "reason": "Expired stock disposed safely",
        },
    )
    assert wastage.status_code == 200, wastage.text
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 1.0


def test_wp01_sales_return_restoration_and_legacy_reconciliation(client: TestClient, db_session):
    headers, bid = _auth_headers(client, "wp01_ret@smartstock.in", "WP01 Return Store")
    # Create product with 0 stock, then manually simulate legacy unbatched DB stock (no ProductBatch rows)
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={"name": "Jaggery 1kg", "selling_price": 60.0, "purchase_cost": 40.0, "initial_stock": 0.0},
    ).json()
    pid = prod["id"]
    p_row = db_session.query(Product).filter(Product.id == pid).first()
    p_row.current_stock = 10.0
    db_session.commit()

    # Sale on legacy unbatched stock triggers automatic UNBATCHED-OPENING backfill + FEFO deduction
    sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 6.0, "unit_price": 60.0}]},
    )
    assert sale.status_code == 200, sale.text
    inv_id = sale.json()["id"]
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 4.0

    # Partial sales return of 2 units restocked -> 6.0 units remaining
    ret1 = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv_id,
            "reason": "Customer returned 2 extra packs",
            "items": [{"product_id": pid, "quantity": 2.0, "restock_inventory": "YES"}],
        },
    )
    assert ret1.status_code == 200, ret1.text
    assert ret1.json()["refund_amount"] == 120.0
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 6.0

    # Damaged return of 1 unit (NO restock) -> stock stays 6.0, refund 60.0
    ret2 = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv_id,
            "reason": "1 pack opened",
            "items": [{"product_id": pid, "quantity": 1.0, "restock_inventory": "NO"}],
        },
    )
    assert ret2.status_code == 200, ret2.text
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 6.0

    # Attempting to return 4 more (already returned 3 of 6) MUST FAIL
    over_ret = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv_id,
            "reason": "Over-return attempt",
            "items": [{"product_id": pid, "quantity": 4.0, "restock_inventory": "YES"}],
        },
    )
    assert over_ret.status_code == 400


def test_wp01_concurrent_sales_never_oversell_or_break_batch_sum():
    def _thread_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    prev_overrides = dict(app.dependency_overrides)
    app.dependency_overrides[get_db] = _thread_get_db
    try:
        with TestClient(app) as c:
            headers, bid = _auth_headers(c, "wp01_conc@smartstock.in", "WP01 Concurrent Store")
            prod = c.post(
                "/api/v1/products/",
                headers=headers,
                json={
                    "name": "Ghee Tin 500ml",
                    "selling_price": 350.0,
                    "purchase_cost": 280.0,
                    "initial_stock": 10.0,
                    "batch_number": "GHEE-01",
                    "expiry_date": str(date.today() + timedelta(days=30)),
                },
            ).json()
            pid = prod["id"]

            def _place_sale(idx: int):
                with TestClient(app) as tc:
                    return tc.post(
                        "/api/v1/invoices/",
                        headers=headers,
                        json={"items": [{"product_id": pid, "quantity": 6.0, "unit_price": 350.0}]},
                    )

            with ThreadPoolExecutor(max_workers=2) as pool:
                r1, r2 = list(pool.map(_place_sale, [1, 2]))

            codes = sorted([r1.status_code, r2.status_code])
            assert codes == [200, 400], f"Expected [200, 400] under concurrent stock contention, got {[r1.status_code, r2.status_code]}: {r1.text} | {r2.text}"

            verify_db = TestingSessionLocal()
            try:
                assert _assert_batch_aggregate_invariant(verify_db, bid, pid) == 4.0
            finally:
                verify_db.close()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)


def test_wp01_d4_damaged_return_then_cancel_no_double_restock(client: TestClient, db_session):
    headers, bid = _auth_headers(client, "wp01_d4@smartstock.in", "WP01 D4 Store")
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Bread Loaf",
            "selling_price": 40.0,
            "purchase_cost": 25.0,
            "initial_stock": 5.0,
            "batch_number": "BRD-D4",
            "expiry_date": str(date.today() + timedelta(days=7)),
        },
    ).json()
    pid = prod["id"]

    # Sell 5 units (inventory becomes 0)
    sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 5.0, "unit_price": 40.0}]},
    )
    assert sale.status_code == 200, sale.text
    inv_id = sale.json()["id"]
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 0.0

    # Customer returns 2 damaged units (restock_inventory="NO") -> stock MUST remain 0
    dmg_ret = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv_id,
            "reason": "2 loaves damaged in transit",
            "idempotency_key": "ret-d4-dmg-01",
            "items": [{"product_id": pid, "quantity": 2.0, "restock_inventory": "NO"}],
        },
    )
    assert dmg_ret.status_code == 200, dmg_ret.text
    assert dmg_ret.json()["refund_amount"] == 80.0
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 0.0

    # Cancel remaining invoice -> MUST ONLY restock the 3 unreturned units, NOT the 2 damaged ones!
    cancel = client.post(
        f"/api/v1/invoices/{inv_id}/cancel",
        headers=headers,
        json={"reason": "Customer cancelled remainder"},
    )
    assert cancel.status_code == 200, cancel.text
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 3.0
    batches = client.get(f"/api/v1/inventory/batches?product_id={pid}", headers=headers).json()
    assert len(batches) == 1
    assert batches[0]["batch_number"] == "BRD-D4"
    assert batches[0]["quantity"] == 3.0


def test_wp01_d5_multiline_same_sku_partial_returns_preserve_original_batches(client: TestClient, db_session):
    headers, bid = _auth_headers(client, "wp01_d5@smartstock.in", "WP01 D5 Store")
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={"name": "Butter 100g", "selling_price": 55.0, "purchase_cost": 40.0, "initial_stock": 0.0},
    ).json()
    pid = prod["id"]
    sup = client.post("/api/v1/suppliers/", headers=headers, json={"name": "Butter Supplier"}).json()
    po = client.post(
        "/api/v1/purchases/orders",
        headers=headers,
        json={"supplier_id": sup["id"], "items": [{"product_id": pid, "quantity_ordered": 11.0, "unit_cost": 40.0}]},
    ).json()
    client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={
            "items": [
                {
                    "po_item_id": po["items"][0]["id"],
                    "quantity_received_now": 5.0,
                    "batch_number": "BTR-EARLY",
                    "expiry_date": str(date.today() + timedelta(days=3)),
                },
                {
                    "po_item_id": po["items"][0]["id"],
                    "quantity_received_now": 6.0,
                    "batch_number": "BTR-LATE",
                    "expiry_date": str(date.today() + timedelta(days=15)),
                },
            ]
        },
    )

    # Bill ONE invoice with TWO line items for the SAME SKU (4 + 5 = 9 units)
    # FEFO allocation puts BTR-EARLY(4) on line 1, and BTR-EARLY(1) + BTR-LATE(4) on line 2 -> leaving BTR-LATE=2
    sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "items": [
                {"product_id": pid, "quantity": 4.0, "unit_price": 55.0},
                {"product_id": pid, "quantity": 5.0, "unit_price": 55.0},
            ]
        },
    )
    assert sale.status_code == 200, sale.text
    inv_id = sale.json()["id"]
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 2.0

    # Partial return #1 (3 units YES) -> restores 3 onto BTR-LATE (still 2 + 3 = 5)
    r1 = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv_id,
            "reason": "Partial return batch 1",
            "idempotency_key": "ret-d5-01",
            "items": [{"product_id": pid, "quantity": 3.0, "restock_inventory": "YES"}],
        },
    )
    assert r1.status_code == 200, r1.text
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 5.0

    # Partial return #2 (4 units YES) -> MUST cascade across remaining line 2 (1 BTR-LATE + 1 BTR-EARLY) onto line 1 (2 BTR-EARLY)
    # ZERO synthetic RETURN-* batches may be created!
    r2 = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv_id,
            "reason": "Partial return cascade to line 1",
            "idempotency_key": "ret-d5-02",
            "items": [{"product_id": pid, "quantity": 4.0, "restock_inventory": "YES"}],
        },
    )
    assert r2.status_code == 200, r2.text
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 9.0

    batches = {
        b["batch_number"]: b["quantity"]
        for b in client.get(f"/api/v1/inventory/batches?product_id={pid}", headers=headers).json()
    }
    assert set(batches.keys()) == {"BTR-EARLY", "BTR-LATE"}, f"Unexpected synthetic batches created: {batches}"
    assert batches["BTR-LATE"] == 6.0
    assert batches["BTR-EARLY"] == 3.0


def test_wp01_d7_sales_return_idempotency_sequential_and_concurrent(client: TestClient, db_session):
    headers, bid = _auth_headers(client, "wp01_d7@smartstock.in", "WP01 D7 Store")
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={"name": "Honey Jar 500g", "selling_price": 200.0, "purchase_cost": 140.0, "initial_stock": 10.0},
    ).json()
    pid = prod["id"]

    inv1 = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 5.0, "unit_price": 200.0}]},
    ).json()
    inv2 = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": pid, "quantity": 2.0, "unit_price": 200.0}]},
    ).json()
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 3.0

    # Sequential duplicate partial return -> MUST return exact same return_number, no double restock!
    payload = {
        "invoice_id": inv1["id"],
        "reason": "Customer returned 2 jars",
        "idempotency_key": "seq-ret-key-001",
        "items": [{"product_id": pid, "quantity": 2.0, "restock_inventory": "YES"}],
    }
    first = client.post("/api/v1/invoices/returns", headers=headers, json=payload)
    second = client.post("/api/v1/invoices/returns", headers=headers, json=payload)
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["return_number"] == second.json()["return_number"]
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 5.0

    # Reusing the same idempotency_key against a DIFFERENT invoice MUST fail with 409 Conflict
    mismatch = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": inv2["id"],
            "reason": "Different invoice same key",
            "idempotency_key": "seq-ret-key-001",
            "items": [{"product_id": pid, "quantity": 1.0, "restock_inventory": "YES"}],
        },
    )
    assert mismatch.status_code == 409

    # Full return of inv2 with idempotency_key marks inv2 REFUNDED, yet idempotent retry MUST still succeed (200)
    full_payload = {
        "invoice_id": inv2["id"],
        "reason": "Full return inv2",
        "idempotency_key": "full-ret-key-002",
        "items": [{"product_id": pid, "quantity": 2.0, "restock_inventory": "YES"}],
    }
    f1 = client.post("/api/v1/invoices/returns", headers=headers, json=full_payload)
    f2 = client.post("/api/v1/invoices/returns", headers=headers, json=full_payload)
    assert f1.status_code == 200 and f2.status_code == 200
    assert f1.json()["id"] == f2.json()["id"]
    assert _assert_batch_aggregate_invariant(db_session, bid, pid) == 7.0

    # Concurrent 2-thread duplicate partial return on inv1 with a fresh key MUST execute exactly once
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
            "invoice_id": inv1["id"],
            "reason": "Concurrent duplicate partial return",
            "idempotency_key": "conc-ret-key-003",
            "items": [{"product_id": pid, "quantity": 1.0, "restock_inventory": "YES"}],
        }

        def _submit_return(_idx: int):
            with TestClient(app) as tc:
                return tc.post("/api/v1/invoices/returns", headers=headers, json=conc_payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            c1, c2 = list(pool.map(_submit_return, [1, 2]))

        assert c1.status_code == 200 and c2.status_code == 200, f"{c1.text} | {c2.text}"
        assert c1.json()["id"] == c2.json()["id"]
        assert c1.json()["return_number"] == c2.json()["return_number"]

        verify_db = TestingSessionLocal()
        try:
            assert _assert_batch_aggregate_invariant(verify_db, bid, pid) == 8.0
            ret_rows = verify_db.query(SalesReturn).filter(
                SalesReturn.business_id == bid,
                SalesReturn.idempotency_key == "conc-ret-key-003",
            ).all()
            assert len(ret_rows) == 1
        finally:
            verify_db.close()
    finally:
        app.dependency_overrides.clear()
        app.dependency_overrides.update(prev_overrides)


def test_wp01_d9_transaction_rollback_failure_injection_and_session_recovery(client: TestClient, db_session, monkeypatch):
    headers, bid = _auth_headers(client, "wp01_d9@smartstock.in", "WP01 D9 Store")

    # Part A: Reconciliation failure injection (item 1 valid variance, item 2 fails expired check)
    p1 = client.post(
        "/api/v1/products/",
        headers=headers,
        json={"name": "Salt 1kg", "selling_price": 20.0, "purchase_cost": 12.0, "initial_stock": 10.0},
    ).json()
    p2 = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Expired Yogurt",
            "selling_price": 30.0,
            "purchase_cost": 20.0,
            "initial_stock": 5.0,
            "batch_number": "YOG-OLD",
            "expiry_date": str(date.today() - timedelta(days=1)),
        },
    ).json()

    sess = client.post("/api/v1/reconciliation/sessions", headers=headers, json={"notes": "Rollback test"}).json()
    client.post(
        f"/api/v1/reconciliation/sessions/{sess['id']}/count",
        headers=headers,
        json={"product_id": p1["id"], "counted_quantity": 7.0, "reason_code": "COUNT_DIFF"},
    )
    client.post(
        f"/api/v1/reconciliation/sessions/{sess['id']}/count",
        headers=headers,
        json={"product_id": p2["id"], "counted_quantity": 2.0, "reason_code": "AUDIT"},
    )

    fail_appr = client.post(f"/api/v1/reconciliation/sessions/{sess['id']}/approve", headers=headers)
    assert fail_appr.status_code == 400
    # Verify Item 1 was completely rolled back (still 10.0) & shared session still healthy
    assert _assert_batch_aggregate_invariant(db_session, bid, p1["id"]) == 10.0
    assert _assert_batch_aggregate_invariant(db_session, bid, p2["id"]) == 5.0
    sess_detail = client.get(f"/api/v1/reconciliation/sessions/{sess['id']}", headers=headers)
    assert sess_detail.status_code == 200
    assert sess_detail.json()["session"]["status"] == "IN_PROGRESS"

    # Part B: Multi-item create_sale_invoice mid-operation failure injection after Item 1 deducted
    import app.services.billing_service as billing_mod

    orig_deduct = billing_mod.deduct_batches_fefo
    calls = {"n": 0}

    def _boom_on_second(*args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("Injected failure on second invoice line")
        return orig_deduct(*args, **kwargs)

    # Make p2 hold 5 valid units so pre-check passes and Item 2 reaches deduct_batches_fefo
    p2_valid = client.post(
        "/api/v1/products/",
        headers=headers,
        json={"name": "Spice Mix", "selling_price": 50.0, "purchase_cost": 30.0, "initial_stock": 8.0},
    ).json()
    cust = client.post("/api/v1/customers/", headers=headers, json={"name": "Mohan", "phone": "9000011111"}).json()

    monkeypatch.setattr(billing_mod, "deduct_batches_fefo", _boom_on_second)
    raised = False
    try:
        client.post(
            "/api/v1/invoices/",
            headers=headers,
            json={
                "customer_id": cust["id"],
                "payment_method": "CREDIT",
                "items": [
                    {"product_id": p1["id"], "quantity": 3.0, "unit_price": 20.0},
                    {"product_id": p2_valid["id"], "quantity": 2.0, "unit_price": 50.0},
                ],
            },
        )
    except RuntimeError:
        raised = True
    monkeypatch.setattr(billing_mod, "deduct_batches_fefo", orig_deduct)
    assert raised is True

    # Both p1 and p2_valid stocks/batches and customer balance MUST remain cleanly rolled back
    assert _assert_batch_aggregate_invariant(db_session, bid, p1["id"]) == 10.0
    assert _assert_batch_aggregate_invariant(db_session, bid, p2_valid["id"]) == 8.0
    cust_after = client.get("/api/v1/customers/", headers=headers).json()
    assert cust_after[0]["outstanding_balance"] == 0.0

    # Session recovery verification: a normal sale & sync push both work right after failed injection
    ok_sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={"items": [{"product_id": p1["id"], "quantity": 2.0, "unit_price": 20.0}]},
    )
    assert ok_sale.status_code == 200, ok_sale.text
    assert _assert_batch_aggregate_invariant(db_session, bid, p1["id"]) == 8.0

    # Part C: Offline sync batch where item 1 fails (insufficient stock) and item 2 MUST succeed cleanly
    sync_resp = client.post(
        "/api/v1/sync/push",
        headers=headers,
        json={
            "items": [
                {
                    "client_uuid": "sync-fail-item-1",
                    "action_type": "CREATE_INVOICE",
                    "payload": {"items": [{"product_id": p1["id"], "quantity": 999.0, "unit_price": 20.0}]},
                    "created_at_client": "2026-12-09T10:00:00",
                },
                {
                    "client_uuid": "sync-pass-item-2",
                    "action_type": "CREATE_INVOICE",
                    "payload": {"items": [{"product_id": p2_valid["id"], "quantity": 2.0, "unit_price": 50.0}]},
                    "created_at_client": "2026-12-09T10:01:00",
                },
            ]
        },
    )
    assert sync_resp.status_code == 200, sync_resp.text
    sr = sync_resp.json()
    assert sr["failed_count"] == 1 and sr["processed_count"] == 1
    assert _assert_batch_aggregate_invariant(db_session, bid, p1["id"]) == 8.0
    assert _assert_batch_aggregate_invariant(db_session, bid, p2_valid["id"]) == 6.0

