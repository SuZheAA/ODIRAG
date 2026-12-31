"""Check the path switch against full proofs, including old version re-entry."""

from dataclasses import replace
from itertools import product

import pytest

from fact_archive_audit import examples
from fact_oracle import point
from fact_patches import Patched
from fact_public import obs
from fact_receipt import packet, verify
from literal_audit import DAY, DAYS, STOP, VALUES, Q, rule
from literal_delta import Guarded, Retiring
from literal_guard_audit import WIDTH, stream


def test_occupancy_and_disjoint_edits():
    for fanout, gaps, edits, capacity in product(
        (1, 8), (0, 30), (1, 40), (0, WIDTH - 1, WIDTH, 3 * WIDTH)
    ):
        v = Guarded(Q, STOP, capacity=capacity)
        first, change, restore, *_ = stream(fanout, gaps, edits)
        v.update(*first)
        for row in (change, restore):
            report = v.update(*row)
            assert report.evaluated == fanout
            used = (
                WIDTH * min(fanout, capacity // WIDTH) if not gaps and edits == 1 else 0
            )
            assert v.remaining == capacity - used
        for k in range(4):
            assert v.read(DAY, k) == point(v.ledger, DAY, k)


@pytest.mark.parametrize("bad", [True, -1, 0.0, None])
def test_invalid_capacity(bad):
    with pytest.raises(ValueError):
        Guarded(Q, STOP, capacity=bad)


def history():
    # Nine literals. Both polarities change in a partial same-slot amendment.
    keys = tuple(f"q{i}" for i in range(7))
    yield (
        rule("v", 1, "support", 0, 4, ("x", *keys), ("y",)),
        rule("backup", 1, "support", 1, 3),
        *(obs(Q, 1, k, 0, 4, True, "known") for k in (*keys, "x")),
        obs(Q, 1, "y", 0, 4, False, "known"),
    )
    yield (obs(Q, 3, "x", 0, 4, False, "first"),)
    yield (
        rule("v", 5, "oppose", 1, 3, ("y", *keys), ("x",)),
        obs(Q, 5, "y", 0, 4, True, "correction"),
    )
    yield (obs(Q, 7, "x", 0, 4, None, "withdrawn"),)
    yield (
        obs(Q, 9, "x", -1, 5, True, "recovered"),
        obs(Q, 9, "y", 1, 4, False, "later"),
    )
    yield (rule("v", 10, "withdraw", 1, 2),)
    yield (obs(Q, 11, "x", 0, 4, False, "again"),)
    yield (obs(Q, 12, "x", 0, 4, False, "new source"),)


@pytest.mark.parametrize("capacity", [0, 8, 9, 17, 18])
def test_cached_version_next_to_uncached_reversal(capacity):
    v = Guarded(Q, STOP, capacity=capacity)
    ref = Patched(Q, STOP, mode="dependent")
    saved = {}
    for batch in history():
        assert v.update(*batch) == ref.update(*reversed(batch))
        k = batch[0].recorded
        saved[k] = packet(v, k)
        assert v.remaining >= 0
    assert v.remaining == capacity % 9
    for k in range(13):
        for day in DAYS:
            assert v.read(day, k) == point(ref.ledger, day, k)
        raw = packet(v, k)
        assert verify(raw, ref.ledger, k)
        if k in saved:
            assert raw == saved[k]


def test_rebuild_and_then_reject_do_not_consume_capacity():
    v = Guarded(Q, STOP, capacity=9, limit=8)
    first, change, *_ = history()
    assert v.update(*first).rebuilt and v.remaining == 9
    with pytest.raises(ValueError):
        v.update(change[0], replace(change[0], source="duplicate"))
    assert v.remaining == 9 and v.ledger.head == 1
    assert not v.update(*change).rebuilt and v.remaining == 0
    assert verify(packet(v, 3), v.ledger, 3)


def test_tie_at_switch_and_reentry():
    # Width 8, one edit. Two missing keys force a full check at equality.
    for x, y in product(VALUES, repeat=2):
        v = Guarded(Q, STOP, capacity=8)
        keys = tuple(str(i) for i in range(8))
        v.update(
            rule("p", 1, "support", 0, 4, keys[:4], keys[4:]),
            *(obs(Q, 1, key, 0, 4, i < 4, "facts") for i, key in enumerate(keys[:6])),
        )
        v.update(obs(Q, 2, "6", 0, 4, False, "fill"))
        assert v.remaining == 8
        v.update(obs(Q, 3, "7", 0, 4, False, "fill"))
        assert v.remaining == 0
        v.update(obs(Q, 4, "1", 0, 4, x, "change"), obs(Q, 4, "5", 0, 4, y, "change"))
        for k in range(5):
            assert v.read(DAY, k) == point(v.ledger, DAY, k)


def test_public_short_rules_stay_on_full_path():
    for name, ref, docs in examples():
        if name == "synthetic":
            continue
        ledger = ref.ledger
        v = Guarded(ledger.query, ledger.stop, capacity=80)
        for k in range(1, ledger.head + 1):
            v.update(
                *(e for e in (*ledger.log.events, *ledger.facts) if e.recorded == k)
            )
        assert v.remaining == 80
        for k in range(ledger.head + 1):
            assert verify(packet(v, k, documents=docs), ledger, k, documents=docs)


@pytest.mark.parametrize("limit", [7, 4096])
def test_retire_after_last_interval_only(limit):
    # Retain a blocked old version through a partial overwrite. Adding the
    # adjacent withdrawal removes the last interval, even on global rebuild.
    v = Retiring(Q, STOP, capacity=9, limit=limit)
    first, change, *_ = history()
    v.update(*first)
    v.update(*change)
    assert v.remaining == 0
    old = packet(v, 3)
    half = rule("v", 4, "withdraw", 0, 2)
    v.update(half)
    assert v.remaining == 0
    with pytest.raises(ValueError):
        v.update(half)
    assert v.remaining == 0
    assert v.update(
        rule("v", 5, "withdraw", 2, 4),
        obs(Q, 5, "z", 0, 4, True, "extra"),
        obs(Q, 5, "w", 0, 4, True, "extra"),
    ).rebuilt == (limit == 7)
    assert v.remaining == 9
    v.update(rule("v", 6, "oppose", 0, 4, first[0].requires, first[0].unless))
    v.update(obs(Q, 7, "x", 0, 4, True, "back"))
    assert v.remaining == 0
    assert packet(v, 3) == old
    for k in range(8):
        assert verify(packet(v, k), v.ledger, k)
        for day in DAYS:
            assert v.read(day, k) == point(v.ledger, day, k)


def test_capacity_reclamation_with_unchanged_decision():
    v = Retiring(Q, STOP, capacity=9)
    first, change, *_ = history()
    v.update(*first)
    v.update(*change)
    replacement = rule("v", 4, "support", 0, 4, first[0].requires, first[0].unless)
    report = v.update(replacement)
    assert not report.decisions and report.steps
    assert v.remaining == 9
    assert verify(packet(v, 4), v.ledger, 4)
