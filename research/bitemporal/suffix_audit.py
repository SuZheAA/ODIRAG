"""Controls for many versions, sparse time, irrelevant policy prefixes and tails."""

import json
import platform
from hashlib import sha256
from itertools import product

from benchmark import quantiles
from fact_oracle import point
from fact_receipt import packet, verify
from fragment_audit import METHODS as PREVIOUS
from fragment_audit import Probe, peak, timed
from suffix_retirement import Suffix
from suffix_workload import DAY, DAYS, POSITIONS, D, engine, schedule

METHODS = {**PREVIOUS, "suffix": Suffix}


class Trace(Probe):
    """The two guarded strategies share this observer outside the timer."""

    fallback = None

    def _check(self, ledger, candidates, budget):
        result = super()._check(ledger, candidates, budget)
        self.fallback = result is None
        return result


def audit(stream):
    views = {
        name: engine(type("Observed", (Trace, cls), {}))
        for name, cls in METHODS.items()
    }
    scan = views["scan"]
    for row in stream:
        k = row[0].recorded
        reports = [v.update(*row) for v in views.values()]
        assert all(r == reports[0] and not r.rebuilt for r in reports)
        for view in views.values():
            assert view.cells(k) == scan.cells(k)
            assert (view.remaining, view._polarity) == (scan.remaining, scan._polarity)
    ledger = scan.ledger
    for k, i in product(range(ledger.head + 1), range(DAYS)):
        day = DAY + i * D
        expected = point(ledger, day, k)
        assert all(v.read(day, k) == expected for v in views.values())
    digest = sha256()
    for k in (14, 15):
        raw = packet(views["suffix"], k)
        assert verify(raw, ledger, k)
        digest.update(sha256(raw).digest())
    return {
        "proofs_sha256": digest.hexdigest(),
        "cells": len(scan.cells(ledger.head)),
        "events": len(ledger.log.events),
        "suffix": sum(e.recorded >= 3 for e in ledger.log.events),
        "candidates": scan.candidates,
        "remaining": scan.remaining,
        "examined": {m: v.examined for m, v in views.items()},
        "fallback": {m: views[m].fallback for m in ("hybrid", "suffix")},
    }


def measure(position, slots, gap):
    rows = tuple(schedule(position, slots, gap))
    results = audit(rows)
    names = tuple(METHODS)
    runs = {m: [] for m in names}
    for order in (names, names[::-1]):
        for i in range(len(order)):
            for m in order[i:] + order[:i]:
                runs[m].append(timed(DAYS, rows, METHODS[m], engine))
    summary = {}
    for m, records in runs.items():
        summary[m] = {
            "final_ns": quantiles([r["updates"][-1] for r in records]),
            "read_ns": quantiles([v for r in records for v in r["reads"]]),
            "peak_bytes": peak(DAYS, rows, METHODS[m], engine),
        }
    return {
        "position": position,
        "slots": slots,
        "gap": gap,
        "input_sha256": sha256(repr(rows).encode()).hexdigest(),
        "python": platform.python_version(),
        "results": results,
        "samples": runs,
        "summary": summary,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for s, g in product((1, 4), (False, True)):
        proofs = set()
        for pos in POSITIONS:
            result = measure(pos, s, g)
            proofs.add(result["results"]["proofs_sha256"])
            assert len(proofs) == 1
            print(json.dumps(result, sort_keys=True, separators=(",", ":")), flush=True)
