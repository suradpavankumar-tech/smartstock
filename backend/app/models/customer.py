from datetime import datetime, timezone
from app.utils_time import utc_now
from decimal import Decimal
from sqlalchemy import Boolean, Column, Integer, String, DateTime, ForeignKey, Numeric, Text, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base


def _utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(255), nullable=False, index=True)
    phone = Column(String(20), nullable=True, index=True)
    email = Column(String(255), nullable=True)
    address = Column(Text, nullable=True)
    gstin = Column(String(20), nullable=True)
    outstanding_balance = Column(Numeric(12, 2), default=Decimal("0.00"))
    loyalty_points = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    created_at = Column(DateTime, default=utc_now)

    business = relationship("Business", back_populates="customers")
    invoices = relationship("Invoice", back_populates="customer")
    payments = relationship("CustomerPayment", back_populates="customer", cascade="all, delete-orphan")


class CustomerPayment(Base):
    __tablename__ = "customer_payments"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(Integer, ForeignKey("customers.id", ondelete="CASCADE"), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    payment_method = Column(String(32), default="CASH", nullable=False)
    reference_note = Column(Text, nullable=True)
    idempotency_key = Column(String(120), nullable=True, index=True)
    unallocated_legacy_applied = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    is_reversed = Column(Boolean, default=False, nullable=False, index=True)
    reversed_at = Column(DateTime, nullable=True)
    reversed_reason = Column(String(255), nullable=True)
    reversed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=_utc_now_naive, index=True)

    __table_args__ = (
        UniqueConstraint("business_id", "idempotency_key", name="uq_customer_payment_idempotency"),
    )

    business = relationship("Business")
    customer = relationship("Customer", back_populates="payments")
    created_by = relationship("User", foreign_keys=[created_by_user_id])
    reversed_by = relationship("User", foreign_keys=[reversed_by_user_id])
    allocations = relationship(
        "CustomerPaymentAllocation",
        back_populates="payment",
        cascade="all, delete-orphan",
    )


class CustomerPaymentAllocation(Base):
    __tablename__ = "customer_payment_allocations"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    payment_id = Column(Integer, ForeignKey("customer_payments.id", ondelete="CASCADE"), nullable=False, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id", ondelete="RESTRICT"), nullable=False, index=True)
    allocated_amount = Column(Numeric(12, 2), nullable=False)
    created_at = Column(DateTime, default=_utc_now_naive)

    payment = relationship("CustomerPayment", back_populates="allocations")
    invoice = relationship("Invoice", back_populates="payment_allocations")
