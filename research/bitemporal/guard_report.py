"""Recheck archived schedules, input hashes and nearest-rank summaries offline."""

import gzip
import json
from hashlib import sha256
from itertools import product
from math import ceil
from pathlib import Path

from literal_guard_audit import METHODS, stream
from retirement_audit import VARIANTS, revisions


def load(name):
    path = Path(__file__).parent / "results" / f"20261230-{name}.jsonl.gz"
    with gzip.open(path, "rt", encoding="utf-8") as file:
        return list(map(json.loads, file))


def check(row, groups, methods):
    batches = tuple(groups)
    assert row["input_sha256"] == sha256(repr(batches).encode()).hexdigest()
    assert row["samples"].keys() == row["summary"].keys() == methods.keys()
    for m, runs in row["samples"].items():
        assert len(runs) == len(methods)
        assert row["summary"][m]["peak_bytes"] > 0
        for field, n in (("update_ns", len(batches)), ("read_ns", len(batches) + 1)):
            assert all(len(r[field]) == n for r in runs)
            samples = sorted(t for r in runs for t in r[field])
            assert samples[0] > 0
            assert row["summary"][m][field] == [
                samples[ceil(len(samples) * p / 100) - 1] for p in (50, 95, 99)
            ]


def report():
    guards = load("guard")
    for row, (f, g, e) in zip(
        guards, product((1, 4, 8), (0, 10, 30), (1, 40)), strict=True
    ):
        assert (row["fanout"], row["gaps_per_rule"], row["edits"]) == (f, 2 * g, e)
        check(row, stream(f, g, e), METHODS)
        positions = 80 * f if g != 30 and e == 1 else 0
        assert row["positions"] == {"guard": positions, "bounded": min(positions, 320)}
    for m in ("dependent", "literal", "guard"):
        pairs = [(row["summary"]["bounded"], row["summary"][m]) for row in guards]
        print(
            m,
            "lower update median",
            sum(b["update_ns"][0] < a["update_ns"][0] for b, a in pairs),
            "lower peak",
            sum(b["peak_bytes"] < a["peak_bytes"] for b, a in pairs),
        )
    for row, n in zip(load("retirement"), (0, 1, 4), strict=True):
        check(row, revisions(n), VARIANTS)
        assert row["replaced"] == n
        # Initial batch, six corrections, then policy + six corrections, three times.
        full = [320, 320]
        stale = [320, 320 - 80 * n]
        vacant = [320 - 80 * n, 320 - 80 * n]
        assert row["occupancy"]["bounded"] == [[0, 0]] + [full] * 6 + [stale] * 21
        assert (
            row["occupancy"]["retiring"]
            == [[0, 0]] + [full] * 6 + ([vacant] + [full] * 6) * 3
        )
        print(
            n,
            "replaced",
            {m: stats["update_ns"] for m, stats in row["summary"].items()},
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    report()
