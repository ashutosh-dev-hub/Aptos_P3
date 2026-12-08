from __future__ import annotations


def allocate_discount(total_discount: int, line_amounts: list[int]) -> list[int]:
    """
    Spread an integer minor-unit discount across line_amounts using the
    Largest Remainder (Hamilton) method, breaking remainder ties to the last line.

    Invariants:
    - sum(result) == min(total_discount, sum(line_amounts))
    - 0 <= result[i] <= line_amounts[i] for all i
    """
    if not line_amounts or total_discount <= 0:
        return [0] * len(line_amounts)

    total_eligible = sum(line_amounts)
    if total_eligible <= 0:
        return [0] * len(line_amounts)

    target = min(total_discount, total_eligible)
    floors: list[int] = []
    eligible_remainders: list[tuple[int, int]] = []

    for i, amt in enumerate(line_amounts):
        if amt <= 0:
            floors.append(0)
            continue
        q, r = divmod(target * amt, total_eligible)
        floors.append(q)
        if q < amt:
            eligible_remainders.append((r, i))

    leftover = target - sum(floors)
    if leftover > 0:
        # Largest remainder first; ties broken by larger index (last line)
        eligible_remainders.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for k in range(leftover):
            _, idx = eligible_remainders[k]
            floors[idx] += 1

    return floors
