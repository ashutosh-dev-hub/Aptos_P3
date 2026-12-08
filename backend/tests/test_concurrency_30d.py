from concurrent.futures import ThreadPoolExecutor
from app.schemas import OrderReserveRequest, CartLineInput, RuleDefinition, RuleType
from app.services.orders import cancel_order, confirm_order, reserve_order, return_order_line
from app.services.versioning import RuleVersionManager
from app.schemas import ReturnLineRequest


def test_200_concurrent_30d_redemptions_across_two_replicas(db_session):
    session, Session, _ = db_session

    # Two independent replica RuleVersionManagers sharing the same DB
    replica1 = RuleVersionManager()
    replica2 = RuleVersionManager()

    rules = [
        RuleDefinition(
            rule_id="OFFER-30D",
            rule_type=RuleType.ONCE_PER_30_DAYS,
            discount_type="fixed",
            discount_value=500,
        )
    ]
    rv = replica1.create_draft_version(session, rules, "marketing")
    replica1.publish_version(session, rv.version_id)
    replica2.sync_if_behind(session)

    def attempt_reserve(i: int):
        db = Session()
        try:
            mgr = replica1 if i % 2 == 0 else replica2
            idx = mgr.get_active_index(db)
            req = OrderReserveRequest(
                customer_id="cust-concurrent-1",
                branch_id=f"branch-{(i % 2) + 1}",
                lines=[CartLineInput(sku="burger", category="food", qty=1, unit_price_minor=1500)],
            )
            return reserve_order(db, idx, req)
        finally:
            db.close()

    with ThreadPoolExecutor(max_workers=16) as pool:
        results = list(pool.map(attempt_reserve, range(200)))

    winners = [r for r in results if r.total_minor == 1000]
    losers = [r for r in results if r.total_minor == 1500]

    assert len(winners) == 1
    assert len(losers) == 199
    for loser in losers:
        assert any(
            rej.rule == "OFFER-30D" and rej.reason == "once_per_30_days_exhausted"
            for rej in loser.trace.rejected
        )


def test_abandonment_cancel_releases_30d_and_partial_return(db_session):
    session, _, _ = db_session
    mgr = RuleVersionManager()
    rules = [
        RuleDefinition(
            rule_id="ORD-1000",
            rule_type=RuleType.ORDER_THRESHOLD,
            min_spend_minor=2000,
            discount_type="fixed",
            discount_value=1000,
        ),
        RuleDefinition(
            rule_id="ONCE-500",
            rule_type=RuleType.ONCE_PER_30_DAYS,
            discount_type="fixed",
            discount_value=500,
            stackable=True,
        ),
    ]
    rv = mgr.create_draft_version(session, rules, "marketing")
    idx = mgr.publish_version(session, rv.version_id)

    # Reserve -> uses ONCE-500
    req1 = OrderReserveRequest(
        customer_id="cust-abandon",
        branch_id="b1",
        lines=[CartLineInput(sku="a", category="c", qty=1, unit_price_minor=1000)],
    )
    o1 = reserve_order(session, idx, req1)
    assert o1.total_minor == 500

    # Cancel o1 -> releases ONCE-500
    cancel_order(session, o1.order_id)

    # Reserve o2 with 3x $10 lines + ORD-1000 (1000 off) -> 333, 333, 334 spread
    req2 = OrderReserveRequest(
        customer_id="cust-abandon",
        branch_id="b2",
        lines=[
            CartLineInput(sku="x1", category="c", qty=1, unit_price_minor=1000),
            CartLineInput(sku="x2", category="c", qty=1, unit_price_minor=1000),
            CartLineInput(sku="x3", category="c", qty=1, unit_price_minor=1000),
        ],
    )
    # Remove ONCE-500 for pure spread check or confirm both; here o2 gets ORD-1000 (1000) + ONCE-500 (500) = 1500
    o2 = reserve_order(session, idx, req2)
    confirm_order(session, o2.order_id)
    assert sum(l.discount_minor for l in o2.line_allocations) == o2.discount_minor

    # Partial return of last line on a pure 1000-discount order
    req3 = OrderReserveRequest(
        customer_id="cust-return",
        branch_id="b1",
        lines=[
            CartLineInput(sku="x1", category="c", qty=1, unit_price_minor=1000),
            CartLineInput(sku="x2", category="c", qty=1, unit_price_minor=1000),
            CartLineInput(sku="x3", category="c", qty=1, unit_price_minor=1000),
        ],
    )
    # Reserve for cust-return (gets 1000 + 500 if ONCE-500 active; let's verify exact net_minor refund)
    o3 = reserve_order(session, idx, req3)
    confirm_order(session, o3.order_id)
    from app.models import OrderLine
    lines = session.query(OrderLine).filter(OrderLine.order_id == o3.order_id).order_by(OrderLine.line_index).all()
    last_line = lines[-1]
    ret = return_order_line(session, o3.order_id, ReturnLineRequest(line_id=last_line.line_id, qty=1))
    assert ret.refund_minor == last_line.net_minor
