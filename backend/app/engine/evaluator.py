from __future__ import annotations
from app.engine.allocator import allocate_discount
from app.engine.compiler import CompiledRuleIndex
from app.engine.solver import expand_cart_units, solve_best_price
from app.schemas import (
    CartLineInput,
    CustomerContext,
    LineAllocation,
    PricingTrace,
)


def price_cart(
    index: CompiledRuleIndex,
    lines: list[CartLineInput],
    customer_ctx: CustomerContext,
) -> tuple[int, int, int, list[LineAllocation], PricingTrace]:
    """
    Pure, deterministic, DB-free cart pricing function.

    Returns:
        (subtotal_minor, discount_minor, total_minor, line_allocations, trace)
    """
    skus = {line.sku for line in lines}
    categories = {line.category for line in lines}
    candidates = index.find_candidates(skus, categories)

    subtotal_minor, total_saving, applied_opts, trace = solve_best_price(
        lines=lines,
        candidate_rules=candidates,
        customer_ctx=customer_ctx,
        group_bits=index.exclusivity_group_bits,
        version_id=index.version_id,
    )

    units = expand_cart_units(lines)
    line_gross = [line.qty * line.unit_price_minor for line in lines]
    line_discounts = [0] * len(lines)

    # 1. Allocate item-level and multi-unit discounts directly to their affected lines
    order_level_saving = 0
    for opt in applied_opts:
        if opt.is_order_level:
            order_level_saving += opt.saving
            continue
        # Distribute opt.saving across the unit prices in opt.unit_indices
        unit_prices = [units[i].price_minor for i in opt.unit_indices]
        unit_allocs = allocate_discount(opt.saving, unit_prices)
        for u_idx, u_disc in zip(opt.unit_indices, unit_allocs):
            line_discounts[units[u_idx].line_index] += u_disc

    # 2. Spread order-level discounts across remaining line net amounts
    #    using Largest Remainder (ties to the last line)
    if order_level_saving > 0:
        remaining_per_line = [max(0, line_gross[i] - line_discounts[i]) for i in range(len(lines))]
        order_allocs = allocate_discount(order_level_saving, remaining_per_line)
        for i, d in enumerate(order_allocs):
            line_discounts[i] += d

    line_allocations: list[LineAllocation] = []
    for i, line in enumerate(lines):
        lid = line.line_id or f"line-{i + 1}"
        gross = line_gross[i]
        disc = line_discounts[i]
        line_allocations.append(
            LineAllocation(
                line_id=lid,
                sku=line.sku,
                category=line.category,
                qty=line.qty,
                unit_price_minor=line.unit_price_minor,
                gross_minor=gross,
                discount_minor=disc,
                net_minor=gross - disc,
            )
        )

    total_minor = subtotal_minor - total_saving
    return subtotal_minor, total_saving, total_minor, line_allocations, trace
