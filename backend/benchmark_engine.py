import random
import statistics
import time
from app.engine.compiler import CompiledRuleIndex
from app.engine.evaluator import price_cart
from app.schemas import CartLineInput, CustomerContext, RuleDefinition
from locustfile import build_500_rules


def main():
    raw_rules = build_500_rules()
    rules = [RuleDefinition.model_validate(r) for r in raw_rules]
    index = CompiledRuleIndex.compile(1, rules)
    ctx = CustomerContext(customer_id="bench-cust", branch_id="b1", monthly_visit_count=2, used_30d_rule_ids=[])

    latencies_ms = []
    for _ in range(500):
        lines = [
            CartLineInput(
                sku=f"sku-{random.randint(0, 299)}",
                category=f"cat-{random.randint(0, 29)}",
                qty=random.randint(1, 2),
                unit_price_minor=random.randint(500, 3000),
            )
            for _ in range(30)
        ]
        t0 = time.perf_counter()
        price_cart(index, lines, ctx)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    latencies_ms.sort()
    p50 = statistics.median(latencies_ms)
    p95 = latencies_ms[int(0.95 * len(latencies_ms))]
    p99 = latencies_ms[int(0.99 * len(latencies_ms))]
    print(f"500 active rules, 30-line cart (500 runs): p50={p50:.3f}ms, p95={p95:.3f}ms, p99={p99:.3f}ms, max={max(latencies_ms):.3f}ms")


if __name__ == "__main__":
    main()
