from datetime import datetime, timedelta
from decimal import Decimal
from fastapi.testclient import TestClient

from app.models.business import BusinessMembership, RoleEnum
from app.models.customer import Customer
from app.models.user import User
from app.services.auth_service import create_access_token, hash_password


def _register_store(client: TestClient, email: str, biz_name: str = "Phase7 Mart") -> dict:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Store Owner",
            "phone": None,
            "business_name": biz_name,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


def _create_cashier_headers(db_session, business_id: int, email: str = "cashier_p7@smartstock.in") -> dict:
    user = User(
        email=email,
        hashed_password=hash_password("CashierPass123!"),
        full_name="Test Cashier",
        is_active=True,
        token_version=1,
    )
    db_session.add(user)
    db_session.flush()
    membership = BusinessMembership(
        user_id=user.id,
        business_id=business_id,
        role=RoleEnum.CASHIER,
        is_active=True,
    )
    db_session.add(membership)
    db_session.commit()
    token = create_access_token(
        data={
            "sub": str(user.id),
            "business_id": business_id,
            "role": RoleEnum.CASHIER.value,
            "tv": user.token_version,
        }
    )
    return {"Authorization": f"Bearer {token}"}


def test_gstr3b_report_and_csv_export_and_rbac(client: TestClient, db_session):
    auth = _register_store(client, "gstr3b_owner@smartstock.in", "Tax Filing Store")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    bid = auth["business_id"]
    month_str = datetime.utcnow().strftime("%Y-%m")

    sup = client.post(
        "/api/v1/suppliers/",
        headers=headers,
        json={"name": "GST Wholesale Ltd", "lead_time_days": 2},
    )
    assert sup.status_code == 200, sup.text
    sup_id = sup.json()["id"]

    # Product with 18% GST and 0 initial stock (stock will come from PO receipt for clean ITC accounting)
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "GST Mixer Grinder",
            "sku": "MIXER-18",
            "hsn_code": "850940",
            "supplier_id": sup_id,
            "unit": "piece",
            "purchase_cost": 100.00,
            "selling_price": 200.00,
            "tax_rate_percent": 18.0,
            "initial_stock": 0.0,
        },
    )
    assert prod.status_code == 200, prod.text
    prod_id = prod.json()["id"]

    # 1. Create and receive a PO: 10 units @ 100.00 with 18% GST -> ITC = 180.00 (90 CGST + 90 SGST)
    po = client.post(
        "/api/v1/purchases/orders",
        headers=headers,
        json={
            "supplier_id": sup_id,
            "items": [
                {
                    "product_id": prod_id,
                    "quantity_ordered": 10.0,
                    "unit_cost": 100.00,
                    "tax_rate_percent": 18.0,
                }
            ],
        },
    )
    assert po.status_code == 200, po.text
    po_data = po.json()
    po_item_id = po_data["items"][0]["id"]

    rec = client.post(
        f"/api/v1/purchases/orders/{po_data['id']}/receive",
        headers=headers,
        json={
            "items": [{"po_item_id": po_item_id, "quantity_received_now": 10.0}],
            "notes": "Batch 1 GRN",
        },
    )
    assert rec.status_code == 200, rec.text

    # 2. Sell 4 units @ 200.00 (taxable 800.00, tax 144.00)
    sale = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_name": "Retail Buyer",
            "payment_method": "CASH",
            "items": [{"product_id": prod_id, "quantity": 4.0, "unit_price": 200.00}],
        },
    )
    assert sale.status_code == 200, sale.text
    sale_id = sale.json()["id"]

    # 3. Partial Sales Return of 1 unit -> net outward taxable = 600.00, tax = 108.00 (54 CGST + 54 SGST)
    ret = client.post(
        "/api/v1/invoices/returns",
        headers=headers,
        json={
            "invoice_id": sale_id,
            "reason": "Damaged box return",
            "restock_inventory": "YES",
            "items": [{"product_id": prod_id, "quantity": 1.0}],
        },
    )
    assert ret.status_code == 200, ret.text

    # 4. Cancelled invoice must NOT appear in GSTR-3B outward supplies
    sale_cancel = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_name": "Cancelled Buyer",
            "payment_method": "UPI",
            "items": [{"product_id": prod_id, "quantity": 2.0, "unit_price": 200.00}],
        },
    )
    assert sale_cancel.status_code == 200, sale_cancel.text
    cancel_res = client.post(
        f"/api/v1/invoices/{sale_cancel.json()['id']}/cancel",
        headers=headers,
        json={"reason": "Wrong customer selected"},
    )
    assert cancel_res.status_code == 200, cancel_res.text

    # Verify GSTR-3B when ITC (180) > Outward Tax (108) -> carry forward 72.00
    g3b_res = client.get(f"/api/v1/analytics/gstr3b-report?month={month_str}", headers=headers)
    assert g3b_res.status_code == 200, g3b_res.text
    g3b = g3b_res.json()
    assert g3b["month"] == month_str
    assert g3b["table_3_1_outward"][0]["invoice_count"] == 1
    assert g3b["table_4_itc"]["purchase_receipts_count"] == 1

    out_row = g3b["table_3_1_outward"][0]
    assert out_row["taxable_value"] == 600.0
    assert out_row["cgst_amount"] == 54.0
    assert out_row["sgst_amount"] == 54.0
    assert out_row["total_tax"] == 108.0

    itc = g3b["table_4_itc"]
    assert itc["eligible_purchase_value"] == 1000.0
    assert itc["cgst_itc"] == 90.0
    assert itc["sgst_itc"] == 90.0
    assert itc["total_itc"] == 180.0

    assert g3b["net_cash_tax_payable"] == 0.0
    assert g3b["itc_carry_forward"] == 72.0

    # 5. Additional sale of 5 units @ 200.00 (taxable 1000.00, tax 180.00) -> total outward tax = 288.00 > ITC 180.00
    sale2 = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_name": "Bulk Buyer",
            "payment_method": "CARD",
            "items": [{"product_id": prod_id, "quantity": 5.0, "unit_price": 200.00}],
        },
    )
    assert sale2.status_code == 200, sale2.text

    g3b_res2 = client.get(f"/api/v1/analytics/gstr3b-report?month={month_str}", headers=headers)
    assert g3b_res2.status_code == 200, g3b_res2.text
    g3b2 = g3b_res2.json()
    assert g3b2["outward_taxable_value"] == 1600.0
    assert g3b2["total_outward_tax"] == 288.0
    assert g3b2["net_cash_tax_payable"] == 108.0
    assert g3b2["itc_carry_forward"] == 0.0

    # CSV Export check
    csv_res = client.get(f"/api/v1/analytics/gstr3b-export/csv?month={month_str}", headers=headers)
    assert csv_res.status_code == 200, csv_res.text
    assert "text/csv" in csv_res.headers.get("content-type", "")
    assert "attachment" in csv_res.headers.get("content-disposition", "")
    assert "TABLE 3.1" in csv_res.text.upper()
    assert "TABLE 4" in csv_res.text.upper()
    assert "108.00" in csv_res.text

    # Invalid month returns 400
    bad_month = client.get("/api/v1/analytics/gstr3b-report?month=2026-13", headers=headers)
    assert bad_month.status_code == 400

    # Cashier blocked from GSTR-3B report & export
    cashier_headers = _create_cashier_headers(db_session, bid, "cashier_gstr3b@smartstock.in")
    assert client.get(f"/api/v1/analytics/gstr3b-report?month={month_str}", headers=cashier_headers).status_code == 403
    assert client.get(f"/api/v1/analytics/gstr3b-export/csv?month={month_str}", headers=cashier_headers).status_code == 403


def test_promo_crud_validation_tenant_isolation_and_rbac(client: TestClient, db_session):
    shop_a = _register_store(client, "promo_a@smartstock.in", "Promo Shop A")
    shop_b = _register_store(client, "promo_b@smartstock.in", "Promo Shop B")
    headers_a = {"Authorization": f"Bearer {shop_a['access_token']}"}
    headers_b = {"Authorization": f"Bearer {shop_b['access_token']}"}
    cashier_headers = _create_cashier_headers(db_session, shop_a["business_id"], "cashier_promo@smartstock.in")

    # Cashier cannot create promo
    r_forbidden = client.post(
        "/api/v1/promos/",
        headers=cashier_headers,
        json={"code": "NOPE10", "discount_type": "PERCENT", "discount_value": 10},
    )
    assert r_forbidden.status_code == 403

    # Owner creates PERCENT promo capped at Rs 75, min order Rs 500
    r_save = client.post(
        "/api/v1/promos/",
        headers=headers_a,
        json={
            "code": " save10 ",
            "description": "10% off up to Rs 75",
            "discount_type": "percent",
            "discount_value": 10.0,
            "min_order_amount": 500.0,
            "max_discount": 75.0,
            "usage_limit": 5,
        },
    )
    assert r_save.status_code == 201, r_save.text
    save_promo = r_save.json()
    assert save_promo["code"] == "SAVE10"
    assert save_promo["discount_type"] == "PERCENT"

    # Duplicate code rejected
    r_dup = client.post(
        "/api/v1/promos/",
        headers=headers_a,
        json={"code": "SAVE10", "discount_type": "FIXED", "discount_value": 50.0},
    )
    assert r_dup.status_code == 400

    # Expired & future & inactive promos
    past = (datetime.utcnow() - timedelta(days=2)).isoformat()
    yesterday = (datetime.utcnow() - timedelta(days=1)).isoformat()
    tomorrow = (datetime.utcnow() + timedelta(days=1)).isoformat()

    r_exp = client.post(
        "/api/v1/promos/",
        headers=headers_a,
        json={
            "code": "EXPIRED10",
            "discount_type": "FIXED",
            "discount_value": 25.0,
            "valid_from": past,
            "valid_until": yesterday,
        },
    )
    assert r_exp.status_code == 201

    r_fut = client.post(
        "/api/v1/promos/",
        headers=headers_a,
        json={
            "code": "FUTURE10",
            "discount_type": "FIXED",
            "discount_value": 25.0,
            "valid_from": tomorrow,
        },
    )
    assert r_fut.status_code == 201

    r_inact = client.post(
        "/api/v1/promos/",
        headers=headers_a,
        json={"code": "OFFLINE20", "discount_type": "FIXED", "discount_value": 20.0, "is_active": False},
    )
    assert r_inact.status_code == 201

    # Cashier CAN list & validate valid promo
    assert len(client.get("/api/v1/promos/", headers=cashier_headers).json()) == 4
    val_ok = client.post(
        "/api/v1/promos/validate",
        headers=cashier_headers,
        json={"code": "save10", "order_amount": 1000.0},
    )
    assert val_ok.status_code == 200, val_ok.text
    assert val_ok.json()["discount_amount"] == 75.0
    assert val_ok.json()["final_amount"] == 925.0

    # Validation edge rejections
    assert client.post("/api/v1/promos/validate", headers=cashier_headers, json={"code": "SAVE10", "order_amount": 400.0}).status_code == 400
    assert client.post("/api/v1/promos/validate", headers=cashier_headers, json={"code": "EXPIRED10", "order_amount": 500.0}).status_code == 400
    assert client.post("/api/v1/promos/validate", headers=cashier_headers, json={"code": "FUTURE10", "order_amount": 500.0}).status_code == 400
    assert client.post("/api/v1/promos/validate", headers=cashier_headers, json={"code": "OFFLINE20", "order_amount": 500.0}).status_code == 400
    assert client.post("/api/v1/promos/validate", headers=cashier_headers, json={"code": "MISSING", "order_amount": 500.0}).status_code == 404

    # Cross-tenant isolation
    assert client.get("/api/v1/promos/", headers=headers_b).json() == []
    assert client.post("/api/v1/promos/validate", headers=headers_b, json={"code": "SAVE10", "order_amount": 1000.0}).status_code == 404
    assert client.put(f"/api/v1/promos/{save_promo['id']}", headers=headers_b, json={"discount_value": 5.0}).status_code == 404
    assert client.delete(f"/api/v1/promos/{save_promo['id']}", headers=headers_b).status_code == 404

    # Unused promo deletes cleanly
    del_res = client.delete(f"/api/v1/promos/{r_inact.json()['id']}", headers=headers_a)
    assert del_res.status_code == 200
    assert del_res.json()["deleted"] is True


def test_pos_promo_and_loyalty_earn_redeem_and_cancel_reversal(client: TestClient, db_session):
    auth = _register_store(client, "loyalty_owner@smartstock.in", "Loyalty Mart")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    bid = auth["business_id"]

    sup = client.post("/api/v1/suppliers/", headers=headers, json={"name": "Loyalty Dist", "lead_time_days": 1}).json()
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Premium Tea Pack",
            "sku": "TEA-1KG",
            "supplier_id": sup["id"],
            "unit": "pack",
            "purchase_cost": 400.00,
            "selling_price": 1000.00,
            "tax_rate_percent": 10.0,
            "initial_stock": 20.0,
        },
    ).json()

    cust = client.post(
        "/api/v1/customers/",
        headers=headers,
        json={"name": "Asha Loyalty", "phone": "9876543210"},
    ).json()
    assert cust["loyalty_points"] == 0.0

    # Create a single-use fixed Rs 100 promo
    promo_res = client.post(
        "/api/v1/promos/",
        headers=headers,
        json={
            "code": "VIP100",
            "description": "Flat 100 off once",
            "discount_type": "FIXED",
            "discount_value": 100.0,
            "usage_limit": 1,
        },
    )
    assert promo_res.status_code == 201, promo_res.text
    promo_id = promo_res.json()["id"]

    # 1. Seed purchase (5 qty @ 1000 = 5000 + 500 tax = 5500) -> earns 55.00 loyalty points
    inv1 = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "payment_method": "UPI",
            "items": [{"product_id": prod["id"], "quantity": 5.0, "unit_price": 1000.0}],
        },
    )
    assert inv1.status_code == 200, inv1.text
    inv1_data = inv1.json()
    assert inv1_data["total_amount"] == 5500.0
    assert inv1_data["loyalty_points_earned"] == 55.0

    cust_obj = db_session.query(Customer).filter(Customer.id == cust["id"], Customer.business_id == bid).first()
    db_session.refresh(cust_obj)
    assert cust_obj.loyalty_points == Decimal("55.00")

    # 2. Cannot redeem without customer or exceeding available points
    no_cust_res = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "payment_method": "CASH",
            "redeem_loyalty_points": 10.0,
            "items": [{"product_id": prod["id"], "quantity": 1.0, "unit_price": 1000.0}],
        },
    )
    assert no_cust_res.status_code == 400

    over_pts_res = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "payment_method": "CASH",
            "redeem_loyalty_points": 100.0,
            "items": [{"product_id": prod["id"], "quantity": 1.0, "unit_price": 1000.0}],
        },
    )
    assert over_pts_res.status_code == 400

    # 3. Checkout applying VIP100 (Rs 100) + redeeming 50 loyalty points (Rs 50) on Rs 1000 item (10% GST):
    # Taxable = 1000 - 150 = 850.00, Tax = 85.00, Total = 935.00 -> Earns 9.35 pts -> New balance = 55 - 50 + 9.35 = 14.35
    inv2 = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "payment_method": "CASH",
            "promo_code": "vip100",
            "redeem_loyalty_points": 50.0,
            "items": [{"product_id": prod["id"], "quantity": 1.0, "unit_price": 1000.0}],
        },
    )
    assert inv2.status_code == 200, inv2.text
    inv2_data = inv2.json()
    assert inv2_data["promo_code"] == "VIP100"
    assert inv2_data["promo_discount_amount"] == 100.0
    assert inv2_data["loyalty_points_redeemed"] == 50.0
    assert inv2_data["loyalty_discount_amount"] == 50.0
    assert inv2_data["discount_amount"] == 150.0
    assert inv2_data["tax_amount"] == 85.0
    assert inv2_data["total_amount"] == 935.0
    assert inv2_data["loyalty_points_earned"] == 9.35

    db_session.refresh(cust_obj)
    assert cust_obj.loyalty_points == Decimal("14.35")

    # VIP100 now at usage_limit=1 -> rejected on reuse
    reuse_res = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "payment_method": "CASH",
            "promo_code": "VIP100",
            "items": [{"product_id": prod["id"], "quantity": 1.0, "unit_price": 1000.0}],
        },
    )
    assert reuse_res.status_code == 400

    # Deleting used promo deactivates rather than hard-deleting
    deact_res = client.delete(f"/api/v1/promos/{promo_id}", headers=headers)
    assert deact_res.status_code == 200
    assert deact_res.json()["deleted"] is False

    # Re-activate promo to verify cancellation decrements times_used back to 0 cleanly
    client.put(f"/api/v1/promos/{promo_id}", headers=headers, json={"is_active": True})

    # 4. Cancel inv2 -> customer loyalty reverts from 14.35 -> 55.00, promo times_used reverts 1 -> 0
    cancel_inv2 = client.post(
        f"/api/v1/invoices/{inv2_data['id']}/cancel",
        headers=headers,
        json={"reason": "Customer changed order"},
    )
    assert cancel_inv2.status_code == 200, cancel_inv2.text

    db_session.refresh(cust_obj)
    assert cust_obj.loyalty_points == Decimal("55.00")

    promos_after = client.get("/api/v1/promos/", headers=headers).json()
    vip_after = next(p for p in promos_after if p["code"] == "VIP100")
    assert vip_after["times_used"] == 0

    # Promo can now be applied again!
    inv3 = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_id": cust["id"],
            "payment_method": "CASH",
            "promo_code": "VIP100",
            "items": [{"product_id": prod["id"], "quantity": 1.0, "unit_price": 1000.0}],
        },
    )
    assert inv3.status_code == 200, inv3.text
    assert inv3.json()["promo_discount_amount"] == 100.0
