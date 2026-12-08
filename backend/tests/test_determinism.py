from app.engine.compiler import CompiledRuleIndex
from app.engine.evaluator import price_cart
from app.schemas import CartLineInput, CustomerContext, RuleDefinition, RuleType


def test_determinism_1000_runs():
    rules = [
        RuleDefinition(
            rule_id="R-A",
            rule_type=RuleType.PERCENTAGE_OFF,
            target_type="item",
            target_id="shirt",
            percent=20,
            priority=10,
            exclusivity_group="G1",
        ),
        RuleDefinition(
            rule_id="R-B",
            rule_type=RuleType.FIXED_OFF,
            target_type="item",
            target_id="shirt",
            amount_minor=400,
            priority=10,
            exclusivity_group="G1",
        ),
        RuleDefinition(
            rule_id="R-C",
            rule_type=RuleType.BUY_X_GET_Y,
            buy_target_type="item",
            buy_target_id="shirt",
            buy_qty=2,
            get_target_type="item",
            get_target_id="cap",
            get_qty=1,
            priority=5,
        ),
        RuleDefinition(
            rule_id="R-D",
            rule_type=RuleType.ORDER_THRESHOLD,
            min_spend_minor=3000,
            discount_type="fixed",
            discount_value=500,
            priority=1,
            stackable=True,
        ),
    ]
    index = CompiledRuleIndex.compile(12, rules)
    lines = [
        CartLineInput(sku="shirt", category="apparel", qty=2, unit_price_minor=2000),
        CartLineInput(sku="cap", category="accessories", qty=1, unit_price_minor=1000),
    ]
    ctx = CustomerContext(customer_id="cust-det", branch_id="b1")

    baseline_total, baseline_trace = None, None
    for _ in range(1000):
        _, _, total, _, trace = price_cart(index, lines, ctx)
        dumped = trace.model_dump(mode="json")
        if baseline_total is None:
            baseline_total = total
            baseline_trace = dumped
        else:
            assert total == baseline_total
            assert dumped == baseline_trace
