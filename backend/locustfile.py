import random
import requests
from locust import FastHttpUser, between, events, task


def build_500_rules():
    rules = []
    for i in range(250):
        rules.append(
            {
                "rule_id": f"PCT-ITEM-{i}",
                "rule_type": "percentage_off",
                "target_type": "item",
                "target_id": f"sku-{i}",
                "percent": 10 + (i % 15),
                "priority": i % 10,
            }
        )
    for i in range(150):
        rules.append(
            {
                "rule_id": f"FIX-CAT-{i}",
                "rule_type": "fixed_off",
                "target_type": "category",
                "target_id": f"cat-{i % 30}",
                "amount_minor": 100 + (i % 5) * 50,
                "priority": i % 5,
            }
        )
    for i in range(95):
        rules.append(
            {
                "rule_id": f"BOGO-{i}",
                "rule_type": "buy_x_get_y",
                "buy_target_type": "item",
                "buy_target_id": f"sku-{i}",
                "buy_qty": 2,
                "get_target_type": "item",
                "get_target_id": f"sku-{i + 1}",
                "get_qty": 1,
                "priority": 20,
            }
        )
    for i in range(5):
        rules.append(
            {
                "rule_id": f"ORD-{i}",
                "rule_type": "order_threshold",
                "min_spend_minor": 5000 + i * 2000,
                "discount_type": "fixed",
                "discount_value": 500 + i * 100,
                "stackable": True,
            }
        )
    return rules


def build_30_line_cart():
    return [
        {
            "sku": f"sku-{random.randint(0, 299)}",
            "category": f"cat-{random.randint(0, 29)}",
            "qty": random.randint(1, 3),
            "unit_price_minor": random.randint(500, 3000),
        }
        for _ in range(30)
    ]


@events.test_start.add_listener
def seed_rules_once(environment, **kwargs):
    host = environment.host or "http://127.0.0.1:8000"
    try:
        health = requests.get(f"{host}/health", timeout=5).json()
        if health.get("active_rules_count", 0) < 500:
            r = requests.post(
                f"{host}/api/v1/rules/versions",
                json={"created_by": "locust", "rules": build_500_rules()},
                headers={"X-Admin-Key": "aptos-admin-secret"},
                timeout=10,
            )
            if r.status_code == 200:
                vid = r.json()["version_id"]
                requests.post(
                    f"{host}/api/v1/rules/versions/{vid}/publish",
                    headers={"X-Admin-Key": "aptos-admin-secret"},
                    timeout=10,
                )
    except Exception:
        pass


class PricingUser(FastHttpUser):
    wait_time = between(0.01, 0.03)

    @task(10)
    def quote_30_line_cart(self):
        self.client.post(
            "/api/v1/quotes",
            json={
                "customer_id": f"cust-{random.randint(1, 500)}",
                "branch_id": f"branch-{random.randint(1, 50)}",
                "lines": build_30_line_cart(),
                "customer_context": {
                    "customer_id": "cust-fast",
                    "branch_id": "branch-1",
                    "monthly_visit_count": 2,
                    "used_30d_rule_ids": [],
                },
            },
        )
