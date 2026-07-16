from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Numeric
from datetime import datetime, UTC
from app.database import Base


class Operation(Base):
    __tablename__ = "operations"

    id = Column(String, primary_key=True, index=True)  # Это operationId
    amount = Column(Numeric(10, 2), nullable=False)
    currency = Column(String, nullable=False)
    description = Column(String, nullable=True)
    status = Column(String, nullable=False, default="CREATED")
    provider_payment_id = Column(String, nullable=True, index=True)


class Event(Base):
    __tablename__ = "events"

    id = Column(Integer, primary_key=True, index=True,
                autoincrement=True)  # Это eventId
    operation_id = Column(String, ForeignKey("operations.id"), nullable=False)
    type = Column(String, nullable=False)
    from_status = Column(String, nullable=True)
    to_status = Column(String, nullable=False)
    message = Column(String, nullable=False)
    occurred_at = Column(DateTime(timezone=True),
                         default=lambda: datetime.now(UTC))
