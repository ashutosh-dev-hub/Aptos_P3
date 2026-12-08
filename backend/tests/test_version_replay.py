from concurrent.futures import ThreadPoolExecutor


ADMIN_HDR = {"X-Admin-Key": "aptos-admin-secret"}


def test_mid_load_version_publish_and_200_replays(client):
    # Publish v2 (10% off shirt)
    r_v2 = client.post(
        "/api/v1/rules/versions",
        headers=ADMIN_HDR,
        json={
            "created_by": "test",
            "rules": [
                {
                    "rule_id": "R10",
                    "rule_type": "percentage_off",
                    "target_type": "item",
                    "target_id": "shirt",
                    "percent": 10,
                }
            ],
        },
    )
    assert r_v2.status_code == 200
    v2_id = r_v2.json()["version_id"]
    assert client.post(f"/api/v1/rules/versions/{v2_id}/publish", headers=ADMIN_HDR).status_code == 200

    # Create v3 draft (25% off shirt + $2 off cap)
    r_v3 = client.post(
        "/api/v1/rules/versions",
        headers=ADMIN_HDR,
        json={
            "created_by": "test",
            "rules": [
                {
                    "rule_id": "R25",
                    "rule_type": "percentage_off",
                    "target_type": "item",
                    "target_id": "shirt",
                    "percent": 25,
                },
                {
                    "rule_id": "RCAP",
                    "rule_type": "fixed_off",
                    "target_type": "item",
                    "target_id": "cap",
                    "amount_minor": 200,
                },
            ],
        },
    )
    assert r_v3.status_code == 200
    v3_id = r_v3.json()["version_id"]

    payload = {
        "customer_id": "cust-replay",
        "branch_id": "b1",
        "lines": [
            {"sku": "shirt", "category": "apparel", "qty": 1, "unit_price_minor": 2000},
            {"sku": "cap", "category": "acc", "qty": 1, "unit_price_minor": 1000},
        ],
    }

    quotes = []
    # 100 quotes before publish, publish mid-load, 100 quotes after
    for i in range(200):
        if i == 100:
            pub = client.post(f"/api/v1/rules/versions/{v3_id}/publish", headers=ADMIN_HDR)
            assert pub.status_code == 200
        res = client.post("/api/v1/quotes", json=payload)
        assert res.status_code == 200
        data = res.json()
        quotes.append(data)
        if data["version_id"] == v2_id:
            assert data["total_minor"] == 2800
        elif data["version_id"] == v3_id:
            assert data["total_minor"] == 2300
        else:
            raise AssertionError(f"Unexpected version {data['version_id']}")

    # Replay all 200 quotes and verify exact match
    for q in quotes:
        rep = client.get(f"/api/v1/quotes/{q['quote_id']}/replay")
        assert rep.status_code == 200
        rdata = rep.json()
        assert rdata["matches_original"] is True
        assert rdata["replayed_total_minor"] == q["total_minor"]
        assert rdata["version_id"] == q["version_id"]
