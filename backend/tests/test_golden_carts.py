import pytest
from app.engine.compiler import CompiledRuleIndex
from app.engine.evaluator import price_cart
from app.schemas import BundleItemSpec, CartLineInput, CustomerContext, RuleDefinition, RuleType


def _r(rule_id: str, rtype: RuleType, **kw) -> RuleDefinition:
    return RuleDefinition(rule_id=rule_id, rule_type=rtype, **kw)


def _ctx(cid="cust-1", visit=1, used=None) -> CustomerContext:
    return CustomerContext(
        customer_id=cid,
        branch_id="b1",
        monthly_visit_count=visit,
        used_30d_rule_ids=used or [],
    )


def _line(sku: str, cat: str, qty: int, price: int) -> CartLineInput:
    return CartLineInput(sku=sku, category=cat, qty=qty, unit_price_minor=price)


# 40-cart Golden Pack (including 10 adversarial carts where greedy selection fails)
GOLDEN_CASES = [
    # 1. Worked Example: Greedy fails (2 shirts @ 2000, 1 cap @ 1000; B2G1=1000 vs 40% shirts=1600 -> 3400)
    (
        "greedy_fail_01_shirt_cap",
        [
            _r("X", RuleType.BUY_X_GET_Y, buy_target_type="item", buy_target_id="shirt", buy_qty=2, get_target_type="item", get_target_id="cap", get_qty=1, priority=10),
            _r("Y", RuleType.PERCENTAGE_OFF, target_type="item", target_id="shirt", percent=40, priority=5),
        ],
        [_line("shirt", "apparel", 2, 2000), _line("cap", "acc", 1, 1000)],
        _ctx(),
        3400,
    ),
    # 2. Greedy fails: Bundle ($25 for burger+fries+soda = $30 -> save 500) vs 25% off burger ($20 -> 500) + 50% off fries ($5 -> 250) + 50% off soda ($5 -> 250) = save 1000
    (
        "greedy_fail_02_bundle_vs_item_pct",
        [
            _r("B1", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="burger", qty=1), BundleItemSpec(target_type="item", target_id="fries", qty=1), BundleItemSpec(target_type="item", target_id="soda", qty=1)], bundle_price_minor=2500),
            _r("P1", RuleType.PERCENTAGE_OFF, target_type="item", target_id="burger", percent=25),
            _r("P2", RuleType.PERCENTAGE_OFF, target_type="item", target_id="fries", percent=50),
            _r("P3", RuleType.PERCENTAGE_OFF, target_type="item", target_id="soda", percent=50),
        ],
        [_line("burger", "food", 1, 2000), _line("fries", "food", 1, 500), _line("soda", "drink", 1, 500)],
        _ctx(),
        2000,
    ),
    # 3. Greedy fails: Buy 1 A ($10) get 1 B ($8) free (save 800) vs Buy 1 B ($8) get 1 C ($7) free (save 700) + 50% off A (save 500) = 1200!
    (
        "greedy_fail_03_chain_bogo",
        [
            _r("R1", RuleType.BUY_X_GET_Y, buy_target_type="item", buy_target_id="A", buy_qty=1, get_target_type="item", get_target_id="B", get_qty=1),
            _r("R2", RuleType.BUY_X_GET_Y, buy_target_type="item", buy_target_id="B", buy_qty=1, get_target_type="item", get_target_id="C", get_qty=1),
            _r("R3", RuleType.PERCENTAGE_OFF, target_type="item", target_id="A", percent=50),
        ],
        [_line("A", "cat", 1, 1000), _line("B", "cat", 1, 800), _line("C", "cat", 1, 700)],
        _ctx(),
        1300,
    ),
    # 4. Greedy fails: Exclusivity group G1: Rule P (bundle save 600) vs Rule Q (order threshold 1000 off >= 3000)
    (
        "greedy_fail_04_exclusivity_group_bundle_vs_order",
        [
            _r("P", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="x", qty=2)], bundle_price_minor=2400, exclusivity_group="G1"),
            _r("Q", RuleType.ORDER_THRESHOLD, min_spend_minor=3000, discount_type="fixed", discount_value=1000, exclusivity_group="G1"),
        ],
        [_line("x", "cat", 2, 1500)],
        _ctx(),
        2000,
    ),
    # 5. Greedy fails: 2 bundles compete; Bundle A (items X+Y, save 700) blocks Bundle B (Y+Z, save 600) + 50% off X (save 500) -> B+50%X = 1100 > 700
    (
        "greedy_fail_05_overlapping_bundles",
        [
            _r("BA", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="X", qty=1), BundleItemSpec(target_type="item", target_id="Y", qty=1)], bundle_price_minor=1300),
            _r("BB", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="Y", qty=1), BundleItemSpec(target_type="item", target_id="Z", qty=1)], bundle_price_minor=1400),
            _r("PX", RuleType.PERCENTAGE_OFF, target_type="item", target_id="X", percent=50),
        ],
        [_line("X", "c", 1, 1000), _line("Y", "c", 1, 1000), _line("Z", "c", 1, 1000)],
        _ctx(),
        1900,
    ),
    # 6. Greedy fails: Fixed off 400 on item M (greedy if higher priority) vs 50% off M ($10 -> 500)
    (
        "greedy_fail_06_priority_vs_best_price",
        [
            _r("F1", RuleType.FIXED_OFF, target_type="item", target_id="M", amount_minor=400, priority=100),
            _r("P1", RuleType.PERCENTAGE_OFF, target_type="item", target_id="M", percent=50, priority=1),
        ],
        [_line("M", "c", 1, 1000)],
        _ctx(),
        500,
    ),
    # 7. Greedy fails: Buy 2 shoes get 1 sock free (sock=500) vs 30% off shoes (2*2000*0.3=1200) + 20% off sock (100) = 1300
    (
        "greedy_fail_07_shoes_socks",
        [
            _r("BOGO", RuleType.BUY_X_GET_Y, buy_target_type="item", buy_target_id="shoe", buy_qty=2, get_target_type="item", get_target_id="sock", get_qty=1, priority=50),
            _r("SHOE30", RuleType.PERCENTAGE_OFF, target_type="item", target_id="shoe", percent=30, priority=10),
            _r("SOCK20", RuleType.PERCENTAGE_OFF, target_type="item", target_id="sock", percent=20, priority=10),
        ],
        [_line("shoe", "footwear", 2, 2000), _line("sock", "footwear", 1, 500)],
        _ctx(),
        3200,
    ),
    # 8. Greedy fails: Category 15% off (2 items: $10 + $20 = save 450) vs Item2 40% off ($20 = save 800) -> Item2 takes 40%, Item1 takes 15% = 950!
    (
        "greedy_fail_08_cat_vs_item_partial",
        [
            _r("CAT15", RuleType.PERCENTAGE_OFF, target_type="category", target_id="drinks", percent=15),
            _r("ITEM40", RuleType.PERCENTAGE_OFF, target_type="item", target_id="latte", percent=40),
        ],
        [_line("tea", "drinks", 1, 1000), _line("latte", "drinks", 1, 2000)],
        _ctx(),
        2050,
    ),
    # 9. Greedy fails: Buy 3 get 1 cheapest free vs 25% off all 4
    (
        "greedy_fail_09_b3g1_vs_pct",
        [
            _r("B3G1", RuleType.BUY_X_GET_Y, buy_target_type="category", buy_target_id="pizza", buy_qty=3, get_target_type="category", get_target_id="pizza", get_qty=1),
            _r("PCT25", RuleType.PERCENTAGE_OFF, target_type="category", target_id="pizza", percent=25),
        ],
        [_line("margherita", "pizza", 3, 1200), _line("garlic_bread", "pizza", 1, 400)],
        _ctx(),
        3000,  # 25% of 4000 = 1000 saving (vs 400 from B3G1)
    ),
    # 10. Greedy fails: Bundle + Order Threshold
    (
        "greedy_fail_10_bundle_plus_threshold",
        [
            _r("BND", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="a", qty=1), BundleItemSpec(target_type="item", target_id="b", qty=1)], bundle_price_minor=1500, exclusivity_group="G"),
            _r("PCT", RuleType.PERCENTAGE_OFF, target_type="item", target_id="a", percent=30, exclusivity_group="G"),
            _r("ORD", RuleType.ORDER_THRESHOLD, min_spend_minor=1500, discount_type="fixed", discount_value=200, stackable=True),
        ],
        [_line("a", "c", 1, 1000), _line("b", "c", 1, 1000)],
        _ctx(),
        1300,  # Bundle (1500) + ORD (200) = 1300
    ),
    # 11-15: Percentage & Fixed discounts
    ("pct_item_simple", [_r("R", RuleType.PERCENTAGE_OFF, target_type="item", target_id="burger", percent=10)], [_line("burger", "food", 2, 1000)], _ctx(), 1800),
    ("pct_cat_simple", [_r("R", RuleType.PERCENTAGE_OFF, target_type="category", target_id="food", percent=20)], [_line("burger", "food", 1, 1000), _line("fries", "food", 1, 500)], _ctx(), 1200),
    ("fixed_item_clamped", [_r("R", RuleType.FIXED_OFF, target_type="item", target_id="gum", amount_minor=500)], [_line("gum", "candy", 1, 200)], _ctx(), 0),
    ("fixed_cat_multi", [_r("R", RuleType.FIXED_OFF, target_type="category", target_id="drinks", amount_minor=150)], [_line("cola", "drinks", 2, 300)], _ctx(), 300),
    ("no_matching_rules", [_r("R", RuleType.PERCENTAGE_OFF, target_type="item", target_id="pizza", percent=50)], [_line("burger", "food", 1, 1000)], _ctx(), 1000),

    # 16-20: Buy X Get Y (cheapest free)
    ("bogo_same_cat_cheapest_free", [_r("R", RuleType.BUY_X_GET_Y, buy_target_type="category", buy_target_id="tea", buy_qty=1, get_target_type="category", get_target_id="tea", get_qty=1)], [_line("expensive_tea", "tea", 1, 1000), _line("cheap_tea", "tea", 1, 400)], _ctx(), 1000),
    ("bogo_insufficient_qty", [_r("R", RuleType.BUY_X_GET_Y, buy_target_type="item", buy_target_id="taco", buy_qty=2, get_target_type="item", get_target_id="taco", get_qty=1)], [_line("taco", "mex", 2, 500)], _ctx(), 1000),
    ("b2g1_same_sku", [_r("R", RuleType.BUY_X_GET_Y, buy_target_type="item", buy_target_id="taco", buy_qty=2, get_target_type="item", get_target_id="taco", get_qty=1)], [_line("taco", "mex", 3, 500)], _ctx(), 1000),
    ("b1g1_cross_cat", [_r("R", RuleType.BUY_X_GET_Y, buy_target_type="category", buy_target_id="mains", buy_qty=1, get_target_type="category", get_target_id="sides", get_qty=1)], [_line("steak", "mains", 1, 2500), _line("salad", "sides", 1, 700), _line("soup", "sides", 1, 500)], _ctx(), 2500 + 700),
    ("bogo_zero_price_get", [_r("R", RuleType.BUY_X_GET_Y, buy_target_type="item", buy_target_id="a", buy_qty=1, get_target_type="item", get_target_id="b", get_qty=1)], [_line("a", "c", 1, 1000), _line("b", "c", 1, 0)], _ctx(), 1000),

    # 21-25: Bundle Price
    ("bundle_exact_match", [_r("B", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="a", qty=1), BundleItemSpec(target_type="item", target_id="b", qty=1)], bundle_price_minor=1200)], [_line("a", "c", 1, 800), _line("b", "c", 1, 700)], _ctx(), 1200),
    ("bundle_not_worth_it", [_r("B", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="a", qty=1), BundleItemSpec(target_type="item", target_id="b", qty=1)], bundle_price_minor=2000)], [_line("a", "c", 1, 800), _line("b", "c", 1, 700)], _ctx(), 1500),
    ("bundle_missing_item", [_r("B", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="a", qty=1), BundleItemSpec(target_type="item", target_id="b", qty=1)], bundle_price_minor=1000)], [_line("a", "c", 2, 800)], _ctx(), 1600),
    ("bundle_category_match", [_r("B", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="category", target_id="main", qty=1), BundleItemSpec(target_type="category", target_id="drink", qty=1)], bundle_price_minor=1000)], [_line("pasta", "main", 1, 1200), _line("water", "drink", 1, 300)], _ctx(), 1000),
    ("bundle_plus_extra_item", [_r("B", RuleType.BUNDLE_PRICE, bundle_items=[BundleItemSpec(target_type="item", target_id="a", qty=2)], bundle_price_minor=1500)], [_line("a", "c", 3, 1000)], _ctx(), 2500),

    # 26-30: Order Threshold
    ("order_threshold_met_fixed", [_r("O", RuleType.ORDER_THRESHOLD, min_spend_minor=5000, discount_type="fixed", discount_value=1000)], [_line("a", "c", 5, 1000)], _ctx(), 4000),
    ("order_threshold_not_met", [_r("O", RuleType.ORDER_THRESHOLD, min_spend_minor=5000, discount_type="fixed", discount_value=1000)], [_line("a", "c", 4, 1000)], _ctx(), 4000),
    ("order_threshold_met_pct", [_r("O", RuleType.ORDER_THRESHOLD, min_spend_minor=3000, discount_type="percentage", discount_value=10)], [_line("a", "c", 3, 1000)], _ctx(), 2700),
    ("order_threshold_stackable_with_item", [_r("I", RuleType.FIXED_OFF, target_type="item", target_id="a", amount_minor=100), _r("O", RuleType.ORDER_THRESHOLD, min_spend_minor=2000, discount_type="fixed", discount_value=500, stackable=True)], [_line("a", "c", 3, 1000)], _ctx(), 2200),
    ("order_threshold_2_non_stackable", [_r("O1", RuleType.ORDER_THRESHOLD, min_spend_minor=2000, discount_type="fixed", discount_value=300, stackable=False), _r("O2", RuleType.ORDER_THRESHOLD, min_spend_minor=2000, discount_type="fixed", discount_value=500, stackable=False)], [_line("a", "c", 3, 1000)], _ctx(), 2500),

    # 31-35: Nth Visit & Once per 30 Days
    ("nth_visit_exact_match", [_r("N3", RuleType.NTH_VISIT_MONTH, nth_visit=3, discount_type="fixed", discount_value=500)], [_line("a", "c", 1, 2000)], _ctx(visit=3), 1500),
    ("nth_visit_exact_miss", [_r("N3", RuleType.NTH_VISIT_MONTH, nth_visit=3, discount_type="fixed", discount_value=500)], [_line("a", "c", 1, 2000)], _ctx(visit=2), 2000),
    ("nth_visit_every_3rd", [_r("E3", RuleType.NTH_VISIT_MONTH, nth_visit=3, every_nth=True, discount_type="percentage", discount_value=10)], [_line("a", "c", 1, 2000)], _ctx(visit=6), 1800),
    ("once_30d_eligible", [_r("O30", RuleType.ONCE_PER_30_DAYS, discount_type="fixed", discount_value=700)], [_line("a", "c", 1, 2000)], _ctx(used=[]), 1300),
    ("once_30d_exhausted", [_r("O30", RuleType.ONCE_PER_30_DAYS, discount_type="fixed", discount_value=700)], [_line("a", "c", 1, 2000)], _ctx(used=["O30"]), 2000),

    # 36-40: Exclusivity, Tie-Break, Inactive, Stackable
    ("exclusivity_group_picks_best", [_r("P", RuleType.PERCENTAGE_OFF, target_type="item", target_id="a", percent=10, exclusivity_group="G"), _r("Q", RuleType.PERCENTAGE_OFF, target_type="item", target_id="a", percent=15, exclusivity_group="G")], [_line("a", "c", 1, 1000)], _ctx(), 850),
    ("inactive_rule_ignored", [_r("R", RuleType.PERCENTAGE_OFF, target_type="item", target_id="a", percent=50, active=False)], [_line("a", "c", 1, 1000)], _ctx(), 1000),
    ("tie_break_priority_wins", [_r("A", RuleType.FIXED_OFF, target_type="item", target_id="x", amount_minor=500, priority=1, exclusivity_group="G"), _r("B", RuleType.FIXED_OFF, target_type="item", target_id="x", amount_minor=500, priority=10, exclusivity_group="G")], [_line("x", "c", 1, 1000)], _ctx(), 500),
    ("stackable_item_rules", [_r("S1", RuleType.FIXED_OFF, target_type="item", target_id="x", amount_minor=200, stackable=False), _r("S2", RuleType.ORDER_THRESHOLD, min_spend_minor=500, discount_type="fixed", discount_value=100, stackable=True)], [_line("x", "c", 1, 1000)], _ctx(), 700),
    ("exact_spread_3_lines_total", [_r("ORD", RuleType.ORDER_THRESHOLD, min_spend_minor=1000, discount_type="fixed", discount_value=1000)], [_line("a", "c", 1, 1000), _line("b", "c", 1, 1000), _line("c", "c", 1, 1000)], _ctx(), 2000),
]


@pytest.mark.parametrize("name,rules,lines,ctx,expected_total", GOLDEN_CASES, ids=[c[0] for c in GOLDEN_CASES])
def test_40_golden_carts(name, rules, lines, ctx, expected_total):
    index = CompiledRuleIndex.compile(1, rules)
    subtotal, discount, total, allocs, trace = price_cart(index, lines, ctx)
    assert total == expected_total, f"{name}: expected {expected_total}, got {total}, trace={trace}"
    assert subtotal - discount == total
    assert sum(a.discount_minor for a in allocs) == discount


def test_worked_example_exclusivity_trace():
    rules = [
        _r("P", RuleType.PERCENTAGE_OFF, target_type="item", target_id="a", percent=10, exclusivity_group="G"),
        _r("Q", RuleType.PERCENTAGE_OFF, target_type="item", target_id="a", percent=15, exclusivity_group="G"),
    ]
    index = CompiledRuleIndex.compile(12, rules)
    _, _, total, _, trace = price_cart(index, [_line("a", "c", 1, 1000)], _ctx())
    assert total == 850
    assert [a.rule for a in trace.applied] == ["Q"]
    assert any(r.rule == "P" and r.reason == "exclusive_with Q" for r in trace.rejected)
    assert trace.version == 12


def test_worked_example_tie_break_trace():
    rules = [
        _r("R-LOW", RuleType.FIXED_OFF, target_type="item", target_id="x", amount_minor=500, priority=1, exclusivity_group="G"),
        _r("R-HIGH", RuleType.FIXED_OFF, target_type="item", target_id="x", amount_minor=500, priority=10, exclusivity_group="G"),
    ]
    index = CompiledRuleIndex.compile(1, rules)
    _, _, total, _, trace = price_cart(index, [_line("x", "c", 1, 1000)], _ctx())
    assert total == 500
    assert [a.rule for a in trace.applied] == ["R-HIGH"]
