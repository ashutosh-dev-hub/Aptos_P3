from __future__ import annotations
import threading
import uuid
from datetime import timedelta
from sqlalchemy import and_, or_, text
from sqlalchemy.orm import Session
from app.config import settings
from app.engine.allocator import allocate_discount
from app.engine.compiler import CompiledRuleIndex
from app.engine.evaluator import price_cart
from app.models import (
    CustomerRedemption,
    CustomerVisit,
    Order,
    OrderLine,
    utcnow,
)
from app.schemas import (
    CustomerContext,
    OrderReserveRequest,
    OrderResponse,
    ReturnLineRequest,
    ReturnResponse,
    RuleType,
)

# In-process lock map for SQLite/single-process fallback when Postgres advisory locks aren't used
_customer_locks_guard = threading.Lock()
_customer_locks: dict[str, threading.Lock] = {}


def _get_customer_lock(customer_id: str) -> threading.Lock:
    with _customer_locks_guard:
        if customer_id not in _customer_locks:
            _customer_locks[customer_id] = threading.Lock()
        return _customer_locks[customer_id]


def get_customer_context(db: Session, customer_id: str, branch_id: str) -> CustomerContext:
    now = utcnow()
    month_key = now.strftime("%Y-%m")
    cutoff_30d = now - timedelta(days=30)

    visit_row = db.get(CustomerVisit, (customer_id, month_key))
    next_visit = (visit_row.visit_count + 1) if visit_row else 1

    active_claims = (
        db.query(CustomerRedemption.rule_id)
        .filter(
            CustomerRedemption.customer_id == customer_id,
            or_(
                and_(
                    CustomerRedemption.status == "COMMITTED",
                    CustomerRedemption.redeemed_at > cutoff_30d,
                ),
                and_(
                    CustomerRedemption.status == "RESERVED",
                    CustomerRedemption.expires_at > now,
                ),
            ),
        )
        .all()
    )
    used_rules = sorted({row[0] for row in active_claims})

    return CustomerContext(
        customer_id=customer_id,
        branch_id=branch_id,
        monthly_visit_count=next_visit,
        used_30d_rule_ids=used_rules,
    )


def _acquire_customer_xact_lock(db: Session, customer_id: str) -> None:
    dialect = db.bind.dialect.name if db.bind is not None else "sqlite"
    if dialect == "postgresql":
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:cid))"), {"cid": customer_id})


def reserve_order(
    db: Session,
    index: CompiledRuleIndex,
    req: OrderReserveRequest,
    idempotency_key: str | None = None,
) -> OrderResponse:
    if idempotency_key:
        existing = db.query(Order).filter(Order.idempotency_key == idempotency_key).first()
        if existing is not None:
            ol_rows = (
                db.query(OrderLine)
                .filter(OrderLine.order_id == existing.order_id)
                .order_by(OrderLine.line_index)
                .all()
            )
            from app.schemas import LineAllocation, PricingTrace
            return OrderResponse(
                order_id=existing.order_id,
                quote_id=existing.quote_id,
                customer_id=existing.customer_id,
                branch_id=existing.branch_id,
                version_id=existing.version_id,
                status=existing.status,
                subtotal_minor=existing.subtotal_minor,
                discount_minor=existing.discount_minor,
                total_minor=existing.total_minor,
                line_allocations=[
                    LineAllocation(
                        line_id=l.line_id,
                        sku=l.sku,
                        category=l.category,
                        qty=l.qty,
                        unit_price_minor=l.unit_price_minor,
                        gross_minor=l.gross_minor,
                        discount_minor=l.discount_minor,
                        net_minor=l.net_minor,
                    )
                    for l in ol_rows
                ],
                trace=PricingTrace(applied=[], rejected=[], version=existing.version_id),
            )

    lock = _get_customer_lock(req.customer_id)
    with lock:
        _acquire_customer_xact_lock(db, req.customer_id)
        now = utcnow()
        ctx = get_customer_context(db, req.customer_id, req.branch_id)
        subtotal, discount, total, line_allocs, trace = price_cart(index, req.lines, ctx)

        order_id = str(uuid.uuid4())
        rule_by_id = {r.rule_id: r for r in index.all_rules}

        for applied in trace.applied:
            rule_obj = rule_by_id.get(applied.rule)
            if rule_obj and rule_obj.rule_type == RuleType.ONCE_PER_30_DAYS:
                claim = CustomerRedemption(
                    redemption_id=str(uuid.uuid4()),
                    customer_id=req.customer_id,
                    rule_id=rule_obj.rule_id,
                    order_id=order_id,
                    status="RESERVED",
                    expires_at=now + timedelta(seconds=settings.reservation_ttl_seconds),
                    redeemed_at=now,
                )
                db.add(claim)

        order = Order(
            order_id=order_id,
            idempotency_key=idempotency_key,
            quote_id=req.quote_id,
            customer_id=req.customer_id,
            branch_id=req.branch_id,
            version_id=index.version_id,
            subtotal_minor=subtotal,
            discount_minor=discount,
            total_minor=total,
            status="PENDING",
            created_at=now,
        )
        db.add(order)

        for i, alloc in enumerate(line_allocs):
            ol = OrderLine(
                line_id=str(uuid.uuid4()),
                order_id=order_id,
                line_index=i,
                sku=alloc.sku,
                category=alloc.category,
                qty=alloc.qty,
                unit_price_minor=alloc.unit_price_minor,
                gross_minor=alloc.gross_minor,
                discount_minor=alloc.discount_minor,
                net_minor=alloc.net_minor,
                returned_qty=0,
            )
            db.add(ol)

        db.commit()

        return OrderResponse(
            order_id=order_id,
            quote_id=req.quote_id,
            customer_id=req.customer_id,
            branch_id=req.branch_id,
            version_id=index.version_id,
            status="PENDING",
            subtotal_minor=subtotal,
            discount_minor=discount,
            total_minor=total,
            line_allocations=line_allocs,
            trace=trace,
        )


def confirm_order(db: Session, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise ValueError(f"Order {order_id} not found")
    if order.status == "CONFIRMED":
        return order
    if order.status != "PENDING":
        raise ValueError(f"Cannot confirm order in status {order.status}")

    now = utcnow()
    order.status = "CONFIRMED"
    order.confirmed_at = now

    db.query(CustomerRedemption).filter(
        CustomerRedemption.order_id == order_id,
        CustomerRedemption.status == "RESERVED",
    ).update({"status": "COMMITTED", "redeemed_at": now})

    month_key = now.strftime("%Y-%m")
    visit = db.get(CustomerVisit, (order.customer_id, month_key))
    if visit is None:
        visit = CustomerVisit(customer_id=order.customer_id, month_key=month_key, visit_count=1)
        db.add(visit)
    else:
        visit.visit_count += 1

    db.commit()
    db.refresh(order)
    return order


def cancel_order(db: Session, order_id: str) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise ValueError(f"Order {order_id} not found")
    if order.status == "CANCELLED":
        return order

    order.status = "CANCELLED"
    db.query(CustomerRedemption).filter(
        CustomerRedemption.order_id == order_id,
        CustomerRedemption.status == "RESERVED",
    ).update({"status": "RELEASED"})

    db.commit()
    db.refresh(order)
    return order


def return_order_line(db: Session, order_id: str, req: ReturnLineRequest) -> ReturnResponse:
    order = db.get(Order, order_id)
    if order is None:
        raise ValueError(f"Order {order_id} not found")

    line = db.get(OrderLine, req.line_id)
    if line is None or line.order_id != order_id:
        raise ValueError(f"OrderLine {req.line_id} not found on order {order_id}")

    remaining_qty = line.qty - line.returned_qty
    if req.qty > remaining_qty:
        raise ValueError(f"Cannot return {req.qty} units; only {remaining_qty} remaining")

    # Compute exact per-unit net amounts using largest remainder so sum of all units == line.net_minor
    unit_gross = [line.unit_price_minor] * line.qty
    unit_discounts = allocate_discount(line.discount_minor, unit_gross)
    unit_nets = [g - d for g, d in zip(unit_gross, unit_discounts)]

    start_idx = line.returned_qty
    end_idx = start_idx + req.qty
    refund_minor = sum(unit_nets[start_idx:end_idx])

    line.returned_qty = end_idx
    order.status = "PARTIALLY_RETURNED"
    db.commit()

    return ReturnResponse(
        order_id=order_id,
        line_id=line.line_id,
        returned_qty=req.qty,
        refund_minor=refund_minor,
        order_status=order.status,
    )
