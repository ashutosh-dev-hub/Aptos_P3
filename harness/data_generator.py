import random


def generate_500_rules(seed: int = 42) -> list[dict]:
    rng = random.Random(seed)
    rules = []
    for i in range(250):
        rules.append({
            "rule_id": f"H-PCT-{i}",
            "rule_type": "percentage_off",
            "target_type": "item",
            "target_id": f"sku-{i}",
            "percent": rng.randint(5, 30),
            "priority": rng.randint(1, 20),
        })
    for i in range(150):
        rules.append({
            "rule_id": f"H-FIX-{i}",
            "rule_type": "fixed_off",
            "target_type": "category",
            "target_id": f"cat-{i % 30}",
            "amount_minor": rng.choice([100, 150, 200, 300]),
            "priority": rng.randint(1, 15),
        })
    for i in range(95):
        rules.append({
            "rule_id": f"H-BOGO-{i}",
            "rule_type": "buy_x_get_y",
            "buy_target_type": "item",
            "buy_target_id": f"sku-{i}",
            "buy_qty": 2,
            "get_target_type": "item",
            "get_target_id": f"sku-{i + 1}",
            "get_qty": 1,
            "priority": 25,
        })
    for i in range(5):
        rules.append({
            "rule_id": f"H-ORD-{i}",
            "rule_type": "order_threshold",
            "min_spend_minor": 5000 + i * 2500,
            "discount_type": "fixed",
            "discount_value": 500 + i * 100,
            "stackable": True,
        })
    return rules


def generate_cart(num_lines: int = 30, seed: int = 99) -> list[dict]:
    rng = random.Random(seed)
    return [
        {
            "sku": f"sku-{rng.randint(0, 299)}",
            "category": f"cat-{rng.randint(0, 29)}",
            "qty": rng.randint(1, 3),
            "unit_price_minor": rng.randint(400, 3500),
        }
        for _ in range(num_lines)
    ]
