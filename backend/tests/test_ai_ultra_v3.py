import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app


engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(scope="module")
def client_v3():
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)


def _register_owner(client: TestClient, email: str):
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "full_name": "Ramesh Kirana",
            "email": email,
            "password": "StrongPassword123!",
            "business_name": "Ramesh Kirana AI v3",
            "city": "Haveri",
        },
    )
    assert reg.status_code in (200, 201), reg.text
    auth = reg.json()
    return {
        "Authorization": f"Bearer {auth['access_token']}",
        "X-Business-Id": str(auth["business_id"]),
    }


def test_ai_v3_runtime_source_chips_spoken_summary_and_mc_simulator(client_v3: TestClient):
    headers = _register_owner(client_v3, "ai_v3_owner@smartstock.in")

    # 1. Runtime version is 3.0.0
    rt = client_v3.get("/api/v1/ai/runtime", headers=headers)
    assert rt.status_code == 200
    assert rt.json()["version"] == "3.0.0"

    # Seed a product
    prod = client_v3.post(
        "/api/v1/products/",
        headers=headers,
        json={
            "name": "Parle-G Gold 100g",
            "sku": "PG-AI-V3",
            "purchase_cost": 8.0,
            "selling_price": 10.0,
            "initial_stock": 25.0,
        },
    )
    assert prod.status_code in (200, 201), prod.text

    # 2. Ask What-If discount question -> uses Simulator v3 (500 MC) + emits source_chips & spoken_summary
    chat = client_v3.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={
            "message": "What if I give a 10% discount on my store?",
            "mode": "DEEP_ANALYSIS",
            "language": "en",
        },
    )
    assert chat.status_code == 200, chat.text
    asst = chat.json()["assistant_message"]
    payload = asst["payload"]
    assert payload["spoken_summary"] and len(payload["spoken_summary"]) <= 270
    chip_labels = [c["label"] for c in payload.get("source_chips", [])]
    assert any("Simulator v3" in lbl for lbl in chip_labels), f"Expected Simulator v3 chip, got {chip_labels}"
    assert "Monte Carlo" in asst["content"] or "SAFE" in asst["content"] or "CAREFUL" in asst["content"] or "RISKY" in asst["content"]


def test_ai_v3_wysiwys_approval_payload_hash_lock(client_v3: TestClient):
    headers = _register_owner(client_v3, "ai_v3_wysiwys@smartstock.in")

    # Propose an expense draft via chat
    chat = client_v3.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={
            "message": "Record expense of ₹450 for shop electricity",
            "mode": "AGENT",
            "language": "en",
        },
    )
    assert chat.status_code == 200, chat.text
    approvals = chat.json()["assistant_message"]["payload"].get("approvals", [])
    assert len(approvals) >= 1, chat.json()
    appr = approvals[0]
    assert appr.get("payload_hash") and len(appr["payload_hash"]) == 16

    # Mismatched payload_hash MUST be rejected with 409 Conflict
    bad = client_v3.post(
        f"/api/v1/ai/approvals/{appr['id']}/approve",
        headers=headers,
        json={"expected_payload_hash": "0000000000000000"},
    )
    assert bad.status_code == 409, bad.text

    # Exact matching payload_hash MUST succeed
    ok = client_v3.post(
        f"/api/v1/ai/approvals/{appr['id']}/approve",
        headers=headers,
        json={"expected_payload_hash": appr["payload_hash"]},
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "EXECUTED"


def test_ai_v3_governed_helpers_fuzzy_match_and_param_validation(client_v3: TestClient):
    from app.smartstock_ai.handlers.shared import (
        format_inr,
        ist_today,
        match_product_from_text,
        validate_query_parameters,
    )
    from app.models.product import Product

    # 1. Indian numbering format
    assert format_inr(125000) == "₹1,25,000"
    assert format_inr(-45250.5) == "-₹45,250.50"
    assert format_inr(999) == "₹999"
    assert ist_today() is not None

    # 2. Impossible parameter rejection
    assert validate_query_parameters("What if I give a -200% discount?") is not None
    assert validate_query_parameters("Forecast sales for -10 days") is not None
    assert validate_query_parameters("What if I give a 10% discount?") is None

    # 3. End-to-end invalid param rejection via chat endpoint
    headers = _register_owner(client_v3, "ai_v3_guardrails@smartstock.in")
    bad_chat = client_v3.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={"message": "What if I give a -200% discount?", "mode": "QUICK_ASSIST", "language": "en"},
    )
    assert bad_chat.status_code == 200
    assert "valid retail range" in bad_chat.json()["assistant_message"]["content"].lower()

    # 4. Financial Analytics v3.0 CFO chip wired into P&L chat + RBAC Cashier block
    pnl_chat = client_v3.post(
        "/api/v1/ai/chat",
        headers=headers,
        json={"message": "How much profit did I make this month?", "mode": "DEEP_ANALYSIS", "language": "en"},
    )
    assert pnl_chat.status_code == 200, pnl_chat.text
    chips = [c["label"] for c in pnl_chat.json()["assistant_message"]["payload"].get("source_chips", [])]
    assert any("Financial Analytics v3" in c for c in chips), f"Expected Financial Analytics v3 chip, got {chips}"

    # 5. Fuzzy product resolution ('Colgat' -> 'Colgate Strong Teeth 200g')
    db = TestingSessionLocal()
    try:
        bid = int(headers["X-Business-Id"])
        db.add(Product(business_id=bid, name="Colgate Strong Teeth 200g", purchase_cost=80.0, selling_price=105.0, current_stock=12.0))
        db.commit()
        matched = match_product_from_text(db, bid, "How much Colgat stock do I have?")
        assert matched is not None and "Colgate" in matched.name
    finally:
        db.close()

    # 6. Data-layer RBAC check: Cashier blocked from financial_intelligence
    from app.smartstock_ai.security.guard import is_tool_allowed
    assert is_tool_allowed("OWNER", "financial_intelligence") is True
    assert is_tool_allowed("MANAGER", "financial_intelligence") is True
    assert is_tool_allowed("CASHIER", "financial_intelligence") is False

