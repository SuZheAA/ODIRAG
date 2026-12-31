"""Development checks for retirement across disjoint surviving intervals."""

from itertools import combinations, product

import pytest

from dated_facts import Ledger
from fact_archive_audit import examples
from fact_oracle import point
from fact_public import obs
from fact_receipt import packet, verify
from fragment_retirement import Coverage, Hybrid, displaced
from fragment_workload import CASES, engine, schedule
from literal_audit import DAY, DAYS, STOP, D, Q, rule
from literal_delta import Retiring
from test_literal_guard import history


def test_every_pair_of_overwrites_and_clipped_versions():
    # Gaps, adjacency, nested writes, same text version dates and empty clips.
    cuts = tuple(combinations(range(-1, 6), 2))
    initial = rule("x", 1, "support", -1, 5)
    base = Ledger(Q, STOP).append(initial)
    for first, second in product(cuts, repeat=2):
        ledger = base.append(rule("x", 3, "withdraw", *first)).append(
            rule("x", 6, "oppose", *second, requires=("missing",))
        )
        keys = {
            (e.slot, e.recorded)
            for e in ledger.log.events
            if e.start < STOP and e.end > DAY
        }
        live = {
            (s.rule.slot, s.rule.recorded)
            for d in DAYS
            for s in point(ledger, d, 6)[1].steps
        }
        assert displaced(ledger, keys) == keys - live
        assert displaced(ledger, keys, 0) is None


def test_reject_partial_budget_and_do_not_mutate_inputs():
    a = rule("a", 1, "support", 0, 4)
    b = rule("b", 1, "support", 0, 4)
    ledger = (
        Ledger(Q, STOP)
        .append(a, b)
        .append(rule("a", 2, "withdraw", 0, 4), rule("b", 2, "oppose", 0, 3))
    )
    keys = {(a.slot, 1), (b.slot, 1)}
    assert displaced(ledger, keys, 9) is None
    assert displaced(ledger, keys, 10) == {(a.slot, 1)}
    assert keys == {(a.slot, 1), (b.slot, 1)}
    assert displaced(ledger, {(a.slot, 77)}) is None


@pytest.mark.parametrize("case", CASES)
def test_fragmented_certificates(case):
    n = 32
    views = [engine(cls, n) for cls in (Retiring, Coverage, Hybrid)]
    saved = {}
    for k, row in enumerate(schedule(n, case), 1):
        ref = views[0]
        report = ref.update(*row)
        for v in views[1:]:
            assert v.update(*reversed(row)) == report
            assert v.cells(k) == ref.cells(k)
            assert (v._polarity, v.remaining) == (ref._polarity, ref.remaining)
        if k in (2, 3, 7, 18):
            saved[k] = packet(views[-1], k)
    for k, raw in saved.items():
        assert verify(raw, ref.ledger, k)
        for v in views:
            assert raw == packet(v, k)


@pytest.mark.parametrize("cls", [Coverage, Hybrid])
@pytest.mark.parametrize("limit", [7, 4096])
def test_partial_prior_version_and_rebuild(cls, limit):
    view = cls(Q, STOP, capacity=18, limit=limit)
    ref = Retiring(Q, STOP, capacity=18, limit=limit)
    for row in history():
        assert view.update(*row) == ref.update(*row)
        assert view._polarity == ref._polarity
        assert view.remaining == ref.remaining
    for k in range(13):
        assert verify(packet(view, k), ref.ledger, k)


def test_two_candidates_in_one_slot_and_last_day_gap():
    view = Hybrid(Q, DAY + 64 * D, capacity=16)
    keys = tuple(str(i) for i in range(8))
    view.update(
        rule("a", 1, "support", 0, 64, keys),
        *(obs(Q, 1, key, 0, 64, True, "initial") for key in keys),
        *(obs(Q, 1, f"marker{i}", i, i + 1, True, "day") for i in range(0, 64, 2)),
    )
    view.update(rule("a", 2, "oppose", 0, 32, keys))
    view.update(obs(Q, 3, keys[0], 0, 64, False, "correction"))
    assert view.remaining == 0
    view.update(rule("a", 4, "withdraw", 0, 63))
    assert view.remaining == 8
    assert {tick for _, tick in view._polarity} == {1}
    view.update(rule("a", 5, "withdraw", 63, 64))
    assert view.remaining == 16
    for k in (3, 4, 5):
        assert verify(packet(view, k), view.ledger, k)


def test_public_replay_unchanged():
    for name, ref, docs in examples():
        if name == "synthetic":
            continue
        ledger = ref.ledger
        v = Hybrid(ledger.query, ledger.stop, capacity=80)
        for k in range(1, ledger.head + 1):
            v.update(
                *(e for e in (*ledger.log.events, *ledger.facts) if e.recorded == k)
            )
        for k in range(ledger.head + 1):
            assert verify(packet(v, k, documents=docs), ledger, k, documents=docs)


def test_reordered_ledger_and_disjoint_clips():
    from model import Log

    # Full-scan helper accepts a trusted history with nonchronological storage.
    earlier = rule("x", 1, "support", 0, 4)
    candidate = rule("x", 3, "oppose", 0, 4)
    outside = rule("x", 6, "withdraw", 4, 7)
    later = rule("x", 9, "support", 0, 3)
    ledger = Ledger(Q, STOP, Log((later, earlier, outside, candidate)))
    keys = {(e.slot, e.recorded) for e in ledger.log.events}
    assert displaced(ledger, keys) == {(earlier.slot, 1), (outside.slot, 6)}
