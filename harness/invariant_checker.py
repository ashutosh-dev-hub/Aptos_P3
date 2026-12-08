def check_quote_invariants(quote: dict) -> list[str]:
    errors = []
    sub = quote["subtotal_minor"]
    disc = quote["discount_minor"]
    tot = quote["total_minor"]

    if sub - disc != tot:
        errors.append(f"subtotal({sub}) - discount({disc}) != total({tot})")
    if tot < 0:
        errors.append(f"negative total: {tot}")

    allocs = quote["line_allocations"]
    if sum(a["discount_minor"] for a in allocs) != disc:
        errors.append("line_allocations discount sum != total discount_minor")
    if sum(a["net_minor"] for a in allocs) != tot:
        errors.append("line_allocations net sum != total_minor")
    for a in allocs:
        if not (0 <= a["discount_minor"] <= a["gross_minor"]):
            errors.append(f"line {a['line_id']} discount out of bounds")
        if a["gross_minor"] - a["discount_minor"] != a["net_minor"]:
            errors.append(f"line {a['line_id']} gross - disc != net")

    # Unit exclusivity check among applied non-order rules
    seen_units = set()
    for app in quote["trace"]["applied"]:
        for u in app["units"]:
            if u == "ORDER":
                continue
            if u in seen_units:
                errors.append(f"unit {u} used by multiple applied rules")
            seen_units.add(u)

    return errors
