"""Development checks with no services or independent holdout inputs."""

from dataclasses import replace
from itertools import permutations, product

import pytest
from certificate import verify
from counted_audit import audit
from counted_proofs import CountedProofs
from incremental import Indexed
from policy_pilot import SOURCES, queries
from reference import batch
from replay import export
from source_audit import archive
from test_completions import FACTS, rules
from test_reference import Q, event
from wage_check import receipt, verify_chain
from wage_panel import WagePanel


def test_bounded_full_bodies_and_condition_gaps():
    panel = tuple(
        replace(
            Q,
            facts=tuple(
                (key, v) for key, v in zip(FACTS, bits, strict=True) if v is not None
            ),
        )
        for bits in product((None, True, False), repeat=2)
    )
    for pair in product(rules("a"), rules("b")):
        engine = CountedProofs(panel, per_slot=True)
        assert engine.update(*pair) == 2 * len(panel)
        for i, q in enumerate(panel):
            assert engine.proof(i) == batch(engine.log, q, 1)


def test_counting_preserves_xml_receipts_across_all_late_orders():
    docs = archive()
    panel = queries()
    for order in permutations(SOURCES):
        original = WagePanel(panel)
        views = [CountedProofs(panel, per_slot=b) for b in (False, True)]
        saved = []
        for k in range(4):
            if k:
                row = order[k - 1]
                original.admit(row.instrument, docs[row.url])
                for view in views:
                    view.update(original.log.events[-1])
            prefix = tuple(s.instrument for s in order[:k])
            selected = {s.url: docs[s.url] for s in order[:k]}
            for i, q in enumerate(panel):
                wire = export(original.proof(i))
                packet = receipt(wire, prefix, q, selected)
                saved.append((i, k, packet, prefix, selected))
                assert all(export(v.proof(i)) == wire for v in views)
        for i, k, packet, prefix, selected in saved:
            for view in views:
                past = export(view.proof(i, k))
                assert verify_chain(packet, past, prefix, panel[i], selected)


@pytest.mark.parametrize("per_slot", [True, False])
def test_gaps_huge_ranks_and_failed_batches(per_slot):
    huge = 2**90
    panel = (Q, Q, replace(Q, facts=(("no", False),)), replace(Q, complete=False))
    view = CountedProofs(panel, per_slot=per_slot)
    a = replace(event("a", huge), priority=huge)
    b = replace(event("b", huge + 4, "oppose"), requires=("no",), unless=("x",))
    view.update(a)
    view.update(replace(b, priority=huge))
    view.update(replace(event("far", huge + 7), region="elsewhere"))
    assert view.proof(2).steps[1].missing == ("x",)
    assert view.proof(2).steps[1].failed == ("no",)
    assert view.statuses() == ("unknown", "unknown", "support", "unknown")
    assert view.touched == view.crossed == set()
    for delta in ((), (a,), (event("x", huge + 8),) * 2):
        with pytest.raises(ValueError):
            view.update(*delta)
    for i, q in enumerate(panel):
        for k in (0, 1, huge - 1, huge, huge + 2, huge + 4, huge + 7):
            assert view.proof(i, k) == batch(view.log, q, k)
        assert view.proofs[i] == view.proof(i)
    for cutoff in (False, -1, huge + 8):
        with pytest.raises(ValueError):
            view.proof(0, cutoff)
    for i in (True, -1, len(panel)):
        with pytest.raises(IndexError):
            view.proof(i)


def test_temporary_zero_crossing_depends_on_order_but_proof_does_not():
    prior = event("a")
    change = event("a", 2, "withdraw"), event("b", 2)
    views = []
    for delta in (change, change[::-1]):
        view = CountedProofs((Q,), per_slot=True)
        view.update(prior)
        view.update(*delta)
        views.append(view)
    left, right = views
    assert left.crossed == {0} and right.crossed == set()
    assert left.touched == right.touched == {0}
    assert left.proof(0) == right.proof(0) == batch(left.log, Q, 2)
    for v in views:
        assert not verify(export(replace(v.proof(0, 1), cutoff=2)), v.log, Q, 2)


def test_stale_controls_and_full_rebuild_boundary():
    panel = (Q,) * 513
    stream = (
        (event("a"), event("b")),
        (event("a", 2, "withdraw"),),
        (event("b", 3, "oppose"),),
        (event("b", 4, "oppose"),),
    )
    metrics = audit(panel, stream)
    assert metrics["rebuilds"] == 3
    assert metrics["stale_if_crossing_only"] == metrics["stale_if_status_only"] == 1026
    assert metrics["certificates"] == metrics["history"] == 2052
    # A zero-size panel still publishes the knowledge head.
    empty = CountedProofs((), per_slot=True)
    assert empty.update(event()) == 0
    assert empty.proofs == Indexed.replay((), empty.log).proofs == ()
