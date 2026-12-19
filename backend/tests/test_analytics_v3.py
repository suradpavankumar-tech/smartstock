"""
Unit & Integration Tests for Financial Analytics v3.0
(P&L Waterfall, Period Deltas, Profit vs Cash Flow, GST Reserve, CCC, RBI Khata Ageing, GMROI Quadrants).
"""

from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models.business import Business
from app.models.customer import Customer, CustomerPayment
from app.models.expense import Expense, ExpenseCategoryEnum
from app.models.invoice import Invoice, InvoiceItem, InvoiceStatusEnum, PaymentMethodEnum
from app.models.product import Category, Product
from app.models.purchase import POStatusEnum, PurchaseOrder, Supplier
from app.services.financial_intelligence_service import ENGINE_VERSION, get_financial_intelligence


@pytest.fixture()
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def test_financial_intelligence_v3_waterfall_cash_gst_khata_gmroi(db_session):
    today = date.today()
    now = datetime.combine(today, datetime.min.time()) + timedelta(hours=10)

    biz = Business(name="Test Kirana Mart", gstin="29ABCDE1234F1Z5")
    db_session.add(biz)
    db_session.flush()

    cat = Category(business_id=biz.id, name="Staples")
    db_session.add(cat)
    db_session.flush()

    sup = Supplier(business_id=biz.id, name="Wholesale Agro", payment_terms_days=12, is_active="YES")
    db_session.add(sup)
    db_session.flush()

    # 3 SKUs: STAR (high margin & high GMROI), CASH_TRAP (high stock, 0 sales), MARGIN_LEAK (sold below cost)
    p_star = Product(
        business_id=biz.id,
        name="Cold-Pressed Groundnut Oil 1L",
        category_id=cat.id,
        supplier_id=sup.id,
        purchase_cost=120.0,
        selling_price=180.0,
        current_stock=5.0,
    )
    p_trap = Product(
        business_id=biz.id,
        name="Premium Imported Saffron 5g",
        category_id=cat.id,
        supplier_id=sup.id,
        purchase_cost=1000.0,
        selling_price=1250.0,
        current_stock=10.0,
    )
    p_leak = Product(
        business_id=biz.id,
        name="Clearance Biscuits Pack",
        category_id=cat.id,
        supplier_id=sup.id,
        purchase_cost=50.0,
        selling_price=40.0,
        current_stock=4.0,
    )
    db_session.add_all([p_star, p_trap, p_leak])
    db_session.flush()

    # 2 Customers with Khata balances across ageing buckets
    c_fresh = Customer(
        business_id=biz.id,
        name="Ramesh",
        outstanding_balance=Decimal("1000.00"),
        created_at=now - timedelta(days=10),
    )
    c_overdue = Customer(
        business_id=biz.id,
        name="Suresh",
        outstanding_balance=Decimal("2500.00"),
        created_at=now - timedelta(days=75),
    )
    db_session.add_all([c_fresh, c_overdue])
    db_session.flush()

    # Current-period UPI invoice (paid upfront) + Current-period CREDIT invoice (on Khata)
    inv_upi = Invoice(
        business_id=biz.id,
        invoice_number="INV-101",
        subtotal=Decimal("1800.00"),
        discount_amount=Decimal("100.00"),
        tax_amount=Decimal("180.00"),
        total_amount=Decimal("1880.00"),
        total_cost=Decimal("1200.00"),
        paid_amount=Decimal("1880.00"),
        credit_amount=Decimal("0.00"),
        payment_method=PaymentMethodEnum.UPI,
        status=InvoiceStatusEnum.COMPLETED,
        created_at=now - timedelta(days=2),
    )
    inv_credit = Invoice(
        business_id=biz.id,
        invoice_number="INV-102",
        customer_id=c_fresh.id,
        subtotal=Decimal("1000.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("50.00"),
        total_amount=Decimal("1050.00"),
        total_cost=Decimal("800.00"),
        paid_amount=Decimal("50.00"),
        credit_amount=Decimal("1000.00"),
        payment_method=PaymentMethodEnum.CREDIT,
        status=InvoiceStatusEnum.COMPLETED,
        created_at=now - timedelta(days=5),
    )
    # Historical overdue credit invoice (45 days old -> SMA-1 31-60d)
    inv_old_credit = Invoice(
        business_id=biz.id,
        invoice_number="INV-050",
        customer_id=c_overdue.id,
        subtotal=Decimal("2500.00"),
        discount_amount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_amount=Decimal("2500.00"),
        total_cost=Decimal("2000.00"),
        paid_amount=Decimal("0.00"),
        credit_amount=Decimal("2500.00"),
        payment_method=PaymentMethodEnum.CREDIT,
        status=InvoiceStatusEnum.COMPLETED,
        created_at=now - timedelta(days=45),
    )
    db_session.add_all([inv_upi, inv_credit, inv_old_credit])
    db_session.flush()

    db_session.add_all([
        InvoiceItem(
            invoice_id=inv_upi.id,
            product_id=p_star.id,
            product_name=p_star.name,
            quantity=Decimal("10.000"),
            unit_price=Decimal("180.00"),
            unit_cost=Decimal("120.00"),
            tax_amount=Decimal("180.00"),
            total_amount=Decimal("1980.00"),
            total_cost=Decimal("1200.00"),
        ),
        InvoiceItem(
            invoice_id=inv_credit.id,
            product_id=p_leak.id,
            product_name=p_leak.name,
            quantity=Decimal("5.000"),
            unit_price=Decimal("40.00"),
            unit_cost=Decimal("50.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("200.00"),
            total_cost=Decimal("250.00"),
        ),
    ])

    # Khata payment collected in period
    db_session.add(
        CustomerPayment(
            business_id=biz.id,
            customer_id=c_fresh.id,
            amount=Decimal("400.00"),
            payment_method="UPI",
            created_at=now - timedelta(days=1),
        )
    )

    # Received PO with ITC of ₹80
    db_session.add(
        PurchaseOrder(
            business_id=biz.id,
            supplier_id=sup.id,
            po_number="PO-2026-01",
            status=POStatusEnum.COMPLETED,
            subtotal=Decimal("1000.00"),
            tax_amount=Decimal("80.00"),
            total_amount=Decimal("1080.00"),
            created_at=now - timedelta(days=3),
        )
    )

    # Shop Rent expense
    db_session.add(
        Expense(
            business_id=biz.id,
            category=ExpenseCategoryEnum.RENT,
            title="Shop Rent",
            amount=Decimal("300.00"),
            expense_date=today - timedelta(days=2),
        )
    )
    db_session.commit()

    start_d = today - timedelta(days=14)
    result = get_financial_intelligence(db_session, biz.id, start_date=start_d, end_date=today)

    assert result.engine_version == ENGINE_VERSION
    assert result.period_days == 15

    # P&L Waterfall check: Gross 2800 - Discounts 100 = Net 2700; COGS 2000 -> GP 700; OpEx 300 -> OpProfit 400
    wf = {step.key: step.amount for step in result.waterfall}
    assert wf["gross_sales"] == pytest.approx(2800.0, abs=0.01)
    assert wf["discounts_returns"] == pytest.approx(-100.0, abs=0.01)
    assert wf["net_sales"] == pytest.approx(2700.0, abs=0.01)
    assert wf["cogs"] == pytest.approx(-2000.0, abs=0.01)
    assert wf["gross_profit"] == pytest.approx(700.0, abs=0.01)
    assert wf["operating_expenses"] == pytest.approx(-300.0, abs=0.01)
    assert wf["operating_profit"] == pytest.approx(400.0, abs=0.01)

    # Cash vs Khata split
    assert result.cash_collected_from_sales == pytest.approx(1930.0, abs=0.01)
    assert result.khata_sales_in_period == pytest.approx(1000.0, abs=0.01)
    assert result.khata_collections_in_period == pytest.approx(400.0, abs=0.01)

    # GST Set-Aside Reserve: Output 230 - ITC 80 = 150
    assert result.gst_collected_output == pytest.approx(230.0, abs=0.01)
    assert result.gst_itc_input == pytest.approx(80.0, abs=0.01)
    assert result.gst_net_reserve == pytest.approx(150.0, abs=0.01)
    assert result.gst_itc_credit_carryforward == 0.0

    # Khata Ageing strict sum invariant
    wc = result.working_capital
    assert wc.total_pending_khata == pytest.approx(3500.0, abs=0.01)
    assert sum(b.amount for b in wc.khata_ageing) == pytest.approx(wc.total_pending_khata, abs=0.01)
    assert wc.khata_overdue_30d == pytest.approx(2500.0, abs=0.01)
    assert wc.dpo_days == pytest.approx(12.0, abs=0.1)
    assert wc.ccc_days == pytest.approx(wc.dio_days + wc.dso_days - wc.dpo_days, abs=0.2)

    # GMROI Quadrant tagging
    quad_by_name = {s.product_name: s.quadrant for s in result.gmroi_skus}
    assert quad_by_name["Cold-Pressed Groundnut Oil 1L"] == "STAR"
    assert quad_by_name["Premium Imported Saffron 5g"] == "CASH_TRAP"
    assert quad_by_name["Clearance Biscuits Pack"] == "MARGIN_LEAK"
    assert result.health_status in ("HEALTHY", "WATCH", "TIGHT")
    assert len(result.alerts) >= 2  # High rent ratio + Khata overdue 30d + Margin leak
