from __future__ import annotations
from collections import defaultdict
from dataclasses import dataclass, field
from app.schemas import RuleDefinition, RuleType


@dataclass(frozen=True)
class CompiledRuleIndex:
    version_id: int
    all_rules: tuple[RuleDefinition, ...]
    by_item: dict[str, tuple[RuleDefinition, ...]] = field(default_factory=dict)
    by_category: dict[str, tuple[RuleDefinition, ...]] = field(default_factory=dict)
    global_rules: tuple[RuleDefinition, ...] = ()
    exclusivity_group_bits: dict[str, int] = field(default_factory=dict)

    @classmethod
    def compile(cls, version_id: int, rules: list[RuleDefinition]) -> CompiledRuleIndex:
        active_rules = [r for r in rules if r.active]
        item_map: dict[str, list[RuleDefinition]] = defaultdict(list)
        cat_map: dict[str, list[RuleDefinition]] = defaultdict(list)
        global_list: list[RuleDefinition] = []
        groups: set[str] = set()

        for rule in active_rules:
            if rule.exclusivity_group:
                groups.add(rule.exclusivity_group)

            if rule.rule_type in (RuleType.PERCENTAGE_OFF, RuleType.FIXED_OFF):
                if rule.target_type == "item" and rule.target_id:
                    item_map[rule.target_id].append(rule)
                elif rule.target_type == "category" and rule.target_id:
                    cat_map[rule.target_id].append(rule)
            elif rule.rule_type == RuleType.BUY_X_GET_Y:
                if rule.buy_target_type == "item" and rule.buy_target_id:
                    item_map[rule.buy_target_id].append(rule)
                elif rule.buy_target_type == "category" and rule.buy_target_id:
                    cat_map[rule.buy_target_id].append(rule)
            elif rule.rule_type == RuleType.BUNDLE_PRICE:
                if rule.bundle_items:
                    # Index by the first item/category in bundle (must be present for bundle to match)
                    first = rule.bundle_items[0]
                    if first.target_type == "item":
                        item_map[first.target_id].append(rule)
                    else:
                        cat_map[first.target_id].append(rule)
            elif rule.rule_type in (RuleType.ORDER_THRESHOLD, RuleType.NTH_VISIT_MONTH):
                global_list.append(rule)
            elif rule.rule_type == RuleType.ONCE_PER_30_DAYS:
                if rule.target_type == "item" and rule.target_id:
                    item_map[rule.target_id].append(rule)
                elif rule.target_type == "category" and rule.target_id:
                    cat_map[rule.target_id].append(rule)
                else:
                    global_list.append(rule)

        group_bits = {g: (1 << idx) for idx, g in enumerate(sorted(groups))}

        return cls(
            version_id=version_id,
            all_rules=tuple(active_rules),
            by_item={k: tuple(v) for k, v in item_map.items()},
            by_category={k: tuple(v) for k, v in cat_map.items()},
            global_rules=tuple(global_list),
            exclusivity_group_bits=group_bits,
        )

    def find_candidates(self, skus: set[str], categories: set[str]) -> list[RuleDefinition]:
        seen: set[str] = set()
        candidates: list[RuleDefinition] = []

        for sku in skus:
            for r in self.by_item.get(sku, ()):
                if r.rule_id not in seen:
                    seen.add(r.rule_id)
                    candidates.append(r)

        for cat in categories:
            for r in self.by_category.get(cat, ()):
                if r.rule_id not in seen:
                    seen.add(r.rule_id)
                    candidates.append(r)

        for r in self.global_rules:
            if r.rule_id not in seen:
                seen.add(r.rule_id)
                candidates.append(r)

        return candidates
