from concurrent.futures import ThreadPoolExecutor
import requests

HOST = "http://localhost:8080"
HDR = {"X-Admin-Key": "aptos-admin-secret"}


def main():
    rv = requests.post(
        f"{HOST}/api/v1/rules/versions",
        json={
            "created_by": "pg-test",
            "rules": [
                {
                    "rule_id": "PG-30D",
                    "rule_type": "once_per_30_days",
                    "discount_type": "fixed",
                    "discount_value": 500,
                }
            ],
        },
        headers=HDR,
        timeout=10,
    ).json()
    vid = rv["version_id"]
    requests.post(f"{HOST}/api/v1/rules/versions/{vid}/publish", headers=HDR, timeout=10).raise_for_status()

    def attempt(i: int):
        return requests.post(
            f"{HOST}/api/v1/orders/reserve",
            json={
                "customer_id": "pg-conc-cust-live",
                "branch_id": f"branch-{i % 50}",
                "lines": [{"sku": "burger", "category": "food", "qty": 1, "unit_price_minor": 1500}],
            },
            timeout=15,
        ).json()

    with ThreadPoolExecutor(max_workers=32) as pool:
        results = list(pool.map(attempt, range(200)))

    winners = [r for r in results if r["total_minor"] == 1000]
    losers = [r for r in results if r["total_minor"] == 1500]
    print(f"PG_200_CONCURRENT: winners={len(winners)}, losers={len(loses) if 'loses' in locals() else len(losers)}")
    assert len(winners) == 1, f"Expected 1 winner, got {len(winners)}"
    assert len(losers) == 199, f"Expected 199 losers, got {len(losers)}"


if __name__ == "__main__":
    main()
