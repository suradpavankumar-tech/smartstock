from datetime import datetime
from app.utils_time import utc_now
from decimal import Decimal

from sqlalchemy import Column, DateTime, ForeignKey, Integer, Numeric, String

from app.database import Base


class CashShift(Base):
    __tablename__ = "cash_shifts"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="RESTRICT"), nullable=False, index=True)
    opening_float = Column(Numeric(12, 2), nullable=False)
    cash_sales = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    cash_khata_collections = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    cash_expenses = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    cash_refunds = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    expected_cash = Column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    counted_cash = Column(Numeric(12, 2), nullable=True)
    variance = Column(Numeric(12, 2), nullable=True)
    status = Column(String(10), default="OPEN", nullable=False, index=True)
    opened_at = Column(DateTime, default=utc_now, nullable=False)
    closed_at = Column(DateTime, nullable=True)
