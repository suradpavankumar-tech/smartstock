import enum
from datetime import datetime
from app.utils_time import utc_now
from decimal import Decimal
from sqlalchemy import Boolean, Column, Integer, String, DateTime, Enum, ForeignKey, Numeric, Text, UniqueConstraint, Index, text
from sqlalchemy.orm import relationship
from app.database import Base

class PaymentMethodEnum(str, enum.Enum):
    CASH = "CASH"
    UPI = "UPI"
    CARD = "CARD"
    CREDIT = "CREDIT"
    SPLIT = "SPLIT"

class PromoCode(Base):
    __tablename__ = "promo_codes"
    __table_args__ = (
        UniqueConstraint("business_id", "code", name="uq_promo_code_business_code"),
    )

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    code = Column(String(50), nullable=False, index=True)
    description = Column(String(255), nullable=True)
    discount_type = Column(String(20), nullable=False, default="PERCENT")
    discount_value = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    min_order_amount = Column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    max_discount = Column(Numeric(12, 2), nullable=True)
    valid_from = Column(DateTime, nullable=True)
    valid_until = Column(DateTime, nullable=True)
    usage_limit = Column(Integer, nullable=True)
    times_used = Column(Integer, nullable=False, default=0)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, nullable=False, default=utc_now)

    business = relationship("Business")


class InvoiceStatusEnum(str, enum.Enum):
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    REFUNDED = "REFUNDED"

class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_number = Column(String(100), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    
    subtotal = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    tax_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)  # Total CGST + SGST or IGST
    cgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    sgst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    igst_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_cost = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)  # COGS for this invoice
    paid_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=True)  # Upfront paid amount
    credit_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=True)  # Remaining amount put on Khata
    promo_code_id = Column(Integer, ForeignKey("promo_codes.id", ondelete="SET NULL"), nullable=True, index=True)
    promo_code = Column(String(50), nullable=True)
    promo_discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    loyalty_points_earned = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    loyalty_points_redeemed = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    loyalty_discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    
    payment_method = Column(Enum(PaymentMethodEnum), default=PaymentMethodEnum.CASH, nullable=False)
    payment_status = Column(String(50), default="PAID", nullable=False)  # PAID, PENDING, REFUNDED
    status = Column(Enum(InvoiceStatusEnum), default=InvoiceStatusEnum.COMPLETED, nullable=False)
    
    idempotency_key = Column(String(100), nullable=True, index=True)
    customer_name = Column(String(255), nullable=True)
    customer_phone = Column(String(20), nullable=True)
    notes = Column(Text, nullable=True)
    cancelled_reason = Column(String(255), nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)

    __table_args__ = (
        UniqueConstraint("business_id", "invoice_number", name="uq_business_invoice_number"),
        Index(
            "uq_invoice_business_idempotency",
            "business_id",
            "idempotency_key",
            unique=True,
            sqlite_where=text("idempotency_key IS NOT NULL"),
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    business = relationship("Business", back_populates="invoices")
    customer = relationship("Customer", back_populates="invoices")
    created_by = relationship("User")
    items = relationship("InvoiceItem", back_populates="invoice", cascade="all, delete-orphan")
    returns = relationship("SalesReturn", back_populates="invoice", cascade="all, delete-orphan")
    payment_allocations = relationship("CustomerPaymentAllocation", back_populates="invoice")

class InvoiceItem(Base):
    __tablename__ = "invoice_items"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    
    product_name = Column(String(255), nullable=False)
    unit = Column(String(20), default="piece")
    quantity = Column(Numeric(12, 3), nullable=False)
    unit_price = Column(Numeric(12, 2), nullable=False)
    unit_cost = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    discount_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    tax_rate_percent = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    tax_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    total_amount = Column(Numeric(12, 2), nullable=False)
    total_cost = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)

    invoice = relationship("Invoice", back_populates="items")
    product = relationship("Product", back_populates="invoice_items")
    batch_allocations = relationship("InvoiceItemBatchAllocation", back_populates="invoice_item", cascade="all, delete-orphan")


class InvoiceItemBatchAllocation(Base):
    """Tracks exact ProductBatch deductions and return reversals per invoice line."""

    __tablename__ = "invoice_item_batch_allocations"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_item_id = Column(Integer, ForeignKey("invoice_items.id", ondelete="CASCADE"), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey("product_batches.id", ondelete="RESTRICT"), nullable=False, index=True)
    quantity_allocated = Column(Numeric(12, 3), nullable=False)
    quantity_returned = Column(Numeric(12, 3), default=Decimal("0.000"), nullable=False)
    unit_cost = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    created_at = Column(DateTime, default=utc_now)

    invoice = relationship("Invoice")
    invoice_item = relationship("InvoiceItem", back_populates="batch_allocations")
    batch = relationship("ProductBatch")

class SalesReturn(Base):
    __tablename__ = "sales_returns"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    return_number = Column(String(100), nullable=False)
    idempotency_key = Column(String(120), nullable=True, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    refund_amount = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    reason = Column(String(255), nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    __table_args__ = (
        UniqueConstraint("business_id", "idempotency_key", name="uq_sales_return_idempotency"),
    )

    invoice = relationship("Invoice", back_populates="returns")
    created_by = relationship("User")
    items = relationship("SalesReturnItem", back_populates="sales_return", cascade="all, delete-orphan")

class SalesReturnItem(Base):
    __tablename__ = "sales_return_items"

    id = Column(Integer, primary_key=True, index=True)
    sales_return_id = Column(Integer, ForeignKey("sales_returns.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="RESTRICT"), nullable=False, index=True)
    batch_id = Column(Integer, ForeignKey("product_batches.id", ondelete="SET NULL"), nullable=True, index=True)
    quantity = Column(Numeric(12, 3), nullable=False)
    refund_unit_price = Column(Numeric(12, 2), nullable=False)
    refund_subtotal = Column(Numeric(12, 2), nullable=False)
    restock_inventory = Column(String(10), default="YES")  # YES or NO (e.g. if damaged)

    sales_return = relationship("SalesReturn", back_populates="items")
    product = relationship("Product")
    batch = relationship("ProductBatch")
