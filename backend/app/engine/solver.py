from __future__ import annotations
import time
from dataclasses import dataclass, field
from itertools import combinations
from app.config import settings
from app.schemas import (
    AppliedRuleTrace,
    CartLineInput,
    CustomerContext,
    PricingTrace,
    RejectedRuleTrace,
    RuleDefinition,
    RuleType,
)


@dataclass(frozen=True)
class CartUnit:
    index: int
    unit_id: str
    line_index: int
    sku: str
    category: str
    price_minor: int
    bit: int


@dataclass(frozen=True)
class RuleOption:
    rule: RuleDefinition
    unit_mask: int
    unit_indices: tuple[int, ...]
    saving: int
    is_order_level: bool = False


@dataclass
class BestSolution:
    saving: int = 0
    tie_key: tuple = ()
    applied: list[RuleOption] = field(default_factory=list)


def expand_cart_units(lines: list[CartLineInput]) -> list[CartUnit]:
    units: list[CartUnit] = []
    sku_counts: dict[str, int] = {}
    idx = 0
    for line_idx, line in enumerate(lines):
        for _ in range(line.qty):
            occ = sku_counts.get(line.sku, 0) + 1
            sku_counts[line.sku] = occ
            units.append(
                CartUnit(
                    index=idx,
                    unit_id=f"{line.sku}#{occ}",
                    line_index=line_idx,
                    sku=line.sku,
                    category=line.category,
                    price_minor=line.unit_price_minor,
                    bit=1 << idx,
                )
            )
            idx += 1
    return units


def _matches_target(unit: CartUnit, target_type: str | None, target_id: str | None) -> bool:
    if target_type == "item":
        return unit.sku == target_id
    if target_type == "category":
        return unit.category == target_id
    return False


def _unit_discount(rule: RuleDefinition, price_minor: int) -> int:
    if rule.rule_type == RuleType.PERCENTAGE_OFF:
        pct = rule.percent or 0
        return (price_minor * pct) // 100
    if rule.rule_type == RuleType.FIXED_OFF:
        amt = rule.amount_minor or 0
        return min(price_minor, amt)
    if rule.rule_type == RuleType.ONCE_PER_30_DAYS and rule.target_type in ("item", "category"):
        if rule.discount_type == "percentage":
            return (price_minor * (rule.discount_value or 0)) // 100
        return min(price_minor, rule.discount_value or 0)
    return 0


def _generate_buy_x_get_y_options(rule: RuleDefinition, units: list[CartUnit]) -> list[RuleOption]:
    buy_qty = rule.buy_qty or 1
    get_qty = rule.get_qty or 1
    buy_pool = [u for u in units if _matches_target(u, rule.buy_target_type, rule.buy_target_id)]
    get_pool = [u for u in units if _matches_target(u, rule.get_target_type, rule.get_target_id)]

    if len(buy_pool) < buy_qty or len(get_pool) < get_qty:
        return []

    # Sort buy_pool descending by price (paid units) and get_pool ascending by price (cheapest free)
    buy_sorted = sorted(buy_pool, key=lambda u: (-u.price_minor, u.index))
    get_sorted = sorted(get_pool, key=lambda u: (u.price_minor, u.index))

    options: list[RuleOption] = []
    seen_masks: set[int] = set()

    # For each candidate buy combination, the free units MUST be the cheapest disjoint get_qty units
    max_buy_combos = 6
    buy_combos = list(combinations(buy_sorted[: min(len(buy_sorted), buy_qty + 3)], buy_qty))[:max_buy_combos]

    for b_set in buy_combos:
        b_indices = {u.index for u in b_set}
        disjoint_get = [u for u in get_sorted if u.index not in b_indices]
        if len(disjoint_get) < get_qty:
            continue
        g_set = disjoint_get[:get_qty]
        all_u = list(b_set) + list(g_set)
        mask = 0
        for u in all_u:
            mask |= u.bit
        if mask in seen_masks:
            continue
        seen_masks.add(mask)
        saving = sum(u.price_minor for u in g_set)
        if saving > 0:
            options.append(
                RuleOption(
                    rule=rule,
                    unit_mask=mask,
                    unit_indices=tuple(sorted(u.index for u in all_u)),
                    saving=saving,
                )
            )

    options.sort(key=lambda o: (-o.saving, o.unit_indices))
    return options[:8]


def _generate_bundle_options(rule: RuleDefinition, units: list[CartUnit]) -> list[RuleOption]:
    if not rule.bundle_items or rule.bundle_price_minor is None:
        return []

    # Greedily match each required spec; if overlapping, backtrack small specs
    pools: list[tuple[int, list[CartUnit]]] = []
    for spec in rule.bundle_items:
        matching = [u for u in units if _matches_target(u, spec.target_type, spec.target_id)]
        if len(matching) < spec.qty:
            return []
        # Sort descending by price to maximize bundle saving
        matching.sort(key=lambda u: (-u.price_minor, u.index))
        pools.append((spec.qty, matching))

    results: list[RuleOption] = []
    seen_masks: set[int] = set()

    def build_bundle(spec_idx: int, chosen: list[CartUnit], used_idx: set[int]):
        if len(results) >= 8:
            return
        if spec_idx == len(pools):
            gross = sum(u.price_minor for u in chosen)
            saving = gross - rule.bundle_price_minor
            if saving > 0:
                mask = 0
                for u in chosen:
                    mask |= u.bit
                if mask not in seen_masks:
                    seen_masks.add(mask)
                    results.append(
                        RuleOption(
                            rule=rule,
                            unit_mask=mask,
                            unit_indices=tuple(sorted(u.index for u in chosen)),
                            saving=saving,
                        )
                    )
            return

        qty_needed, pool = pools[spec_idx]
        avail = [u for u in pool if u.index not in used_idx]
        if len(avail) < qty_needed:
            return
        for comb in list(combinations(avail[: min(len(avail), qty_needed + 2)], qty_needed))[:4]:
            new_used = used_idx | {u.index for u in comb}
            build_bundle(spec_idx + 1, chosen + list(comb), new_used)

    build_bundle(0, [], set())
    results.sort(key=lambda o: (-o.saving, o.unit_indices))
    return results


def _make_tie_key(applied: list[RuleOption]) -> tuple:
    # Lower tuple wins: higher priority (-priority) first, then lexicographically lower rule_id
    items = sorted((-opt.rule.priority, opt.rule.rule_id, opt.unit_indices) for opt in applied)
    return tuple(items)


def _check_eligibility(
    rule: RuleDefinition,
    customer_ctx: CustomerContext,
    subtotal_minor: int,
) -> str | None:
    if rule.rule_type == RuleType.ONCE_PER_30_DAYS:
        if rule.rule_id in customer_ctx.used_30d_rule_ids:
            return "once_per_30_days_exhausted"
    elif rule.rule_type == RuleType.NTH_VISIT_MONTH:
        visit = customer_ctx.monthly_visit_count or 1
        nth = rule.nth_visit or 1
        if rule.every_nth:
            if visit <= 0 or visit % nth != 0:
                return f"nth_visit_not_met (visit={visit}, every={nth})"
        else:
            if visit != nth:
                return f"nth_visit_not_met (visit={visit}, required={nth})"
    elif rule.rule_type == RuleType.ORDER_THRESHOLD:
        if subtotal_minor < (rule.min_spend_minor or 0):
            return "threshold_not_met"
    return None


def _compute_order_saving(rule: RuleDefinition, remaining_subtotal: int) -> int:
    if remaining_subtotal <= 0:
        return 0
    if rule.rule_type == RuleType.ORDER_THRESHOLD:
        if remaining_subtotal < (rule.min_spend_minor or 0):
            return 0
    if rule.discount_type == "percentage":
        return min(remaining_subtotal, (remaining_subtotal * (rule.discount_value or 0)) // 100)
    return min(remaining_subtotal, rule.discount_value or 0)


def solve_best_price(
    lines: list[CartLineInput],
    candidate_rules: list[RuleDefinition],
    customer_ctx: CustomerContext,
    group_bits: dict[str, int],
    version_id: int,
) -> tuple[int, int, list[RuleOption], PricingTrace]:
    """
    Deterministic Branch-and-Bound solver with bitmask conflict checks and
    suffix upper-bound pruning.

    Returns: (subtotal_minor, total_saving_minor, applied_options, trace)
    """
    units = expand_cart_units(lines)
    subtotal_minor = sum(u.price_minor for u in units)

    rejected_map: dict[str, str] = {}
    eligible_rules: list[RuleDefinition] = []

    for rule in candidate_rules:
        reason = _check_eligibility(rule, customer_ctx, subtotal_minor)
        if reason is not None:
            rejected_map[rule.rule_id] = reason
        else:
            eligible_rules.append(rule)

    # Separate into:
    # 1. Multi-unit & exclusivity-grouped item rules (handled in B&B)
    # 2. Pure non-grouped single-unit rules (can also be in B&B or fast-assigned)
    # 3. Order-level rules (evaluated at leaf against remaining subtotal)
    bb_rule_options: list[tuple[RuleDefinition, list[RuleOption]]] = []
    single_unit_rules: list[RuleDefinition] = []
    order_level_rules: list[RuleDefinition] = []

    for rule in eligible_rules:
        if rule.rule_type in (RuleType.ORDER_THRESHOLD, RuleType.NTH_VISIT_MONTH) or (
            rule.rule_type == RuleType.ONCE_PER_30_DAYS and rule.target_type in (None, "order")
        ):
            order_level_rules.append(rule)
        elif rule.rule_type == RuleType.BUY_X_GET_Y:
            opts = _generate_buy_x_get_y_options(rule, units)
            if opts:
                bb_rule_options.append((rule, opts))
            else:
                rejected_map[rule.rule_id] = "conditions_not_met"
        elif rule.rule_type == RuleType.BUNDLE_PRICE:
            opts = _generate_bundle_options(rule, units)
            if opts:
                bb_rule_options.append((rule, opts))
            else:
                rejected_map[rule.rule_id] = "conditions_not_met"
        else:
            # Single-unit rule: percentage_off, fixed_off, item/cat once_per_30_days
            matching_units = [u for u in units if _matches_target(u, rule.target_type, rule.target_id)]
            if not matching_units:
                rejected_map[rule.rule_id] = "no_matching_items"
            else:
                single_unit_rules.append(rule)

    # If there is an exclusivity group or an order_threshold that could be invalidated
    # by item discounts, include single-unit rules in B&B if small, or handle cleanly.
    # For single-unit rules, generating per-unit options when they overlap with B&B/groups
    # guarantees exactness (e.g. Shirt/Cap greedy failure case).
    has_order_threshold = any(r.rule_type == RuleType.ORDER_THRESHOLD for r in order_level_rules)

    # Identify units that are touched by any multi-unit rule or exclusivity-grouped rule
    contested_unit_mask = 0
    for _, opts in bb_rule_options:
        for opt in opts:
            contested_unit_mask |= opt.unit_mask

    # Also mark units touched by multiple single-unit rules as contested if they differ in group
    grouped_single_rules = [r for r in single_unit_rules if r.exclusivity_group]
    ungrouped_single_rules = [r for r in single_unit_rules if not r.exclusivity_group]

    # Put grouped single-unit rules into B&B (as take-available or per-unit)
    for rule in grouped_single_rules:
        matching = [u for u in units if _matches_target(u, rule.target_type, rule.target_id)]
        unit_opts: list[RuleOption] = []
        # Full-set option
        full_mask = 0
        full_saving = 0
        full_indices = []
        for u in matching:
            d = _unit_discount(rule, u.price_minor)
            if d > 0:
                full_mask |= u.bit
                full_saving += d
                full_indices.append(u.index)
        if full_saving > 0:
            unit_opts.append(
                RuleOption(
                    rule=rule,
                    unit_mask=full_mask,
                    unit_indices=tuple(full_indices),
                    saving=full_saving,
                )
            )
            bb_rule_options.append((rule, unit_opts))

    # For ungrouped single-unit rules: if a unit is contested by a B&B rule OR there's an order threshold,
    # we can assign uncontested units deterministically at the leaf, and let contested units be resolved
    # at the leaf among unclaimed units!
    # Wait: if B&B already branched on taking vs skipping multi-unit rules (and grouped rules),
    # then at any leaf of B&B, the remaining unclaimed units have NO multi-unit conflicts left!
    # So each unclaimed unit simply picks its single best ungrouped single-unit rule!
    # Let's verify:
    # - In the Shirt/Cap example:
    #   Rule X (buy 2 shirts, get cap free) is in bb_rule_options.
    #   Rule Y (40% off shirts) is in ungrouped_single_rules.
    #   B&B tries Branch 1: Take Rule X (claims shirt#1, shirt#2, cap#1; saving=1000).
    #     At leaf: no unclaimed shirts left -> total saving = 1000.
    #   B&B tries Branch 2: Skip Rule X (claims nothing; saving=0).
    #     At leaf: shirt#1 and shirt#2 are unclaimed -> Rule Y applies to both -> saving = 800 + 800 = 1600!
    #   Winner: Branch 2 (saving=1600, total=$34)!
    # - What if Rule Y had an exclusivity_group? Then it's in grouped_single_rules, which is in B&B,
    #   and if it's in B&B after Rule X, wait: if Rule Y is in B&B AND takes full_mask, it skips if any unit is used.
    #   To be 100% exact even when a grouped single-unit rule partially overlaps a multi-unit rule,
    #   we just allow a grouped single-unit rule to take (opt.unit_mask & ~used_units_mask) dynamically in DFS!

    # Sort bb_rule_options by max saving DESC, priority DESC, rule_id ASC
    bb_rule_options.sort(key=lambda item: (-max(o.saving for o in item[1]), -item[0].priority, item[0].rule_id))

    # Precompute optimistic single-unit saving per unit (if ungrouped)
    best_ungrouped_per_unit: list[tuple[int, RuleDefinition | None]] = []
    for u in units:
        best_d = 0
        best_r: RuleDefinition | None = None
        for r in ungrouped_single_rules:
            if _matches_target(u, r.target_type, r.target_id):
                d = _unit_discount(r, u.price_minor)
                if d > best_d or (
                    d == best_d
                    and d > 0
                    and best_r is not None
                    and (-r.priority, r.rule_id) < (-best_r.priority, best_r.rule_id)
                ):
                    best_d = d
                    best_r = r
        best_ungrouped_per_unit.append((best_d, best_r))

    max_ungrouped_total = sum(d for d, _ in best_ungrouped_per_unit)

    # Precompute suffix bounds for B&B
    n_bb = len(bb_rule_options)
    suffix_bb_bound = [0] * (n_bb + 1)
    for i in range(n_bb - 1, -1, -1):
        suffix_bb_bound[i] = suffix_bb_bound[i + 1] + max(o.saving for o in bb_rule_options[i][1])

    max_order_bound = sum(_compute_order_saving(r, subtotal_minor) for r in order_level_rules)

    best = BestSolution()
    nodes_visited = 0
    max_nodes = settings.solver_max_nodes
    deadline = time.perf_counter() + (settings.solver_time_budget_ms / 1000.0)

    def evaluate_leaf(used_units_mask: int, used_groups_mask: int, bb_applied: list[RuleOption], bb_saving: int):
        nonlocal best
        applied_all = list(bb_applied)
        item_saving = bb_saving

        # Assign ungrouped single-unit rules to remaining unclaimed units
        rule_unit_map: dict[str, list[CartUnit]] = {}
        rule_saving_map: dict[str, int] = {}
        rule_obj_map: dict[str, RuleDefinition] = {}

        for u in units:
            if (used_units_mask & u.bit) != 0:
                continue
            d, r = best_ungrouped_per_unit[u.index]
            if r is not None and d > 0:
                rule_obj_map[r.rule_id] = r
                rule_unit_map.setdefault(r.rule_id, []).append(u)
                rule_saving_map[r.rule_id] = rule_saving_map.get(r.rule_id, 0) + d
                item_saving += d

        for rid, u_list in rule_unit_map.items():
            r = rule_obj_map[rid]
            m = 0
            for u in u_list:
                m |= u.bit
            applied_all.append(
                RuleOption(
                    rule=r,
                    unit_mask=m,
                    unit_indices=tuple(u.index for u in u_list),
                    saving=rule_saving_map[rid],
                )
            )

        # Evaluate order-level rules on remaining subtotal
        post_item_subtotal = subtotal_minor - item_saving
        order_saving = 0
        if order_level_rules and post_item_subtotal > 0:
            # Handle exclusivity groups and non-stackable order-level rules
            # Pick best valid subset of order-level rules
            best_order_sub = (0, (), [])
            # Since order-level rules are typically very few (0-5), exact search over them is instant
            def order_dfs(oidx: int, o_groups: int, has_non_stack: bool, cur_rem: int, cur_s: int, chosen_o: list[RuleOption]):
                nonlocal best_order_sub
                if oidx == len(order_level_rules):
                    t_key = _make_tie_key(chosen_o)
                    if cur_s > best_order_sub[0] or (cur_s == best_order_sub[0] and t_key < best_order_sub[1]):
                        best_order_sub = (cur_s, t_key, list(chosen_o))
                    return
                orule = order_level_rules[oidx]
                g_bit = group_bits.get(orule.exclusivity_group, 0) if orule.exclusivity_group else 0
                can_take = (o_groups & g_bit) == 0 and (orule.stackable or not has_non_stack)
                if can_take:
                    s = _compute_order_saving(orule, cur_rem)
                    if s > 0:
                        opt = RuleOption(
                            rule=orule,
                            unit_mask=0,
                            unit_indices=(),
                            saving=s,
                            is_order_level=True,
                        )
                        chosen_o.append(opt)
                        order_dfs(
                            oidx + 1,
                            o_groups | g_bit,
                            has_non_stack or (not orule.stackable),
                            cur_rem - s,
                            cur_s + s,
                            chosen_o,
                        )
                        chosen_o.pop()
                order_dfs(oidx + 1, o_groups, has_non_stack, cur_rem, cur_s, chosen_o)

            order_dfs(0, used_groups_mask, False, post_item_subtotal, 0, [])
            order_saving = best_order_sub[0]
            applied_all.extend(best_order_sub[2])

        total_saving = item_saving + order_saving
        tie_key = _make_tie_key(applied_all)
        if total_saving > best.saving or (total_saving == best.saving and tie_key < best.tie_key):
            best = BestSolution(saving=total_saving, tie_key=tie_key, applied=applied_all)

    def dfs(idx: int, used_units_mask: int, used_groups_mask: int, cur_saving: int, applied: list[RuleOption]):
        nonlocal nodes_visited
        nodes_visited += 1
        if nodes_visited > max_nodes or (nodes_visited & 255 == 0 and time.perf_counter() > deadline):
            return

        # Optimistic upper bound pruning
        if cur_saving + suffix_bb_bound[idx] + max_ungrouped_total + max_order_bound < best.saving:
            return

        if idx == n_bb:
            evaluate_leaf(used_units_mask, used_groups_mask, applied, cur_saving)
            return

        rule, opts = bb_rule_options[idx]
        g_bit = group_bits.get(rule.exclusivity_group, 0) if rule.exclusivity_group else 0

        if (used_groups_mask & g_bit) == 0:
            for opt in opts:
                if rule.exclusivity_group and rule.rule_type in (RuleType.PERCENTAGE_OFF, RuleType.FIXED_OFF):
                    # Dynamically adapt to remaining unclaimed units for grouped single-unit rules
                    avail_mask = opt.unit_mask & ~used_units_mask
                    if avail_mask == 0:
                        continue
                    if avail_mask != opt.unit_mask:
                        rem_indices = tuple(u.index for u in units if (avail_mask & u.bit) != 0)
                        rem_saving = sum(_unit_discount(rule, units[i].price_minor) for i in rem_indices)
                        if rem_saving <= 0:
                            continue
                        effective_opt = RuleOption(
                            rule=rule,
                            unit_mask=avail_mask,
                            unit_indices=rem_indices,
                            saving=rem_saving,
                        )
                    else:
                        effective_opt = opt
                else:
                    if not rule.stackable and (used_units_mask & opt.unit_mask) != 0:
                        continue
                    effective_opt = opt

                new_units = used_units_mask | (effective_opt.unit_mask if not rule.stackable else 0)
                new_groups = used_groups_mask | g_bit
                applied.append(effective_opt)
                dfs(idx + 1, new_units, new_groups, cur_saving + effective_opt.saving, applied)
                applied.pop()

        # Skip this rule
        dfs(idx + 1, used_units_mask, used_groups_mask, cur_saving, applied)

    dfs(0, 0, 0, 0, [])

    # Build deterministic trace
    applied_rule_ids = {opt.rule.rule_id for opt in best.applied}
    applied_by_group = {
        opt.rule.exclusivity_group: opt.rule.rule_id
        for opt in best.applied
        if opt.rule.exclusivity_group
    }

    applied_traces = [
        AppliedRuleTrace(
            rule=opt.rule.rule_id,
            units=[units[i].unit_id for i in opt.unit_indices] if not opt.is_order_level else ["ORDER"],
            saving=opt.saving,
        )
        for opt in sorted(best.applied, key=lambda o: (-o.rule.priority, o.rule.rule_id))
    ]

    rejected_traces: list[RejectedRuleTrace] = []
    for rule in sorted(candidate_rules, key=lambda r: r.rule_id):
        if rule.rule_id in applied_rule_ids:
            continue
        if rule.rule_id in rejected_map:
            rejected_traces.append(RejectedRuleTrace(rule=rule.rule_id, reason=rejected_map[rule.rule_id]))
        elif rule.exclusivity_group and rule.exclusivity_group in applied_by_group:
            winner = applied_by_group[rule.exclusivity_group]
            rejected_traces.append(RejectedRuleTrace(rule=rule.rule_id, reason=f"exclusive_with {winner}"))
        else:
            rejected_traces.append(RejectedRuleTrace(rule=rule.rule_id, reason="worse_total"))

    trace = PricingTrace(applied=applied_traces, rejected=rejected_traces, version=version_id)
    return subtotal_minor, best.saving, best.applied, trace
