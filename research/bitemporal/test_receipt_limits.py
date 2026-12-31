"""Check optimality against subset enumeration, including invalid certificates."""

from itertools import product

import pytest

from checkpoint_check import Plan, check
from checkpoint_plan import optimize


def test_joint_bounds_exhaustive():
    # 4^4 histories, five write budgets and five materialization limits.
    types = ((1, 1, 7, 1), (2, 3, 3, 2), (1, 2, 5, 5), (3, 1, 6, 0))
    for rows in product(types, repeat=4):
        widths = tuple((w, w) for w, _, _, _ in rows)
        sizes = tuple(s for _, s, _, _ in rows)
        prices = tuple((f, d) for _, _, f, d in rows)
        placements = []
        for flags in product((0, 1), repeat=3):
            starts = [0] + [i for i, f in enumerate(flags, 1) if f]
            ends = starts[1:] + [len(rows)]
            work = max(
                sum(row[0] for row in rows[a + 1 : b])
                for a, b in zip(starts, ends, strict=True)
            )
            output = max(sum(sizes[a:b]) for a, b in zip(starts, ends, strict=True))
            price = sum(f if i in starts else d for i, (f, d) in enumerate(prices))
            placements.append((work, output, price))
        for budget, limit in product(range(5), (3, 4, 5, 6, 12)):
            opts = {"costs": prices, "sizes": sizes, "byte_limit": limit}
            plan = optimize(widths, budget, **opts)
            assert check(widths, budget, plan, **opts) == min(
                p for w, s, p in placements if w <= budget and s <= limit
            )


def test_restart_counts_and_forged_lower_bound():
    rows = ((3, 1), (3, 1))
    plan = Plan((0, 1), ((0, 1, 2), (1, 2, 2)))
    assert check(rows, 1, plan, sizes=(8, 4), byte_limit=11) == 6
    # At exact equality the second checkpoint cannot be required by the dual.
    assert check(rows, 1, plan, sizes=(8, 4), byte_limit=12) is None
    loose = Plan((0,), ((0, 1, 2),))
    assert check(rows, 1, loose, sizes=(8, 4), byte_limit=12) == 4
    assert check(rows, 1, loose, sizes=(8, 4), byte_limit=11) is None
    assert check(rows, 1, Plan((1,), ()), sizes=(8, 4), byte_limit=12) is None


@pytest.mark.parametrize(
    "sizes,limit",
    [
        ((8,), 7),
        ((8,), None),
        (None, 8),
        ((True,), 1),
        ((1,), True),
        ((), 1),
        ((0,), 1),
    ],
)
def test_bad_budget(sizes, limit):
    opts = {"sizes": sizes, "byte_limit": limit}
    with pytest.raises(ValueError):
        optimize(((1, 1),), 0, **opts)
    assert check(((1, 1),), 0, Plan((0,), ()), **opts) is None


def test_forced_checkpoint_replay_and_mismatched_size_claim():
    pytest.importorskip("zstandard")
    from depth_profile import chains
    from fact_archive import choose
    from test_zstd_history import history
    from zstd_history import _restore, admit, candidates

    truth = history()
    sizes = tuple(map(len, truth))
    pairs = candidates(truth)["whole"]
    for depth in (0, 1, 2):
        for i, chain in enumerate(chains(pairs, depth), 2):
            assert len(chain) == depth + 1 and chain[0] == pairs[i - depth][0]
            previous = None
            for frame in chain:
                previous = _restore(frame, previous)
            assert previous == truth[i]
    loose = choose(pairs, 4, sizes=(1,) * len(truth), byte_limit=max(sizes))
    with pytest.raises(ValueError):
        admit(loose, 4, pairs, truth, byte_limit=max(sizes))
