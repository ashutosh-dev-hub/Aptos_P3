"""
Standalone verification harness that cross-checks the running API against the
independent pricing oracle and invariant checker.
"""
import argparse
import sys
import requests
from data_generator import generate_cart, generate_500_rules
from invariant_checker import check_quote_invariants
from oracle import oracle_best_total

ADMIN_HDR = {"X-Admin-Key": "aptos-admin-secret"}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="http://127.0.0.1:8000")
    args = parser.parse_args()

    # 1. Cross-check against independent oracle on adversarial shirt/cap + random carts
    adv_rules = [
        {
            "rule_id": "X",
            "rule_type": "buy_x_get_y",
            "buy_target_type": "item",
            "buy_target_id": "shirt",
            "buy_qty": 2,
            "get_target_type": "item",
            "get_target_id": "cap",
            "get_qty": 1,
        },
        {
            "rule_id": "Y",
            "rule_type": "percentage_off",
            "target_type": "item",
            "target_id": "shirt",
            "percent": 40,
        },
    ]
    rv = requests.post(f"{args.host}/api/v1/rules/versions", json={"created_by": "harness", "rules": adv_rules}, headers=ADMIN_HDR, timeout=5)
    rv.raise_for_status()
    vid = rv.json()["version_id"]
    requests.post(f"{args.host}/api/v1/rules/versions/{vid}/publish", headers=ADMIN_HDR, timeout=5).raise_for_status()

    shirt_cap = [
        {"sku": "shirt", "category": "apparel", "qty": 2, "unit_price_minor": 2000},
        {"sku": "cap", "category": "acc", "qty": 1, "unit_price_minor": 1000},
    ]
    q = requests.post(f"{args.host}/api/v1/quotes", json={"customer_id": "h-1", "branch_id": "b1", "lines": shirt_cap}, timeout=5).json()
    expected = oracle_best_total(adv_rules, shirt_cap)
    assert q["total_minor"] == expected == 3400, f"Oracle mismatch: {q['total_minor']} != {expected}"
    errs = check_quote_invariants(q)
    assert not errs, f"Invariant errors: {errs}"

    # 2. Publish 500 rules and check 20 random 30-line carts for invariants + replay
    rules_500 = generate_500_rules()
    rv500 = requests.post(f"{args.host}/api/v1/rules/versions", json={"created_by": "harness", "rules": rules_500}, headers=ADMIN_HDR, timeout=10)
    rv500.raise_for_status()
    vid500 = rv500.json()["version_id"]
    requests.post(f"{args.host}/api/v1/rules/versions/{vid500}/publish", headers=ADMIN_HDR, timeout=10).raise_for_status()

    for i in range(20):
        cart = generate_cart(30, seed=100 + i)
        res = requests.post(f"{args.host}/api/v1/quotes", json={"customer_id": f"h-c-{i}", "branch_id": "b1", "lines": cart}, timeout=5).json()
        errs = check_quote_invariants(res)
        assert not errs, f"Cart {i} invariant errors: {errs}"
        rep = requests.get(f"{args.host}/api/v1/quotes/{res['quote_id']}/replay", timeout=5).json()
        assert rep["matches_original"] is True, f"Replay mismatch for {res['quote_id']}"

    print("HARNESS PASSED: Oracle cross-check + 20x 30-line invariant & replay checks succeeded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
