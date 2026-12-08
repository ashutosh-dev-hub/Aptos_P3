ADMIN_HDR = {"X-Admin-Key": "aptos-admin-secret"}


def test_level3_draft_simulation(client):
    # Create baseline v2 (no discounts)
    r_v2 = client.post("/api/v1/rules/versions", headers=ADMIN_HDR, json={"created_by": "test", "rules": []})
    v2_id = r_v2.json()["version_id"]
    client.post(f"/api/v1/rules/versions/{v2_id}/publish", headers=ADMIN_HDR)

    # Create 3 historical quotes
    for _ in range(3):
        res = client.post(
            "/api/v1/quotes",
            json={
                "customer_id": "cust-sim",
                "branch_id": "b1",
                "lines": [{"sku": "burger", "category": "food", "qty": 2, "unit_price_minor": 1000}],
            },
        )
        assert res.status_code == 200
        assert res.json()["total_minor"] == 2000

    # Create draft v3 (20% off burgers) WITHOUT publishing
    r_v3 = client.post(
        "/api/v1/rules/versions",
        headers=ADMIN_HDR,
        json={
            "created_by": "marketing",
            "rules": [
                {
                    "rule_id": "SIM-20",
                    "rule_type": "percentage_off",
                    "target_type": "item",
                    "target_id": "burger",
                    "percent": 20,
                }
            ],
        },
    )
    v3_id = r_v3.json()["version_id"]

    from app.services.audit_queue import audit_queue
    audit_queue.flush_once()
    sim = client.post("/api/v1/simulations", headers=ADMIN_HDR, json={"draft_version_id": v3_id, "lookback_days": 7})
    assert sim.status_code == 200
    data = sim.json()
    assert data["quotes_evaluated"] == 3
    assert data["baseline_total_minor"] == 6000
    assert data["simulated_total_minor"] == 4800
    assert data["total_delta_minor"] == -1200
    assert data["affected_quotes"] == 3
