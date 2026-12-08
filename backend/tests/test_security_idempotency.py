from datetime import timedelta
from app.models import CustomerRedemption, utcnow


def test_admin_auth_required_for_publish_and_simulation(client):
    res = client.post("/api/v1/rules/versions", json={"created_by": "hacker", "rules": []})
    assert res.status_code == 401

    res_pub = client.post("/api/v1/rules/versions/1/publish")
    assert res_pub.status_code == 401

    res_sim = client.post("/api/v1/simulations", json={"draft_version_id": 1, "lookback_days": 7})
    assert res_sim.status_code == 401


def test_order_reserve_idempotency_key(client):
    payload = {
        "customer_id": "cust-idem",
        "branch_id": "b1",
        "lines": [{"sku": "burger", "category": "food", "qty": 1, "unit_price_minor": 1000}],
    }
    hdr = {"Idempotency-Key": "idem-key-123"}
    r1 = client.post("/api/v1/orders/reserve", json=payload, headers=hdr)
    r2 = client.post("/api/v1/orders/reserve", json=payload, headers=hdr)
    assert r1.status_code == 200
    assert r2.status_code == 200
    assert r1.json()["order_id"] == r2.json()["order_id"]


def test_expired_reservation_does_not_block_customer(client, db_session):
    session, _, _ = db_session
    admin = {"X-Admin-Key": "aptos-admin-secret"}
    rv = client.post(
        "/api/v1/rules/versions",
        headers=admin,
        json={
            "created_by": "test",
            "rules": [
                {
                    "rule_id": "ONCE-EXP",
                    "rule_type": "once_per_30_days",
                    "discount_type": "fixed",
                    "discount_value": 400,
                }
            ],
        },
    )
    vid = rv.json()["version_id"]
    client.post(f"/api/v1/rules/versions/{vid}/publish", headers=admin)

    # Insert an already-expired RESERVED claim
    expired_claim = CustomerRedemption(
        redemption_id="exp-1",
        customer_id="cust-exp",
        rule_id="ONCE-EXP",
        order_id="old-order",
        status="RESERVED",
        expires_at=utcnow() - timedelta(minutes=5),
        redeemed_at=utcnow() - timedelta(minutes=20),
    )
    session.add(expired_claim)
    session.commit()

    res = client.post(
        "/api/v1/orders/reserve",
        json={
            "customer_id": "cust-exp",
            "branch_id": "b1",
            "lines": [{"sku": "burger", "category": "food", "qty": 1, "unit_price_minor": 1000}],
        },
    )
    assert res.status_code == 200
    assert res.json()["total_minor"] == 600


def test_invalid_cart_input_rejected(client):
    res = client.post(
        "/api/v1/quotes",
        json={"customer_id": "c1", "branch_id": "b1", "lines": []},
    )
    assert res.status_code == 422
