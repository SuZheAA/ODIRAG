"""Joint counterexamples, version isolation and real-text replay."""

from itertools import product

import pytest

from fact_archive_audit import examples
from fact_audit import CASES, SEEDS, inputs
from fact_oracle import point
from fact_patches import Patched
from fact_public import obs
from fact_receipt import packet, verify
from literal_audit import DAY, DAYS, STOP, VALUES, D, Q, replay, rule, scenario
from literal_delta import LiteralPatched


def test_no_proper_subset_can_predict_the_new_conflict():
    base, edits = scenario("insert", True, False, False, True)
    for mask in range(1, 8):
        old, new, _ = replay(base, edits, mask)
        assert old[2][1].status == "support"
        assert new[2][1].status == ("conflict" if mask == 7 else "support")


def test_old_step_is_detectable_even_when_alternative_keeps_support():
    base, edits = scenario("reverse", True, False, True, True)
    old, new, attacks = replay(base, edits, 7)
    assert old[2][1].status == new[2][1].status == "support"
    assert DAYS[2] in attacks


def test_reversing_polarity_never_reuses_the_other_version():
    base, edits = scenario("reverse", False, True, False, True)
    v = LiteralPatched(Q, STOP)
    for row in (
        base,
        edits,
        (obs(Q, 9, "x", 0, 4, True, "later"),),
        (obs(Q, 11, "y", 0, 4, None, "unknown"),),
    ):
        v.update(*row)
    for k, d in product(range(12), DAYS):
        assert v.read(d, k) == point(v.ledger, d, k)
    for k in range(12):
        assert verify(packet(v, k), v.ledger, k)


def test_multi_literal_edits_preserve_other_blockers_and_unknowns():
    for x, y, u, w in product(VALUES, repeat=4):
        v = LiteralPatched(Q, STOP)
        v.update(
            rule("many", 1, "oppose", 0, 4, ("x", "z"), ("y", "a")),
            obs(Q, 1, "x", 0, 4, x, "old"),
            obs(Q, 1, "y", 0, 4, y, "old"),
            obs(Q, 1, "a", 0, 4, True, "blocked"),
        )
        report = v.update(
            obs(Q, 2, "x", 0, 4, u, "new"), obs(Q, 2, "y", 0, 4, w, "new")
        )
        assert report.evaluated == int((x, y) != (u, w))
        assert not report.decisions
        assert v.read(DAY, 2) == point(v.ledger, DAY, 2)


def test_rebuild_then_incremental_and_failed_writes():
    base, edits = scenario("withdraw", False, True, False, True)
    v = LiteralPatched(Q, STOP, limit=8)
    assert v.update(*base).rebuilt
    assert not v.update(*edits).rebuilt
    before = packet(v, 5)
    with pytest.raises(ValueError):
        v.update(obs(Q, 6, "y", 0, 4, True, "a"), obs(Q, 6, "y", 0, 4, False, "b"))
    assert packet(v, 5) == before and v.ledger.head == 5
    assert not v.update(obs(Q, 6, "y", 0, 4, False, "b")).rebuilt
    for k in (1, 5, 6):
        assert verify(packet(v, k), v.ledger, k)
    assert any(s.state == "withdrawn" for s in v.read(DAYS[1], 6)[1].steps)


def test_public_documents_with_simulated_observations():
    for name, ref, docs in examples():
        if name == "synthetic":
            continue
        log = ref.ledger
        v = LiteralPatched(log.query, log.stop)
        for k in range(1, log.head + 1):
            v.update(*(e for e in (*log.log.events, *log.facts) if e.recorded == k))
        for k in range(log.head + 1):
            raw = packet(v, k, documents=docs)
            assert raw == packet(ref, k, documents=docs)
            assert verify(raw, log, k, documents=docs)


def test_mixed_updates_and_high_fanout():
    for case, seed in product(CASES, SEEDS):
        stop = DAY + 32 * D
        v = LiteralPatched(Q, stop)
        ref = Patched(Q, stop, mode="dependent")
        for k, row in enumerate(inputs(case, seed), 1):
            assert v.update(*row) == ref.update(*row)
            assert v.cells(k) == ref.cells(k)
        for k in (1, 12, 24):
            assert verify(packet(v, k), ref.ledger, k)
