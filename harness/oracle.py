"""
Independent brute-force reference oracle for cross-checking the production
Branch-and-Bound solver on small/medium carts without sharing any engine code.
"""
from itertools import product


def oracle_best_total(rules: list[dict], lines: list[dict]) -> int:
    units = []
    for l in lines:
        for _ in range(l["qty"]):
            units.append({"sku": l["sku"], "cat": l["category"], "price": l["unit_price_minor"]})
    subtotal = sum(u["price"] for u in units)

    item_rules = [r for r in rules if r["rule_type"] in ("percentage_off", "fixed_off") and r.get("active", True)]
    bogo_rules = [r for r in rules if r["rule_type"] == "buy_x_get_y" and r.get("active", True)]
    order_rules = [r for r in rules if r["rule_type"] == "order_threshold" and r.get("active", True)]

    best_total = subtotal

    # Enumerate subsets of BOGO rules (for small rule sets <= 8)
    for bogo_mask in range(1 << len(bogo_rules)):
        used = [False] * len(units)
        used_groups = set()
        saving = 0
        valid = True

        for r_idx, r in enumerate(bogo_rules):
            if not (bogo_mask & (1 << r_idx)):
                continue
            grp = r.get("exclusivity_group")
            if grp and grp in used_groups:
                valid = False
                break
            buy_pool = [
                i for i, u in enumerate(units)
                if not used[i] and (
                    (r["buy_target_type"] == "item" and u["sku"] == r["buy_target_id"]) or
                    (r["buy_target_type"] == "category" and u["cat"] == r["buy_target_id"])
                )
            ]
            buy_pool.sort(key=lambda i: -units[i]["price"])
            if len(buy_pool) < r["buy_qty"]:
                valid = False
                break
            chosen_buy = set(buy_pool[: r["buy_qty"]])
            get_pool = [
                i for i, u in enumerate(units)
                if not used[i] and i not in chosen_buy and (
                    (r["get_target_type"] == "item" and u["sku"] == r["get_target_id"]) or
                    (r["get_target_type"] == "category" and u["cat"] == r["get_target_id"])
                )
            ]
            get_pool.sort(key=lambda i: units[i]["price"])
            if len(get_pool) < r["get_qty"]:
                valid = False
                break
            chosen_get = get_pool[: r["get_qty"]]
            for i in chosen_buy | set(chosen_get):
                used[i] = True
            if grp:
                used_groups.add(grp)
            saving += sum(units[i]["price"] for i in chosen_get)

        if not valid:
            continue

        # Assign remaining units to best eligible item_rule
        for i, u in enumerate(units):
            if used[i]:
                continue
            best_u_sav = 0
            for r in item_rules:
                grp = r.get("exclusivity_group")
                if grp and grp in used_groups:
                    continue
                match = (
                    (r["target_type"] == "item" and u["sku"] == r["target_id"]) or
                    (r["target_type"] == "category" and u["cat"] == r["target_id"])
                )
                if not match:
                    continue
                if r["rule_type"] == "percentage_off":
                    d = (u["price"] * r["percent"]) // 100
                else:
                    d = min(u["price"], r["amount_minor"])
                if d > best_u_sav:
                    best_u_sav = d
            saving += best_u_sav

        rem = subtotal - saving
        for r in order_rules:
            if rem >= r["min_spend_minor"]:
                if r["discount_type"] == "fixed":
                    saving += min(rem, r["discount_value"])
                else:
                    saving += (rem * r["discount_value"]) // 100
                break

        best_total = min(best_total, subtotal - saving)

    return best_total
