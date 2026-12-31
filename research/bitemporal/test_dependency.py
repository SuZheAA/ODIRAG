"""Reverse lookup invariants, mutations and archived timing checks."""

import json
from dataclasses import replace
from hashlib import sha256
from itertools import product

import pytest
from benchmark import SIZE, quantiles
from dependency import BUDGETS, METHODS, SOURCE, Lookup, audit, experiment, schedules
from scaling import SEEDS, paired
from test_reference import Q, event


@pytest.mark.parametrize("method", METHODS)
def test_blocked_pending_replacement_rebuild_and_no_hit(method):
    panel = (Q, replace(Q, facts=(("fact", False),)), replace(Q, region="other"))
    run = Lookup(method, panel)
    base = event("a", requires=("fact",))
    for i in range(len(panel)):
        assert not run.dependents(i, "fact", False)
    run.advance((base, event("b")))
    assert [p.steps[0].state for p in run.output[:2]] == ["pending", "blocked"]
    assert (
        run.dependents(0, "fact", False)
        == run.dependents(1, "fact", False)
        == {base.slot}
    )
    assert not run.dependents(2, "fact", False)
    assert not run.dependents(0, "fact", True)
    previous = run.output
    delta = [event("a", 2, "oppose", unless=("fact",))]
    delta.extend(event(str(i), 2) for i in range(128))
    run.advance(tuple(delta))
    if run.method == "indexed":
        assert run.info.rebuilt
    assert not run.dependents(0, "fact", False)
    assert (
        run.dependents(0, "fact", True)
        == run.dependents(1, "fact", True)
        == {base.slot}
    )
    assert not run.dependents(2, "fact", True)
    run.advance((event("a", 4, "withdraw"),))
    assert not run.dependents(0, "fact", True)
    assert tuple(run.history(i, 1) for i in range(3)) == previous
    for i in (-1, 3, True):
        with pytest.raises(IndexError):
            run.dependents(i, "fact", True)


def test_audit_catches_stale_edges(monkeypatch):
    panel, stream = paired(7, 12, 6, 2)
    requests = schedules(7, 2)
    actual = Lookup.dependents

    def corrupted(self, i, fact, exception):
        if self.method == "indexed" and self.output[0].cutoff == 2:
            return frozenset({("invented", "rule", "id")})
        return actual(self, i, fact, exception)

    monkeypatch.setattr(Lookup, "dependents", corrupted)
    with pytest.raises(AssertionError, match="dependency"):
        audit(panel, stream, requests)


def test_input_rejection():
    with pytest.raises(ValueError, match="input changed"):
        experiment({"seed": 7, "slots": 12, "input_sha256": "wrong"})


def test_archive():
    with SOURCE.with_name("20261227-dependency.jsonl").open() as f:
        meta, *data = map(json.loads, f)
    assert meta["methods"] == list(METHODS)
    assert meta["budgets"] == list(BUDGETS)
    assert sorted((r["seed"], r["slots"]) for r in data) == sorted(
        product(SEEDS, (12, 48))
    )
    for row in data:
        case = paired(row["seed"], row["slots"], 6)
        assert sha256(repr(case).encode()).hexdigest() == row["input_sha256"]
        work = schedules(row["seed"], 60)
        assert sha256(repr(work).encode()).hexdigest() == row["schedule_sha256"]
        assert all(len(set(batch)) == SIZE * 2 for batch in work)
        assert row["audit"] == {
            "proofs": 61 * SIZE,
            "history": 61 * SIZE,
            "lookups": 61 * SIZE * 4 * len(METHODS),
            "scheduled_cache": 60 * sum(BUDGETS),
        }
        for n, cell in zip(BUDGETS, row["results"], strict=True):
            assert cell["budget"] == n
            for method in METHODS:
                runs = cell["samples"][method]
                summary = cell["summary"][method]
                assert len(runs) == len(METHODS)
                assert all(len(run["combined_ns"]) == 60 for run in runs)
                assert summary["combined_ns"] == quantiles(
                    [t for run in runs for t in run["combined_ns"]]
                )
                assert summary["init_ns"] == quantiles([run["init_ns"] for run in runs])
                assert 0 < summary["live_bytes"] <= summary["peak_bytes"]
