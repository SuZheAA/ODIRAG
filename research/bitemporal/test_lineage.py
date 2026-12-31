"""AI-encoded public development probes. All expected statuses are explicit."""

from dataclasses import replace

import pytest
from certificate import verify
from cost_bound import CostInterval, check_cost, dual_weights
from cost_search import search
from date_filter import date_filter
from dependency import METHODS, Lookup
from incremental import Indexed
from lineage import BEFORE, NEW, OLD, check_lineage, panel, pilot
from model import Log
from reference import batch
from replay import export

U, Y, N = "unknown", "support", "oppose"
EXPECTED = (
    (U, U, U, U, U, U, U, U, U),
    (U, N, N, N, N, N, U, U, U),
    (U, N, N, N, Y, U, N, Y, U),
)


def test_both_sources_required_and_historical_replay():
    log, queries = pilot(), panel()
    runs = [Lookup(m, queries) for m in METHODS]
    for run in runs:
        run.advance(log.events[:1])
        assert run.dependents(4, BEFORE, True) == frozenset()
        run.advance(log.events[1:])
        assert run.dependents(4, BEFORE, True) == {log.events[1].slot}
        assert run.dependents(6, BEFORE, False) == {log.events[3].slot}
        assert run.dependents(2, BEFORE, True) == frozenset()
    rebuilt = Indexed.replay(queries, log, fanout_limit=0)
    with date_filter(log) as visible:
        for k, statuses in enumerate(EXPECTED):
            for i, (q, status) in enumerate(zip(queries, statuses, strict=True)):
                proof = batch(log, q, k)
                assert proof.status == status
                assert tuple(s.rule for s in proof.steps) == visible(q, k)
                assert all(run.history(i, k) == proof for run in runs)
                assert rebuilt.proof(i, k) == proof
                assert verify(export(proof), log, q, k)


def test_transition_and_missing_start_do_not_silently_revoke():
    log, questions = pilot(), panel()
    for q, state in zip(questions[3:6], ("blocked", "active", "pending"), strict=True):
        proof = batch(log, q, 2)
        assert [(s.rule.evidence.document_id, s.state) for s in proof.steps] == [
            (OLD.url, "active"),
            (NEW.url, state),
        ]
    # Same decision on an earlier start, but the new blocked step is mandatory.
    old = batch(log, questions[3], 1)
    assert not verify(export(replace(old, cutoff=2)), log, questions[3], 2)
    # A universal withdrawal would incorrectly erase a protected old case.
    original, latest, *_ = log.events
    unconditional = replace(original, recorded=2, start=latest.start, effect="withdraw")
    wrong = Log().append(original).append(unconditional, *log.events[1:])
    assert batch(wrong, questions[3], 2).status == U
    assert batch(log, questions[3], 2).status == N


def test_winning_order_cannot_hide_earlier_adverse_source():
    log, q = pilot(), panel()[4]
    proof = batch(log, q, 2)
    data = log, ((q, 2),), (export(proof),)
    sources = tuple((s.rule.evidence.document_id, s.rule.version) for s in proof.steps)
    costs = dict(zip(sources, (9, 1), strict=True))
    result = search(*data, costs, max_nodes=0)
    weights = dual_weights(*data, costs)
    assert result.cost == 10 and not result.proven_optimal
    assert check_cost(*data, costs, result.sources, weights) == CostInterval(10, 10)
    with pytest.raises(ValueError, match="infeasible"):
        check_cost(*data, costs, sources[1:], weights)
    forged = replace(proof, steps=proof.steps[1:])
    assert not verify(export(forged), log, q, 2)
    with pytest.raises(ValueError, match="unverified"):
        search(log, data[1], (export(forged),), costs, max_nodes=1)


def test_unpinned_documents_rejected():
    with pytest.raises(ValueError, match="source changed"):
        check_lineage(b"not the original", b"")
