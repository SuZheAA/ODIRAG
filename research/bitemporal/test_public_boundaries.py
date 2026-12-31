"""Hand-specified dev expectations from public clauses. No human holdout."""

from dataclasses import replace

import pytest
from certificate import verify
from date_filter import date_filter
from incremental import Indexed
from ordered import Ordered
from policy_pilot import pilot, queries
from public_boundaries import RETROSPECTIVE, TRANSITION, retrospective, transition
from reference import batch
from replay import export


def test_explicit_transition_exclusion_and_unknown():
    log, questions = transition()
    proofs = [batch(log, q, 1) for q in questions]
    assert [p.status for p in proofs] == ["unknown", "oppose", "support", "unknown"]
    assert [tuple(s.state for s in p.steps) for p in proofs] == [
        (),
        ("blocked", "active"),
        ("active", "blocked"),
        ("pending", "pending"),
    ]
    assert (
        proofs[3].steps[0].missing
        == proofs[3].steps[1].missing
        == ("continuous-employment-began-before-2012-04-06",)
    )
    assert all(s.rule.evidence.document_id == TRANSITION.url for s in proofs[1].steps)


def test_retrospective_day_and_period_onset_are_distinct():
    log, questions = retrospective()
    assert RETROSPECTIVE.valid < RETROSPECTIVE.made < RETROSPECTIVE.commenced
    assert not batch(log, questions[0], 1).steps
    for i, day in enumerate(
        (RETROSPECTIVE.valid, RETROSPECTIVE.made, RETROSPECTIVE.commenced)
    ):
        group = questions[1 + 4 * i : 5 + 4 * i]
        assert all(q.valid == day for q in group)
        proofs = [batch(log, q, 1) for q in group]
        assert [p.status for p in proofs] == [
            "support",
            "unknown",
            "unknown",
            "unknown",
        ]
        assert [p.steps[0].state for p in proofs] == [
            "active",
            "blocked",
            "blocked",
            "pending",
        ]
        assert proofs[1].steps[0].failed == ("first-day-on-or-after-2020-03-13",)
        assert (
            proofs[2].steps[0].failed
            == proofs[3].steps[0].missing
            == ("related-per-reg-2-3-4",)
        )
        assert proofs[0].steps[0].rule.evidence.document_id == RETROSPECTIVE.url


@pytest.mark.parametrize("source", [TRANSITION, RETROSPECTIVE])
def test_source_rejects_unpinned_input(source):
    with pytest.raises(ValueError, match="source changed"):
        source.check_source(b"unverified XML")


@pytest.mark.parametrize(
    "factory,expected",
    [
        (transition, (8, 3, 2)),
        (retrospective, (26, 12, 3)),
        (lambda: (pilot(), queries()), (28, 9, 8)),
    ],
)
def test_erasing_knowledge_cut_changes_proofs_even_when_verdict_survives(
    factory, expected
):
    log, panel = factory()
    engines = [
        engine.replay(panel, log, fanout_limit=limit)
        for engine in (Indexed, Ordered)
        for limit in (0, 256)
    ]
    checks = bodies = statuses = 0
    with date_filter(log) as visible:
        for k in range(log.head + 1):
            for i, q in enumerate(panel):
                proof = batch(log, q, k)
                assert all(e.proof(i, k) == proof for e in engines)
                assert tuple(s.rule for s in proof.steps) == visible(q, k)
                assert verify(export(proof), log, q, k)
                # Remove only the knowledge filter. Restore the requested cutoff
                # in the envelope to avoid counting trivial timestamp changes.
                leaked = replace(batch(log, q, log.head), cutoff=k)
                changed = leaked.steps != proof.steps
                assert changed == (visible(q, log.head) != visible(q, k))
                assert verify(export(leaked), log, q, k) == (not changed)
                checks += 1
                bodies += changed
                statuses += leaked.status != proof.status
    assert (checks, bodies, statuses) == expected
