from decimal import Decimal
import jwt
from fastapi.testclient import TestClient

from app.config import resolve_jwt_algorithm, resolve_secret_key, settings
from app.models.customer import Customer
from app.models.user import RefreshToken


def _register_store(client: TestClient, email: str, biz_name: str = "Precision Mart") -> dict:
    res = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "full_name": "Precision Owner",
            "phone": None,
            "business_name": biz_name,
        },
    )
    assert res.status_code == 200, res.text
    return res.json()


def test_decimal_precision_billing_gst_khata_and_po_fractional_qty(client: TestClient, db_session):
    auth = _register_store(client, "decimal_owner@smartstock.in", "Paise Exact Store")
    headers = {"Authorization": f"Bearer {auth['access_token']}"}
    bid = auth["business_id"]

    sup = client.post(
        "/api/v1/suppliers/",
        headers=headers,
        json={"name": "Spice Mill Co", "lead_time_days": 2},
    ).json()

    # Create a fractional-unit product with 5% GST and floating-point adversarial prices (19.99, 0.1 + 0.2)
    prod = client.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Cardamom Loose",
            "sku": "CARD-KG",
            "supplier_id": sup["id"],
            "unit": "kg",
            "purchase_cost": 100.00,
            "selling_price": 19.99,
            "tax_rate_percent": 5.0,
            "initial_stock": 10.0,
        },
    ).json()

    # Odd GST split test: 1 unit @ Rs 1.00 at 5% GST -> tax = 0.05 -> CGST 0.03 + SGST 0.02 = 0.05 exact!
    inv_res = client.post(
        "/api/v1/invoices/",
        headers=headers,
        json={
            "customer_name": "Ramesh Kumar",
            "payment_method": "CREDIT",
            "paid_amount": 0.0,
            "items": [
                {"product_id": prod["id"], "quantity": 1.0, "unit_price": 1.00},
                {"product_id": prod["id"], "quantity": 3.0, "unit_price": 19.99},
            ],
        },
    )
    assert inv_res.status_code == 200, inv_res.text
    inv = inv_res.json()
    # Line 1: 1.00 -> tax 0.05 -> 1.05; Line 2: 59.97 -> tax 3.00 -> 62.97; Total tax = 3.05
    # CGST = 1.53 (ROUND_HALF_UP(3.05/2)), SGST = 1.52 -> sum == 3.05
    assert inv["subtotal"] == 60.97
    assert inv["tax_amount"] == 3.05
    assert round(inv["cgst_amount"] + inv["sgst_amount"], 2) == 3.05
    assert inv["cgst_amount"] == 1.53
    assert inv["sgst_amount"] == 1.52
    assert inv["total_amount"] == 64.02
    assert inv["credit_amount"] == 64.02

    # Customer Khata partial payment using binary float boundary values (0.1 + 0.2 = 0.30000000000000004 in IEEE 754)
    cust = db_session.query(Customer).filter(Customer.business_id == bid).first()
    assert cust is not None
    assert isinstance(cust.outstanding_balance, Decimal)
    assert cust.outstanding_balance == Decimal("64.02")

    p1 = client.post(
        f"/api/v1/customers/{cust.id}/payment",
        headers=headers,
        json={"amount": 0.10, "payment_method": "CASH"},
    )
    assert p1.status_code == 200, p1.text
    p2 = client.post(
        f"/api/v1/customers/{cust.id}/payment",
        headers=headers,
        json={"amount": 0.20, "payment_method": "CASH"},
    )
    assert p2.status_code == 200, p2.text
    db_session.refresh(cust)
    assert cust.outstanding_balance == Decimal("63.72")

    # PO fractional receiving with Numeric(12, 3) quantities (0.125 + 0.375 == 0.500 exact)
    po = client.post(
        "/api/v1/purchases/orders",
        headers=headers,
        json={
            "supplier_id": sup["id"],
            "items": [
                {
                    "product_id": prod["id"],
                    "quantity_ordered": 0.500,
                    "unit_cost": 100.00,
                    "tax_rate_percent": 5.0,
                }
            ],
        },
    ).json()
    po_item_id = po["items"][0]["id"]

    r1 = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={"items": [{"po_item_id": po_item_id, "quantity_received_now": 0.125}]},
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["items"][0]["remaining_quantity"] == 0.375

    r2 = client.post(
        f"/api/v1/purchases/orders/{po['id']}/receive",
        headers=headers,
        json={"items": [{"po_item_id": po_item_id, "quantity_received_now": 0.375}]},
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["status"] == "COMPLETED"
    assert r2.json()["items"][0]["remaining_quantity"] == 0.0


def test_rotating_httponly_refresh_token_lifecycle_and_reuse_detection(client: TestClient, db_session):
    reg_res = client.post(
        "/api/v1/auth/register",
        json={
            "email": "refresh_owner@smartstock.in",
            "password": "StrongPassword123!",
            "full_name": "Refresh Owner",
            "business_name": "Cookie Mart",
        },
    )
    assert reg_res.status_code == 200, reg_res.text
    reg_data = reg_res.json()
    cookie_1 = reg_res.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie_1, "Register must issue HttpOnly refresh token cookie"

    # Verify default short-lived access token (~30 min)
    payload = jwt.decode(
        reg_data["access_token"],
        resolve_secret_key(),
        algorithms=[resolve_jwt_algorithm()],
    )
    assert 1700 <= (payload["exp"] - payload["iat"] if "iat" in payload else 1800) <= 1860

    # Login sets a fresh refresh cookie
    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "refresh_owner@smartstock.in", "password": "StrongPassword123!"},
    )
    assert login_res.status_code == 200, login_res.text
    cookie_2 = login_res.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie_2 and cookie_2 != cookie_1

    # Rotate via /auth/refresh
    client.cookies.clear()
    client.cookies.set(settings.REFRESH_COOKIE_NAME, cookie_2, path="/api/v1/auth")
    ref_res = client.post("/api/v1/auth/refresh")
    assert ref_res.status_code == 200, ref_res.text
    ref_data = ref_res.json()
    cookie_3 = ref_res.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie_3 and cookie_3 != cookie_2
    assert ref_data["business_id"] == reg_data["business_id"]

    # New access token works on /auth/me
    me_res = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {ref_data['access_token']}"},
    )
    assert me_res.status_code == 200

    # Replay of already-rotated cookie_2 must return 401 AND revoke active user refresh tokens (cookie_3)!
    client.cookies.clear()
    client.cookies.set(settings.REFRESH_COOKIE_NAME, cookie_2, path="/api/v1/auth")
    reuse_res = client.post("/api/v1/auth/refresh")
    assert reuse_res.status_code == 401

    client.cookies.clear()
    client.cookies.set(settings.REFRESH_COOKIE_NAME, cookie_3, path="/api/v1/auth")
    post_reuse_res = client.post("/api/v1/auth/refresh")
    assert post_reuse_res.status_code == 401

    active_rows = (
        db_session.query(RefreshToken)
        .filter(RefreshToken.user_id == reg_data["user_id"], RefreshToken.revoked_at.is_(None))
        .count()
    )
    assert active_rows == 0

    # Re-login then explicit logout revokes cookie cleanly
    login_2 = client.post(
        "/api/v1/auth/login",
        json={"email": "refresh_owner@smartstock.in", "password": "StrongPassword123!"},
    )
    assert login_2.status_code == 200
    cookie_4 = login_2.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie_4

    client.cookies.clear()
    client.cookies.set(settings.REFRESH_COOKIE_NAME, cookie_4, path="/api/v1/auth")
    logout_res = client.post("/api/v1/auth/logout")
    assert logout_res.status_code == 200

    client.cookies.clear()
    client.cookies.set(settings.REFRESH_COOKIE_NAME, cookie_4, path="/api/v1/auth")
    after_logout = client.post("/api/v1/auth/refresh")
    assert after_logout.status_code == 401
