"""Replay facts and policies separately from instrumentation and timing."""

import gc
import json
import platform
import tracemalloc
from hashlib import sha256
from itertools import product
from time import perf_counter_ns

from benchmark import quantiles
from fact_oracle import point
from fragment_retirement import Coverage, Hybrid
from fragment_workload import CASES, DAY, SIZES, D, engine, schedule
from literal_delta import Retiring

METHODS = {"scan": Retiring, "coverage": Coverage, "hybrid": Hybrid}


class CountedRows:
    def __init__(self, cells):
        self.cells = cells
        self.examined = 0

    def __len__(self):
        return len(self.cells)

    def __iter__(self):
        for cell in self.cells:
            self.examined += len(cell.steps)
            yield cell


class Probe:
    """Only count the extra retirement pass. The initial overlay is common."""

    def update(self, *entries):
        self.examined = 0
        self.candidates = 0
        return super().update(*entries)

    def _exclude_live(self, candidates, cells):
        rows = CountedRows(cells)
        self.candidates = len(candidates)
        super()._exclude_live(candidates, rows)
        self.examined = rows.examined


def audit(n, stream):
    views = {
        m: engine(type("Counted", (Probe, cls), {}), n) for m, cls in METHODS.items()
    }
    scan = views["scan"]
    records = []
    for k, batch in enumerate(stream, 1):
        reports = [v.update(*batch) for v in views.values()]
        assert all(r == reports[0] and not r.rebuilt for r in reports)
        assert len(scan.cells(k)) == n
        for v in views.values():
            assert v.cells(k) == scan.cells(k)
            assert (v._polarity, v.remaining) == (scan._polarity, scan.remaining)
        if k > 2 and k % 2:
            records.append(
                {
                    "tick": k,
                    "rules": len(scan.ledger.log.events),
                    "candidates": scan.candidates,
                    "remaining": scan.remaining,
                    "steps": {m: v.examined for m, v in views.items()},
                }
            )
    # Re-read *after* all revisions. Compare all days, including initial cutoff.
    for k, i in product(range(len(stream) + 1), range(n)):
        day = DAY + i * D
        target = point(scan.ledger, day, k)
        for v in views.values():
            assert v.read(day, k) == target
    return records


def timed(n, stream, cls, factory=engine):
    gc.collect()
    view = factory(cls, n)
    updates = []
    for batch in stream:
        start = perf_counter_ns()
        view.update(*batch)
        updates.append(perf_counter_ns() - start)
    reads = []
    for k in range(stream[-1][0].recorded + 1):
        d = DAY + ((7 * k) % n) * D
        start = perf_counter_ns()
        view.read(d, k)
        reads.append(perf_counter_ns() - start)
    return {"updates": updates, "reads": reads}


def peak(n, stream, cls, factory=engine):
    gc.collect()
    tracemalloc.start()
    try:
        v = factory(cls, n)
        for batch in stream:
            v.update(*batch)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def summarize(runs):
    return {
        "edits_ns": quantiles([x for r in runs for x in r["updates"][2::2]]),
        "updates_ns": quantiles([x for r in runs for x in r["updates"]]),
        "reads_ns": quantiles([x for r in runs for x in r["reads"]]),
    }


def measure(n, case):
    rows = tuple(schedule(n, case))
    visits = audit(n, rows)
    names = tuple(METHODS)
    samples = {m: [] for m in names}
    for i in range(len(names)):
        for m in names[i:] + names[:i]:
            samples[m].append(timed(n, rows, METHODS[m]))
    summary = {
        m: {**summarize(samples[m]), "peak_bytes": peak(n, rows, cls)}
        for m, cls in METHODS.items()
    }
    return {
        "days": n,
        "case": case,
        "input_sha256": sha256(repr(rows).encode()).hexdigest(),
        "python": platform.python_version(),
        "visits": visits,
        "summary": summary,
        "samples": samples,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for size, case in product(SIZES, CASES):
        print(
            json.dumps(measure(size, case), sort_keys=True, separators=(",", ":")),
            flush=True,
        )
