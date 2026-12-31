"""Check the archived costs and classify removals against daily RP-2 proofs."""

import json
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path

from dated_facts import Ledger
from deep_audit import CHECKPOINTS, DEPTH, workload
from deep_history import DAY, DAYS, STOP, D, Q
from fact_oracle import point
from fact_receipt import expected

SOURCE = Path(__file__).parent / "results" / "20261231-deep.jsonl"


def check(row, shape, markers):
    assert (row["shape"], row["markers"], row["depth"]) == (shape, markers, DEPTH)
    rows = workload(shape, markers)
    assert row["input_sha256"] == sha256(repr(rows).encode()).hexdigest()
    ledger = Ledger(Q, STOP)
    for group in rows:
        ledger = ledger.append(*group)
    assert row["points"] == (ledger.head + 1) * DAYS
    counts = Counter()
    for d, (tick, cells, candidates, h, s) in zip(
        range(1, DEPTH + 1), row["routes"], strict=True
    ):
        assert tick == 2 * d
        if markers:
            assert cells == 12
        for method, flag in (("hybrid", h), ("suffix", s)):
            assert (flag is None) == (candidates == 0)
            counts[
                method + "_" + {None: "skip", False: "coverage", True: "fallback"}[flag]
            ] += 1
        if shape == "whole" and markers and candidates:
            assert s == ((d + 3).bit_length() + 4 > 11)
    assert dict(counts) == row["counts"]

    states = Counter()
    verdicts = Counter()
    for depth, entry in zip(CHECKPOINTS, row["checks"], strict=True):
        k = 2 * depth + 1
        assert entry["tick"] == k
        assert sha256(expected(ledger, k)).hexdigest() == entry["receipt_sha256"]
        steps = {
            (s.rule.evidence.document_id, s.rule.version): s.state
            for i in range(DAYS)
            for s in point(ledger, DAY + i * D, k)[1].steps
            if s.rule.effect != "support"
        }
        assert sorted(steps) == list(map(tuple, entry["mandatory"]))
        optimum = 3 + sum(1 + int(version) % 5 for _, version in steps)
        assert entry["min_cost"] == optimum
        for nodes, run in zip((0, 4, 32), entry["runs"], strict=True):
            assert run["nodes"] == nodes and run["rejected"] == len(steps)
            assert run["lower"] == optimum and run["upper"] == optimum + int(nodes < 32)
            assert run["status"] == [
                "over",
                "unresolved" if nodes < 32 else "fits",
                "fits",
            ]
            states.update(steps.values())
            verdicts.update(run["status"])
    return states, verdicts


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    removed = Counter()
    results = Counter()
    with SOURCE.open(encoding="utf-8") as f:
        for row, (name, flag) in zip(
            map(json.loads, f),
            product(("whole", "islands"), (False, True)),
            strict=True,
        ):
            states, verdicts = check(row, name, flag)
            removed.update(states)
            results.update(verdicts)
            print(name, flag, row["counts"])
    print("omitted", removed, "decisions", results)
