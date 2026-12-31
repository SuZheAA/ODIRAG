"""Boundary controls including writes far apart in dates but not in old cells."""

from dataclasses import replace
from itertools import combinations, product

from fact_calendar import Calendar
from fact_oracle import point
from fact_patches import Patched
from fact_receipt import packet, verify
from test_fact_calendar import DAY, D, Q, event, fact


def test_every_pair_of_clipped_overwrites():
    # 21 possible half-open intervals, including clipped and disjoint writes.
    end = DAY + 4 * D
    choices = tuple(combinations(range(-1, 6), 2))
    for a, b in product(choices, repeat=2):
        full = Calendar(Q, end)
        local = Patched(Q, end)
        for k in range(1, 5):
            batch = (fact(k, False, k - 1, k),)
            if k == 1:
                batch += (event(unless=("exception",)),)
            full.update(*batch)
            local.update(*batch)
        updates = (
            fact(5, None, *a),
            replace(
                event(tick=5, effect="oppose", requires=("exception",)),
                start=DAY + b[0] * D,
                end=DAY + b[1] * D,
            ),
        )
        assert local.update(*reversed(updates)) == full.update(*updates)
        assert local.cells(5) == full.cells(5)
        for day in (DAY + i * D for i in range(4)):
            assert local.read(day, 5) == point(full.ledger, day, 5)


def test_two_writes_in_one_cell_then_remove_interior_cuts():
    v = Patched(Q, DAY + 20 * D)
    v.update(event(unless=("exception",)))
    v.update(fact(2, True, 1, 2), fact(2, False, 16, 18, key="other"))
    assert len(v.cells(2)) == 5
    old = packet(v, 2)
    v.update(fact(3, None, 0, 20), fact(3, None, 0, 20, key="other"))
    assert len(v.cells(3)) == 1
    assert verify(old, v.ledger, 2)
    assert old == packet(v, 2)


def test_far_edits_share_batch_cache_and_preserve_middle():
    v = Patched(Q, DAY + 16 * D)
    v.update(
        event(unless=("exception",), requires=("required",)),
        fact(1, False, 0, 1, key="required"),
        fact(1, True, 15, 16),
    )
    for k in range(2, 8):
        v.update(fact(k, True, 2 * k, 2 * k + 1, key="noise"))
    before = v.cells(7)
    # Both edits now yield the same projection despite changing different keys in
    # this batch. The middle must not be swept into the same changed region.
    effect = v.update(fact(8, True, 0, 1), fact(8, False, 15, 16, key="required"))
    assert effect.evaluated == 1
    assert effect.steps == ((DAY, DAY + D), (DAY + 15 * D, DAY + 16 * D))
    assert all(any(c is prior for c in v.cells(8)) for prior in before[2:-2])
    plain = Calendar(Q, DAY + 16 * D)
    for k in range(1, 9):
        plain.update(
            *(e for e in (*v.ledger.log.events, *v.ledger.facts) if e.recorded == k)
        )
    assert plain.cells(8) == v.cells(8)
