from hypothesis import given, settings, strategies as st
from app.engine.allocator import allocate_discount


@given(
    line_amounts=st.lists(st.integers(min_value=0, max_value=10_000_000), min_size=1, max_size=50),
    discount=st.integers(min_value=0, max_value=50_000_000),
)
@settings(max_examples=500)
def test_allocate_discount_exact_sum_and_bounds(line_amounts, discount):
    total_eligible = sum(line_amounts)
    allocs = allocate_discount(discount, line_amounts)

    assert len(allocs) == len(line_amounts)
    expected_sum = min(discount, total_eligible)
    assert sum(allocs) == expected_sum

    for a, limit in zip(allocs, line_amounts):
        assert 0 <= a <= limit


def test_allocate_discount_worked_example_ties_to_last_line():
    allocs = allocate_discount(1000, [1000, 1000, 1000])
    assert allocs == [333, 333, 334]
    assert sum(allocs) == 1000
    # Partial return of last line: 1000 - 334 = 666
    assert 1000 - allocs[2] == 666
