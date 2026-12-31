"""Sweep every change point of the measured interval feasibility relation."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from bundle_catalog import panels
from bundle_limit_check import check
from bundle_limits import Limited, measure
from source_audit import archive
from source_bundle import pack

ROOT = Path(__file__).parent / "results"


def exhaustive_dp(sizes, n, cap):
    """All possible last cuts. Break cost ties by fewest packets."""
    best = [(0, 0)]
    for i in range(1, n + 1):
        candidates = [
            (best[j][0] + sizes[j, i], best[j][1] + 1)
            for j in range(i)
            if sizes[j, i] <= cap
        ]
        if not candidates:
            break
        best.append(min(candidates))
    return best


def fill(sizes, n, cap):
    ends = []
    start = price = 0
    while start < n:
        stop = max(i for i in range(start + 1, n + 1) if sizes[start, i] <= cap)
        price += sizes[start, stop]
        ends.append(stop)
        start = stop
    return tuple(ends), price


def sweep(items, sizes):
    n = len(items)
    budgets = sorted({size - gap for size in sizes.values() for gap in (0, 1)})
    totals = Counter()
    cases = []
    for b in budgets:
        best = exhaustive_dp(sizes, n, b)
        run = Limited(b)
        earlier = ()
        revised = False
        for i, item in enumerate(items, 1):
            if i == len(best):
                old = run.plan()
                try:
                    run.append(item)
                except ValueError:
                    if run.plan() != old or sizes[i - 1, i] <= b:
                        raise AssertionError("infeasible admission")
                    break
                raise AssertionError("accepted oversize request")
            if run.append(item) != best[i][0]:
                raise AssertionError(("prefix", i, b))
            ends, prices = run.plan()
            if not check(sizes, i, b, ends, prices):
                raise AssertionError(("bound", i, b))
            revised |= not set(earlier[:-1]).issubset(ends)
            earlier = ends
            totals["prefixes"] += 1
        else:
            ends, prices = run.plan()
            greedy, cost = fill(sizes, n, b)
            if cost < prices[-1] or len(greedy) > best[-1][1]:
                raise AssertionError("invalid optimum")
            totals["feasible"] += 1
            totals["greedy_larger"] += int(cost > prices[-1])
            totals["extra_required"] += int(len(greedy) < best[-1][1])
            totals["revised"] += int(revised)
            totals["candidates"] += run.candidates
            totals["all_edges"] += sum(x <= b for x in sizes.values())
            cases.append((b, prices[-1], ends, cost, greedy, best[-1][1], revised))
    totals["tested"] = len(budgets)
    winner = max(cases, key=lambda r: r[3] - r[1])
    return dict(totals), winner, sha256(json.dumps(cases).encode()).hexdigest()


def measurements():
    docs = archive()
    with (ROOT / "20261229-bundle-catalog.jsonl").open() as f:
        for row, case in zip(map(json.loads, f), panels(), strict=True):
            name, order, log, requests, wires = case
            if (row["name"], row["order"], row["n"]) != (name, order, len(requests)):
                raise ValueError("wrong catalog")
            sizes = {(a, b): length for a, b, length, _ in row["edges"]}
            digests = {(a, b): digest for a, b, _, digest in row["edges"]}
            items = []
            for i, (request, wire) in enumerate(zip(requests, wires, strict=True)):
                raw = pack(log, (request,), (wire,), docs)
                if sha256(raw).hexdigest() != digests[i, i + 1]:
                    raise ValueError("changed input")
                items.append(measure(raw, log, request))
            yield name, order, items, sizes


def records():
    for name, order, items, sizes in measurements():
        counts, (b, price, ends, cost, greedy, minimum, revised), digest = sweep(
            items, sizes
        )
        yield {
            "case": name,
            "order": order,
            "counts": counts,
            "max_gap": {
                "cap": b,
                "optimal": price,
                "ends": list(ends),
                "greedy": cost,
                "greedy_ends": list(greedy),
                "fewest_at_optimum": minimum,
                "revised": revised,
            },
            "sha256": digest,
        }


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True))
