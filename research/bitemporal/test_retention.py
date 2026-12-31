"""History invariants and archive integrity without timing assertions."""

import json
from dataclasses import replace

import pytest
from benchmark import SIZE, quantiles
from certificate import verify
from model import Log
from reference import batch
from replay import export
from retention import METHODS, SOURCE, RetentionTrial, experiment
from test_reference import Q, event


@pytest.mark.parametrize("method", METHODS)
def test_sparse_ticks_source_only_writes_and_absent_rows(method):
    panel = (Q, Q, replace(Q, region="other"))
    run = RetentionTrial(method, panel)
    stream = (
        (event(),),
        (replace(event("unrelated", 3), claim="other"),),
        (event(tick=5),),
        (event(tick=8, effect="withdraw"),),
    )
    log = Log()
    for delta in stream:
        log = log.append(*delta)
        run.advance(delta)
    # Duplicated queries have their own rows. A version-only edit must persist.
    expected = (
        [[0, 1, 3, 5, 8]] * 3
        if method.endswith("_dense")
        else [[0, 1, 5, 8], [0, 1, 5, 8], [0]]
    )
    assert [[p.cutoff for p in row] for row in run.rows] == expected
    for k in range(9):
        for i, q in enumerate(panel):
            p = run.history(i, k)
            assert p == batch(log, q, k)
            assert verify(export(p), log, q, k)
    assert run.history(0, 4).steps[0].rule.version == "1"
    assert run.history(0, 7).steps[0].rule.version == "5"
    for invalid in (-1, True, 9):
        with pytest.raises(ValueError):
            run.history(0, invalid)
    with pytest.raises(IndexError):
        run.history(-1, 1)


def test_reject_input_drift_before_measuring():
    with pytest.raises(ValueError, match="input drift"):
        experiment(7, "growth", "bad fingerprint")


def test_matched_inputs_records_and_samples():
    path = SOURCE.with_name("20261226-retention.jsonl")
    with SOURCE.open() as f, path.open() as g:
        baseline = json.loads(next(f))
        header = json.loads(next(g))
        assert header["cells"] == baseline["cells"]
        assert header["methods"] == list(METHODS)
        for cell, old, new in zip(
            header["cells"], map(json.loads, f), map(json.loads, g), strict=True
        ):
            assert cell == [new["seed"], new["case"]]
            assert old["input_sha256"] == new["input_sha256"]
            for key in ("affected", "changed", "certificates", "history", "batch"):
                assert old["audit"][key] == new["audit"][key]
            ticks = len(old["pairs"])
            for name in METHODS:
                assert new["audit"][name] == old["audit"][name.split("_")[0]]
                summary = new["summary"][name]
                expected = (
                    SIZE * (ticks + 1)
                    if name.endswith("_dense")
                    else 2 * SIZE + old["audit"]["affected"]
                )
                assert summary["row_records"] == expected
                assert 0 < summary["live_python_bytes"] <= summary["peak_python_bytes"]
                samples = new["samples"][name]
                assert len(samples) == len(METHODS)
                assert quantiles([s["init_ns"] for s in samples]) == summary["init_ns"]
                for field, n in (("update_ns", ticks - 1), ("history_ns", ticks)):
                    assert all(len(s[field]) == n for s in samples)
                    assert (
                        quantiles([x for s in samples for x in s[field]])
                        == summary[field]
                    )
