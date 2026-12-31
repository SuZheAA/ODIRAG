"""Offline integrity checks for the archived prefix and tail controls."""

import json
from hashlib import sha256
from itertools import product
from pathlib import Path

from fragment_report import percentiles
from suffix_workload import POSITIONS, schedule

FILE = Path(__file__).parent / "results" / "20261231-suffix.jsonl"
METHODS = ("scan", "coverage", "hybrid", "suffix")


def check(row, s, g, pos):
    assert (row["slots"], row["gap"], row["position"]) == (s, g, pos)
    stream = tuple(schedule(pos, s, g))
    assert sha256(repr(stream).encode()).hexdigest() == row["input_sha256"]
    result = row["results"]
    p = 3 * s + 2 + (512 if pos != "short" else 0)
    length = 3 * s + 1 + (512 if pos == "tail" else 0)
    assert (result["events"], result["suffix"], result["candidates"]) == (
        p,
        length,
        2 * s,
    )
    assert result["remaining"] == 64 - (8 * s if g else 0)
    # Each slot has one later interval for the newer version and two for
    # the older version. Both sorts together cost 1+4 in this workload.
    charges = {
        "hybrid": 2 * s * p + 5 * s,
        "suffix": 2 * s + p.bit_length() + length + 5 * s,
    }
    assert result["cells"] == 129
    expected = {m: cost > 128 for m, cost in charges.items()}
    assert result["fallback"] == expected
    full = 129 + 5 * s
    assert result["examined"] == {
        "scan": full,
        "coverage": 0,
        **{m: full if fallback else 1 for m, fallback in expected.items()},
    }
    assert set(row["summary"]) == set(row["samples"]) == set(METHODS)
    medians = []
    for name in METHODS:
        runs = row["samples"][name]
        stats = row["summary"][name]
        assert len(runs) == 8
        assert all(len(r["reads"]) == 16 and len(r["updates"]) == 6 for r in runs)
        assert stats["final_ns"] == percentiles(r["updates"][-1] for r in runs)
        assert stats["read_ns"] == percentiles(t for r in runs for t in r["reads"])
        assert stats["peak_bytes"] > 0
        medians.append(round(stats["final_ns"][0] / 1000, 1))
    return charges, medians


def report():
    proofs = {}
    with FILE.open(encoding="utf-8") as f:
        for row, (s, g, pos) in zip(
            map(json.loads, f), product((1, 4), (False, True), POSITIONS), strict=True
        ):
            charges, medians = check(row, s, g, pos)
            digest = row["results"]["proofs_sha256"]
            assert proofs.setdefault((s, g), digest) == digest
            print(s, g, pos, charges, medians)
    assert len(set(proofs.values())) == 4


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    report()
