"""Offline schedule, work and timing checks. No new measurements."""

import json
from hashlib import sha256
from itertools import product
from math import ceil
from pathlib import Path

from fragment_workload import CASES, SIZES, schedule

SOURCE = Path(__file__).parent / "results" / "20261231-fragments.jsonl"
ORDER = ("scan", "coverage", "hybrid")


def percentiles(data):
    data = sorted(data)
    assert data[0] > 0
    return [data[ceil(len(data) * p / 100) - 1] for p in (50, 95, 99)]


def verify(row, n, case):
    assert (row["days"], row["case"]) == (n, case)
    stream = tuple(schedule(n, case))
    assert row["input_sha256"] == sha256(repr(stream).encode()).hexdigest()
    expected = {"first": 8, "local": 6 * n + 2, "last": 8 * n, "alternate": 8 * n}[case]
    for i, v in zip(range(8), row["visits"], strict=True):
        assert (v["tick"], v["rules"], v["candidates"]) == (3 + 2 * i, 9 + i, 1)
        assert v["steps"] == {
            "scan": expected,
            "coverage": 0,
            "hybrid": expected if n == 8 else 8,
        }
    assert set(row["samples"]) == set(row["summary"]) == set(ORDER)
    groups = {}
    for m in ORDER:
        runs = row["samples"][m]
        assert len(runs) == 3
        assert all(len(r["updates"]) == 18 and len(r["reads"]) == 19 for r in runs)
        stats = row["summary"][m]
        assert stats["peak_bytes"] > 0
        for name, field, first, stride in (
            ("edits_ns", "updates", 2, 2),
            ("updates_ns", "updates", 0, 1),
            ("reads_ns", "reads", 0, 1),
        ):
            assert stats[name] == percentiles(
                t for r in runs for t in r[field][first::stride]
            )
        for size in {stream[j][0].end - stream[j][0].start for j in range(2, 18, 2)}:
            times = [
                r["updates"][j]
                for r in runs
                for j in range(2, 18, 2)
                if stream[j][0].end - stream[j][0].start == size
            ]
            groups.setdefault(size.days, []).append(
                round(percentiles(times)[0] / 1000, 1)
            )
    return groups


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    with SOURCE.open(encoding="utf-8") as f:
        for record, (days, case) in zip(
            map(json.loads, f), product(SIZES, CASES), strict=True
        ):
            print(days, case, verify(record, days, case))
