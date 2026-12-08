import random
import requests
from locust import FastHttpUser, between, events, task
from data_generator import generate_500_rules, generate_cart


@events.test_start.add_listener
def seed_rules_once(environment, **kwargs):
    host = environment.host or "http://127.0.0.1:8000"
    try:
        health = requests.get(f"{host}/health", timeout=5).json()
        if health.get("active_rules_count", 0) < 500:
            r = requests.post(
                f"{host}/api/v1/rules/versions",
                json={"created_by": "harness-locust", "rules": generate_500_rules()},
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


class HarnessPricingUser(FastHttpUser):
    wait_time = between(0.01, 0.03)

    @task
    def quote_30_line_cart(self):
        self.client.post(
            "/api/v1/quotes",
            json={
                "customer_id": f"cust-{random.randint(1, 500)}",
                "branch_id": f"branch-{random.randint(1, 50)}",
                "lines": generate_cart(30, seed=random.randint(1, 10000)),
                "customer_context": {
                    "customer_id": "cust-fast",
                    "branch_id": "branch-1",
                    "monthly_visit_count": 2,
                    "used_30d_rule_ids": [],
                },
            },
        )
