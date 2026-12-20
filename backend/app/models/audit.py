from datetime import datetime
from app.utils_time import utc_now
from sqlalchemy import Column, Integer, String, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.database import Base

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(Integer, ForeignKey("businesses.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    action = Column(String(100), nullable=False)  # CREATE_INVOICE, CANCEL_INVOICE, STOCK_ADJUST, LOGIN, EXPORT_DATA, IMPORT_DATA, etc.
    entity_type = Column(String(50), nullable=True)  # invoice, product, stock, purchase, user
    entity_id = Column(String(100), nullable=True)
    details_json = Column(Text, nullable=True)
    ip_address = Column(String(50), nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)

    business = relationship("Business", back_populates="audit_logs")
    user = relationship("User")
