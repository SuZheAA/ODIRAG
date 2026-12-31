"""RP-4/6 stress and saved measurement controls. Never assert timing wins."""

import json
from dataclasses import replace
from hashlib import sha256
from itertools import product
from pathlib import Path

import pytest
from benchmark import LIMIT, SIZE, quantiles
from certificate import verify
from incremental import Indexed
from mixed import METHODS, ROUNDS, SEEDS, Impact, inputs
from ordered import Ordered
from reference import batch
from replay import export
from scaling import audit


def test_mixed_threshold_and_effects():
    panel, stream = inputs(7, "mixed")
    impact = Impact()
    counts = audit(panel, stream[:14], METHODS[1:], inspect_update=impact)
    assert counts["history"] == counts["certificates"] == SIZE * 14
    assert impact.pairs[6] == LIMIT
    assert impact.pairs[12] == LIMIT + 1
    assert impact.rebuilds == [1, 13]
    assert counts["ordered"] == counts["indexed"] > counts["splice"]


@pytest.mark.parametrize("engine", [Indexed, Ordered])
def test_budget_at_identical_writes_and_stale_certificates(engine):
    panel, stream = inputs(9803, "mixed")
    # Same stream, move only the guard. Prove that the route changes, not history.
    low, high = (engine(panel, fanout_limit=n) for n in (256, 257))
    receipts = []
    for k, delta in enumerate(stream[:14], 1):
        left, right = low.update(*delta), high.update(*delta)
        assert left.rebuilt == (k in (1, 13))
        assert right.rebuilt == (k == 1)
        assert low.proofs == high.proofs
        assert left.affected == right.affected
        assert left.overwritten == right.overwritten
        assert left.decisions == right.decisions
        if k in (12, 13):
            receipts.append(tuple(export(proof) for proof in low.proofs))
    for i, q in enumerate(panel):
        for k in (12, 13):
            old = receipts[k - 12][i]
            assert old == export(batch(low.log, q, k)) == export(high.proof(i, k))
            assert verify(old, low.log, q, k)
        stale = replace(low.proof(i, 12), cutoff=13)
        assert not verify(export(stale), low.log, q, 13)


def test_impact_check_rejects_corrupt_reporting():
    panel, stream = inputs(7, "growth")
    runner = Indexed(panel, fanout_limit=LIMIT)
    report = runner.update(*stream[0])
    frozen = tuple(batch(runner.log, q, 1) for q in panel)
    for mutation in (
        {"rebuilt": False},
        {"overwritten": 1},
        {"affected": ()},
        {"evaluated": 0},
    ):
        with pytest.raises(AssertionError, match="impact vs batch"):
            Impact()(stream[0], frozen, replace(report, **mutation))


def test_archive_reproduces_inputs_recovery_schedule_and_quantiles():
    path = Path(__file__).parent / "results" / "20261226-mixed.jsonl"
    with path.open() as f:
        header = json.loads(next(f))
        assert sorted(map(tuple, header["cells"])) == sorted(product(SEEDS, ROUNDS))
        assert header["methods"] == list(METHODS)
        for cell, row in zip(header["cells"], map(json.loads, f), strict=True):
            assert [row["seed"], row["case"]] == cell
            panel, stream = inputs(*cell)
            assert (
                sha256(repr((panel, stream)).encode()).hexdigest()
                == row["input_sha256"]
            )
            assert len(stream) == ROUNDS[cell[1]] + 1
            counts = row["audit"]
            assert counts["certificates"] == counts["history"] == SIZE * len(stream)
            pairs = [
                sum(e.start <= q.valid < e.end for q in panel for e in delta)
                for delta in stream
            ]
            assert row["pairs"] == pairs
            assert row["rebuild_cutoffs"] == [
                k for k, p in enumerate(pairs, 1) if p > LIMIT
            ]
            assert sum(pairs[1:]) == counts["splice"]
            assert counts["ordered"] == counts["indexed"]
            for method in METHODS:
                runs = row["samples"][method]
                summary = row["summary"][method]
                assert len(runs) == len(METHODS)
                assert summary["init_ns"] == quantiles([r["init_ns"] for r in runs])
                for field, n in (
                    ("update_ns", len(stream) - 1),
                    ("history_ns", len(stream)),
                ):
                    assert all(len(r[field]) == n for r in runs)
                    assert summary[field] == quantiles(
                        [t for r in runs for t in r[field]]
                    )


def test_initial_unmatched_query_survives_partial_rebuild():
    queries, stream = inputs(7, "mixed")
    panel = (*queries, replace(queries[0], region="outside"))
    impact = Impact()
    counts = audit(panel, stream[:2], METHODS[1:], inspect_update=impact)
    assert impact.rebuilds == [1]
    assert counts["history"] == 2 * (SIZE + 1)
