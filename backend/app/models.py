from datetime import datetime, timezone
from sqlalchemy import (
    BigInteger,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
)
from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RuleVersion(Base):
    __tablename__ = "rule_versions"

    version_id = Column(Integer, primary_key=True, autoincrement=True)
    status = Column(String(20), nullable=False, default="DRAFT")  # DRAFT, PUBLISHED, ARCHIVED
    rules_json = Column(JSON, nullable=False)
    checksum = Column(String(64), nullable=False)
    created_by = Column(String(100), nullable=False, default="marketing")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    published_at = Column(DateTime(timezone=True), nullable=True)


class ActiveVersionPointer(Base):
    __tablename__ = "active_version_pointer"

    id = Column(Integer, primary_key=True, default=1)
    version_id = Column(Integer, ForeignKey("rule_versions.version_id"), nullable=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class Quote(Base):
    __tablename__ = "quotes"

    quote_id = Column(String(36), primary_key=True)
    customer_id = Column(String(100), nullable=False, index=True)
    branch_id = Column(String(50), nullable=False)
    version_id = Column(Integer, ForeignKey("rule_versions.version_id"), nullable=False)
    cart_snapshot = Column(JSON, nullable=False)
    customer_context_snapshot = Column(JSON, nullable=False)
    subtotal_minor = Column(BigInteger, nullable=False)
    discount_minor = Column(BigInteger, nullable=False)
    total_minor = Column(BigInteger, nullable=False)
    line_allocations = Column(JSON, nullable=False)
    trace = Column(JSON, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)


class Order(Base):
    __tablename__ = "orders"

    order_id = Column(String(36), primary_key=True)
    idempotency_key = Column(String(100), nullable=True, unique=True, index=True)
    quote_id = Column(String(36), ForeignKey("quotes.quote_id"), nullable=True)
    customer_id = Column(String(100), nullable=False, index=True)
    branch_id = Column(String(50), nullable=False)
    version_id = Column(Integer, nullable=False)
    subtotal_minor = Column(BigInteger, nullable=False)
    discount_minor = Column(BigInteger, nullable=False)
    total_minor = Column(BigInteger, nullable=False)
    status = Column(String(30), nullable=False, default="PENDING")  # PENDING, CONFIRMED, CANCELLED, PARTIALLY_RETURNED
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    confirmed_at = Column(DateTime(timezone=True), nullable=True)


class OrderLine(Base):
    __tablename__ = "order_lines"

    line_id = Column(String(36), primary_key=True)
    order_id = Column(String(36), ForeignKey("orders.order_id"), nullable=False, index=True)
    line_index = Column(Integer, nullable=False)
    sku = Column(String(100), nullable=False)
    category = Column(String(100), nullable=False)
    qty = Column(Integer, nullable=False)
    unit_price_minor = Column(BigInteger, nullable=False)
    gross_minor = Column(BigInteger, nullable=False)
    discount_minor = Column(BigInteger, nullable=False)
    net_minor = Column(BigInteger, nullable=False)
    returned_qty = Column(Integer, nullable=False, default=0)


class CustomerRedemption(Base):
    __tablename__ = "customer_redemptions"

    redemption_id = Column(String(36), primary_key=True)
    customer_id = Column(String(100), nullable=False)
    rule_id = Column(String(100), nullable=False)
    order_id = Column(String(36), nullable=False, index=True)
    status = Column(String(20), nullable=False)  # RESERVED, COMMITTED, RELEASED, EXPIRED
    expires_at = Column(DateTime(timezone=True), nullable=True)
    redeemed_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    __table_args__ = (
        Index("ix_customer_rule_status", "customer_id", "rule_id", "status"),
    )


class CustomerVisit(Base):
    __tablename__ = "customer_visits"

    customer_id = Column(String(100), primary_key=True)
    month_key = Column(String(7), primary_key=True)  # YYYY-MM
    visit_count = Column(Integer, nullable=False, default=0)
