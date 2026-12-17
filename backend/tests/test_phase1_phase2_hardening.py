import io
import zipfile
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.models.anomaly import AnomalyAlert
from app.models.customer import Customer
from app.models.invoice import Invoice
from app.models.product import Product
from app.smartstock_ai.chat_formatter import _try_safe_math
from app.smartstock_ai.documents.document_engine import _read_xlsx_rows, extract_and_match_document
from app.smartstock_ai.security.guard import get_role_tool_partition, is_tool_allowed
from app.smartstock_ai.tools.write_tools import build_purchase_order_approval_draft
from app.dependencies import TenantContext
from app.models.business import Business, BusinessMembership
from app.models.user import User


def _register_store(client: TestClient, email: str, biz_name: str):
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPass123!",
            "full_name": f"Owner {biz_name}",
            "business_name": biz_name,
            "city": "Haveri",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data


def _invite_and_accept_staff(
    client: TestClient,
    owner_headers: dict,
    *,
    email: str,
    full_name: str,
    role: str = "CASHIER",
) -> dict:
    inv = client.post(
        "/api/v1/businesses/staff",
        headers=owner_headers,
        json={"email": email, "full_name": full_name, "role": role},
    )
    assert inv.status_code in (200, 201), inv.text
    token = inv.json()["invite_token"]
    acc = client.post(
        "/api/v1/auth/invitations/accept",
        json={"token": token, "full_name": full_name, "password": "CashierPass123!"},
    )
    assert acc.status_code == 200, acc.text
    return {"Authorization": f"Bearer {acc.json()['access_token']}"}


def test_cross_tenant_product_fk_idor_rejected(client: TestClient):
    h_a, _ = _register_store(client, "idor_a@smartstock.in", "IDOR Store A")
    h_b, _ = _register_store(client, "idor_b@smartstock.in", "IDOR Store B")

    cat_b = client.post(
        "/api/v1/categories/",
        headers=h_b,
        json={"name": "Secret Cat B", "section_name": "Back"},
    ).json()
    sup_b = client.post(
        "/api/v1/suppliers/",
        headers=h_b,
        json={"name": "Secret Supplier B"},
    ).json()
    cat_a = client.post(
        "/api/v1/categories/",
        headers=h_a,
        json={"name": "Valid Cat A", "section_name": "Front"},
    ).json()

    # Creating product in Store A referencing Store B category or supplier must fail
    r1 = client.post(
        "/api/v1/products/",
        headers=h_a,
        json={"name": "Bad Cat Item", "selling_price": 50.0, "category_id": cat_b["id"]},
    )
    assert r1.status_code == 404

    r2 = client.post(
        "/api/v1/products/",
        headers=h_a,
        json={"name": "Bad Sup Item", "selling_price": 50.0, "supplier_id": sup_b["id"]},
    )
    assert r2.status_code == 404

    # Updating valid product in Store A to reference Store B FK must also fail
    prod_a = client.post(
        "/api/v1/products/",
        headers=h_a,
        json={"name": "Good Item A", "selling_price": 50.0, "category_id": cat_a["id"]},
    ).json()
    r3 = client.put(
        f"/api/v1/products/{prod_a['id']}",
        headers=h_a,
        json={"supplier_id": sup_b["id"]},
    )
    assert r3.status_code == 404


def test_safe_math_evaluator_blocks_exponentiation_bitwise_and_overflow():
    assert _try_safe_math("(120 + 30) * 2") == "`(120 + 30) * 2` = **300**"
    assert _try_safe_math("2 ** 9999999") is None
    assert _try_safe_math("1 << 40") is None
    assert _try_safe_math("1+(1+(1+(1+(1+(1+(1+(1+(1+1))))))))") is None
    assert _try_safe_math("1+" * 40 + "1") is None
    assert _try_safe_math("__import__('os').system('echo pwn')") is None


def test_cashier_and_unknown_role_rbac_boundaries(client: TestClient):
    owner_h, _ = _register_store(client, "rbac_owner@smartstock.in", "RBAC Kirana")
    cashier_h = _invite_and_accept_staff(
        client,
        owner_h,
        email="rbac_cashier@smartstock.in",
        full_name="Counter Cashier",
        role="CASHIER",
    )

    # guard.py fails closed for unknown roles
    assert is_tool_allowed("UNKNOWN_ROLE", "CREATE_PURCHASE_ORDER") is False
    allowed, restricted = get_role_tool_partition("UNKNOWN_ROLE")
    assert allowed == []
    assert "CREATE_PURCHASE_ORDER" in restricted

    # CASHIER blocked from sensitive read/write routers
    forbidden_gets = [
        "/api/v1/analytics/summary",
        "/api/v1/analytics/gstr1-report",
        "/api/v1/anomalies/",
        "/api/v1/expenses/",
        "/api/v1/purchases/orders",
        "/api/v1/reconciliation/sessions",
        "/api/v1/ai/briefing",
        "/api/v1/ai/memories",
        "/api/v1/ai/alerts",
        "/api/v1/ai/documents",
        "/api/v1/ai/approvals",
    ]
    for path in forbidden_gets:
        res = client.get(path, headers=cashier_h)
        assert res.status_code == 403, f"Expected 403 on GET {path}, got {res.status_code}: {res.text}"

    # Cashier blocked from legacy executive assistant queries
    asst_res = client.post(
        "/api/v1/assistant/query",
        headers=cashier_h,
        json={"query": "Show profit margin and operating expenses"},
    )
    assert asst_res.status_code == 403

    # Cashier blocked from saving business memory or creating workflows via AI orchestrator
    mem_chat = client.post(
        "/api/v1/ai/chat",
        headers=cashier_h,
        json={"message": "Remember that milk always needs 7 days extra stock", "mode": "QUICK_ASSIST"},
    )
    assert mem_chat.status_code == 200
    msg_payload = mem_chat.json()["assistant_message"]
    content_low = msg_payload["content"].lower()
    assert ("owner" in content_low or "manager" in content_low) and "cashier" in content_low

    wf_chat = client.post(
        "/api/v1/ai/chat",
        headers=cashier_h,
        json={"message": "Create an automation to check low stock every morning", "mode": "QUICK_ASSIST"},
    )
    assert wf_chat.status_code == 200
    wf_content_low = wf_chat.json()["assistant_message"]["content"].lower()
    assert ("owner" in wf_content_low or "manager" in wf_content_low) and "cashier" in wf_content_low


def test_csv_reimport_preserves_stock_and_skips_omitted_stock_wipe(client: TestClient):
    h, _ = _register_store(client, "csv_owner@smartstock.in", "CSV Safe Store")
    prod = client.post(
        "/api/v1/products/",
        headers=h,
        json={"name": "Atta Packet", "sku": "ATTA-01", "selling_price": 250.0, "purchase_cost": 200.0, "initial_stock": 25.0},
    ).json()

    # 1. Re-import exported CSV -> must retain current_stock=25.0 (export header uses current_stock)
    exported_csv = client.get("/api/v1/products/export/csv", headers=h).text
    imp1 = client.post(
        "/api/v1/products/import/execute",
        headers=h,
        files={"file": ("products.csv", exported_csv.encode("utf-8"), "text/csv")},
    )
    assert imp1.status_code == 200, imp1.text
    after1 = client.get(f"/api/v1/products/{prod['id']}", headers=h).json()
    assert after1["current_stock"] == 25.0

    # 2. Import CSV with only sku & selling_price (no stock column) -> stock stays 25.0
    price_only_csv = "name,sku,selling_price\nAtta Packet,ATTA-01,260.0\n"
    imp2 = client.post(
        "/api/v1/products/import/execute",
        headers=h,
        files={"file": ("price_update.csv", price_only_csv.encode("utf-8"), "text/csv")},
    )
    assert imp2.status_code == 200, imp2.text
    after2 = client.get(f"/api/v1/products/{prod['id']}", headers=h).json()
    assert after2["selling_price"] == 260.0
    assert after2["current_stock"] == 25.0


def test_pnl_partial_refund_and_invoice_discount_gst_reconciliation(client: TestClient):
    h, _ = _register_store(client, "tax_owner@smartstock.in", "Tax Math Store")
    client.put("/api/v1/businesses/profile", headers=h, json={"tax_mode": "REGULAR_GST"})
    p = client.post(
        "/api/v1/products/",
        headers=h,
        json={
            "name": "Ghee Jar 1L",
            "hsn_code": "0405",
            "selling_price": 500.0,
            "purchase_cost": 400.0,
            "tax_rate_percent": 12.0,
            "initial_stock": 20.0,
        },
    ).json()

    # Invoice for 2 units (subtotal 1000) with Rs 100 discount -> taxable 900, 12% GST = 108, total = 1008
    inv = client.post(
        "/api/v1/invoices/",
        headers=h,
        json={
            "payment_method": "CASH",
            "discount_amount": 100.0,
            "items": [{"product_id": p["id"], "quantity": 2.0, "unit_price": 500.0}],
        },
    )
    assert inv.status_code in (200, 201), inv.text
    inv_data = inv.json()
    assert inv_data["tax_amount"] == 108.0
    assert inv_data["total_amount"] == 1008.0

    # GSTR-1 matches invoice taxable & tax totals cleanly
    gstr1 = client.get("/api/v1/analytics/gstr1-report", headers=h).json()
    assert gstr1["summary"]["total_taxable_value"] == 900.0
    assert gstr1["summary"]["total_tax"] == 108.0

    # Partial return of 1 unit (half of invoice) -> net sales becomes 450, COGS becomes 400
    ret = client.post(
        "/api/v1/invoices/returns",
        headers=h,
        json={
            "invoice_id": inv_data["id"],
            "reason": "One jar returned",
            "idempotency_key": "ret-pnl-check-1",
            "items": [{"product_id": p["id"], "quantity": 1.0, "restock_inventory": "YES"}],
        },
    )
    assert ret.status_code == 200, ret.text

    pnl = client.get("/api/v1/analytics/summary", headers=h).json()
    assert pnl["net_sales"] == 450.0
    assert pnl["cost_of_goods_sold"] == 400.0
    assert pnl["gross_profit"] == 50.0


def test_customer_update_ignores_balance_and_invoice_idempotency(client: TestClient, db_session):
    h, _ = _register_store(client, "khata_sec@smartstock.in", "Balance Guard Store")
    p = client.post(
        "/api/v1/products/",
        headers=h,
        json={"name": "Dal 1kg", "selling_price": 120.0, "purchase_cost": 90.0, "initial_stock": 10.0},
    ).json()
    cust = client.post(
        "/api/v1/customers/",
        headers=h,
        json={"name": "Ramesh", "phone": "9888812345"},
    ).json()

    inv1 = client.post(
        "/api/v1/invoices/",
        headers=h,
        json={
            "customer_id": cust["id"],
            "payment_method": "CREDIT",
            "idempotency_key": "pos-idem-unique-1",
            "items": [{"product_id": p["id"], "quantity": 2.0, "unit_price": 120.0}],
        },
    )
    assert inv1.status_code == 200, inv1.text

    # Replaying same invoice idempotency key returns original invoice without deducting stock again
    inv2 = client.post(
        "/api/v1/invoices/",
        headers=h,
        json={
            "customer_id": cust["id"],
            "payment_method": "CREDIT",
            "idempotency_key": "pos-idem-unique-1",
            "items": [{"product_id": p["id"], "quantity": 2.0, "unit_price": 120.0}],
        },
    )
    assert inv2.status_code == 200
    assert inv2.json()["id"] == inv1.json()["id"]
    p_after = client.get(f"/api/v1/products/{p['id']}", headers=h).json()
    assert p_after["current_stock"] == 8.0

    # Attempt direct balance wipe via PUT /customers/{id} -> outstanding_balance remains 240.0
    upd = client.put(
        f"/api/v1/customers/{cust['id']}",
        headers=h,
        json={"name": "Ramesh Updated", "outstanding_balance": 0.0},
    )
    assert upd.status_code == 200
    assert upd.json()["outstanding_balance"] == 240.0
    db_cust = db_session.query(Customer).filter(Customer.id == cust["id"]).first()
    assert db_cust.outstanding_balance == 240.0


def test_ai_edit_whitelist_and_document_zip_bomb_and_service_guards(client: TestClient, db_session):
    h, reg = _register_store(client, "phase2_guard@smartstock.in", "Phase2 Store")
    sup = client.post("/api/v1/suppliers/", headers=h, json={"name": "Whitelist Sup"}).json()
    p = client.post(
        "/api/v1/products/",
        headers=h,
        json={"name": "Soap", "selling_price": 30.0, "purchase_cost": 20.0, "initial_stock": 5.0},
    ).json()

    user = db_session.query(User).filter(User.id == reg["user_id"]).first()
    biz = db_session.query(Business).filter(Business.id == reg["business_id"]).first()
    mem = db_session.query(BusinessMembership).filter(
        BusinessMembership.user_id == user.id,
        BusinessMembership.business_id == biz.id,
    ).first()
    ctx = TenantContext(user=user, business=biz, membership=mem)
    appr = build_purchase_order_approval_draft(
        db=db_session,
        ctx=ctx,
        supplier_id=sup["id"],
        items=[{"product_id": p["id"], "quantity_ordered": 10.0, "unit_cost": 20.0}],
    )
    db_session.commit()

    # Non-whitelisted edited_payload fields must be rejected
    bad_edit = client.post(
        f"/api/v1/ai/approvals/{appr.id}/approve",
        headers=h,
        json={"edited_payload": {"supplier_id": 99999}},
    )
    assert bad_edit.status_code == 400
    assert "cannot be modified" in bad_edit.json()["detail"].lower()

    # Invalid/missing product forecasting and price simulator return 404 (not empty 200 or crash)
    assert client.get("/api/v1/forecasting/products/999999", headers=h).status_code == 404
    assert client.get("/api/v1/simulator/price?product_id=999999", headers=h).status_code == 404

    # Simulator handles zero-velocity product cleanly without ZeroDivisionError
    zero_sim = client.get(f"/api/v1/simulator/price?product_id={p['id']}&price_change_percent=5", headers=h)
    assert zero_sim.status_code == 200
    delay_sim = client.get("/api/v1/simulator/delay?delay_days=5", headers=h)
    assert delay_sim.status_code == 200

    # Oversized zip-bomb XLSX (>200 entries) is blocked safely in document_engine
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for i in range(210):
            zf.writestr(f"xl/entry_{i}.xml", "<x/>")
    status_str, _excerpt, extracted = extract_and_match_document(
        db=db_session,
        business_id=reg["business_id"],
        filename="bomb.xlsx",
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        raw_bytes=buf.getvalue(),
    )
    assert extracted.get("line_items") == []
    assert any("entry count" in w.lower() for w in extracted.get("warnings", []))

    # XXE DOCTYPE/ENTITY payload inside XLSX must be blocked by defusedxml
    xxe_buf = io.BytesIO()
    with zipfile.ZipFile(xxe_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><sst><si><t>&xxe;</t></si></sst>',
        )
        zf.writestr("xl/worksheets/sheet1.xml", '<worksheet><sheetData><row><c t="s"><v>0</v></c></row></sheetData></worksheet>')
    with pytest.raises(Exception):
        _read_xlsx_rows(xxe_buf.getvalue())

    # Date filter on GET /invoices/ handles YYYY-MM-DD and timezone-aware ISO bounds
    today_iso = date.today().isoformat()
    inv_ok = client.post(
        "/api/v1/invoices/",
        headers=h,
        json={"payment_method": "CASH", "items": [{"product_id": p["id"], "quantity": 1.0, "unit_price": 30.0}]},
    )
    assert inv_ok.status_code == 200
    filtered = client.get(f"/api/v1/invoices/?date_from={today_iso}&date_to={today_iso}", headers=h)
    assert filtered.status_code == 200
    assert len(filtered.json()) == 1
    bad_date = client.get("/api/v1/invoices/?date_from=not-a-date", headers=h)
    assert bad_date.status_code == 400

    # Negative stock attempt persists NEGATIVE_STOCK_ATTEMPT anomaly alert across invoice rollback
    fail_sale = client.post(
        "/api/v1/invoices/",
        headers=h,
        json={
            "payment_method": "CASH",
            "items": [{"product_id": p["id"], "quantity": 99.0, "unit_price": 30.0}],
        },
    )
    assert fail_sale.status_code == 400
    db_session.expire_all()
    alerts = (
        db_session.query(AnomalyAlert)
        .filter(
            AnomalyAlert.business_id == reg["business_id"],
            AnomalyAlert.alert_type == "NEGATIVE_STOCK_ATTEMPT",
        )
        .all()
    )
    assert len(alerts) == 1
