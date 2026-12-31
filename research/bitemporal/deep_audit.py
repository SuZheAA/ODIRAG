"""Deterministic depth replay. Count budget fallbacks separately from display cost."""

import json
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from itertools import product

from deep_history import DAYS, STOP, Q, prices, stream
from fact_oracle import point
from fact_public import obs
from fact_receipt import packet
from literal_audit import DAY, D
from suffix_audit import METHODS, Trace
from window_display import decide, propose

DEPTH = 192
CHECKPOINTS = (8, 124, 125, 192)


def workload(shape, markers):
    initial, *tail = stream(shape, DEPTH)
    if markers:
        initial += tuple(
            obs(Q, 1, f"irrelevant{i}", i, i + 1, True, "marker")
            for i in range(0, DAYS, 2)
        )
    return (initial, *tail)


def display(view, k, raw):
    ledger = view.ledger
    costs = prices(view, k)
    # Independent truth for this fixture: a shared winner costs three, both
    # halves cost four. Every visible veto version is separately mandatory.
    needed = set()
    for i in range(2, 10):
        day = DAY + i * D
        tick = max(
            e.recorded
            for e in ledger.log.events
            if e.slot[1] == "veto" and e.recorded <= k and e.start <= day < e.end
        )
        needed.add(("veto", str(tick)))
    floor = 3 + sum(1 + int(t) % 5 for _, t in needed)
    records = []
    for nodes in (0, 4, 32):
        witness = propose(raw, ledger, k, costs, max_nodes=nodes)
        assert needed <= set(witness.candidate)
        decisions = [
            decide(raw, ledger, k, costs, witness, cap=c)
            for c in (floor - 1, floor, floor + 1)
        ]
        bounds = decisions[0].bounds
        assert bounds.lower <= floor <= bounds.upper
        assert decisions[0].status == "over" and decisions[-1].status == "fits"
        if nodes == 0:
            assert decisions[1].status == "unresolved"
        if nodes == 32:
            assert decisions[1].status == "fits" and bounds.upper == floor
        assert all((d.display is not None) == (d.status == "fits") for d in decisions)
        for s in needed:
            bad = replace(
                witness, candidate=tuple(x for x in witness.candidate if x != s)
            )
            try:
                decide(raw, ledger, k, costs, bad, cap=floor + 1)
            except ValueError as exc:
                assert "infeasible" in str(exc)
            else:
                raise AssertionError("missing mandatory version accepted")
        records.append(
            {
                "nodes": nodes,
                "lower": bounds.lower,
                "upper": bounds.upper,
                "status": [d.status for d in decisions],
                "rejected": len(needed),
            }
        )
    return {
        "tick": k,
        "mandatory": sorted(needed),
        "min_cost": floor,
        "receipt_sha256": sha256(raw).hexdigest(),
        "runs": records,
    }


def replay(shape, markers):
    rows = workload(shape, markers)
    views = {
        m: type("Observed", (Trace, cls), {})(Q, STOP, capacity=64)
        for m, cls in METHODS.items()
    }
    scan = views["scan"]
    saved = {}
    counts = Counter()
    outcomes = []
    for row in rows:
        tick = row[0].recorded
        for view in views.values():
            view.fallback = None
        reports = [v.update(*row) for v in views.values()]
        assert all(r == reports[0] for r in reports)
        for v in views.values():
            assert v.cells(tick) == scan.cells(tick)
            assert v._polarity == scan._polarity and v.remaining == scan.remaining
        if tick % 2 == 0:
            for m in ("suffix", "hybrid"):
                route = {True: "fallback", False: "coverage", None: "skip"}[
                    views[m].fallback
                ]
                counts[m + "_" + route] += 1
            outcomes.append(
                [
                    tick,
                    len(scan.cells(tick)),
                    scan.candidates,
                    views["hybrid"].fallback,
                    views["suffix"].fallback,
                ]
            )
        if tick in {2 * d + 1 for d in CHECKPOINTS}:
            saved[tick] = packet(views["suffix"], tick)
    # All historical comparisons take place against the final immutable ledger.
    for k, i in product(range(len(rows) + 1), range(DAYS)):
        day = DAY + i * D
        target = point(scan.ledger, day, k)
        assert all(v.read(day, k) == target for v in views.values())
    checks = []
    for k, raw in saved.items():
        assert all(packet(v, k) == raw for v in views.values())
        checks.append(display(views["suffix"], k, raw))
    return {
        "shape": shape,
        "markers": markers,
        "depth": DEPTH,
        "input_sha256": sha256(repr(rows).encode()).hexdigest(),
        "points": (len(rows) + 1) * DAYS,
        "routes": outcomes,
        "counts": dict(counts),
        "checks": checks,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for shape in ("whole", "islands"):
        plain = None
        for flag in (False, True):
            row = replay(shape, flag)
            signature = [
                (r["mandatory"], r["min_cost"], r["runs"]) for r in row["checks"]
            ]
            if plain is not None:
                assert plain == signature
            plain = signature
            print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
