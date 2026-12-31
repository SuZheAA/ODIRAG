"""Independent bounded enumeration and replay for whole-dictionary archives."""

import json
from hashlib import sha256
from itertools import product

from fact_archive import choose
from fact_receipt import expected, packet
from zstd_audit import cases
from zstd_history import admit, candidates
from zstd_report import load


def minimum(costs, writes, sizes, budget, limit):
    """Enumerate all tails; do not use the sliding window or clip prices."""
    best = None
    for tail in product((0, 1), repeat=len(costs) - 1):
        total = work = emitted = 0
        for i, delta in enumerate((0,) + tail):
            total += costs[i][delta]
            work = work + writes[i] if delta else 0
            emitted = emitted + sizes[i] if delta else sizes[i]
            if work > budget or emitted > limit:
                break
        else:
            best = total if best is None else min(total, best)
    return best


def peak(full, sizes):
    start = 0
    high = 0
    for j in range(len(sizes)):
        if j in full:
            start = j
        high = max(high, sum(sizes[start : j + 1]))
    return high


def records():
    for old, (name, view, docs, cuts) in zip(load("history"), cases(), strict=True):
        truth = tuple(expected(view.ledger, k, documents=docs) for k in cuts)
        sent = tuple(packet(view, k, documents=docs) for k in cuts)
        if (
            old["case"] != name
            or list(cuts) != old["cuts"]
            or sent != truth
            or [sha256(t).hexdigest() for t in truth] != old["hashes"]
        ):
            raise AssertionError("historical receipt drift")
        pairs = candidates(sent)["whole"]
        trusted = candidates(truth)["whole"]
        costs = [list(map(len, pair)) for pair in pairs]
        sizes = tuple(map(len, truth))
        largest = max(sizes)
        rows = []
        for budget in (1, 2, 4):
            prior = next(row for row in old["placements"] if row["budget"] == budget)
            base = choose(pairs, budget)
            price = sum(map(len, base.frames))
            if price != prior["bytes"]["whole"]:
                raise AssertionError("unconstrained price drift")
            high = peak(base.plan.full, sizes)
            for limit in (largest, 3 * largest // 2, 2 * largest, 3 * largest):
                store = choose(pairs, budget, sizes=sizes, byte_limit=limit)
                read = admit(store, budget, trusted, truth, byte_limit=limit)
                amount = sum(map(len, store.frames))
                observed = peak(store.plan.full, sizes)
                exact = minimum(costs, [1] * len(sizes), sizes, budget, limit)
                if (
                    observed > limit
                    or amount != exact
                    or amount < price
                    or (high <= limit and amount != price)
                    or any(read(i) != t for i, t in enumerate(truth))
                ):
                    raise AssertionError((name, budget, limit))
                rows.append(
                    {
                        "budget": budget,
                        "limit": limit,
                        "base": price,
                        "unbounded_peak": high,
                        "bytes": amount,
                        "peak": observed,
                        "full": store.plan.full,
                        "dual": store.plan.dual,
                    }
                )
        yield {"case": name, "sizes": sizes, "costs": costs, "plans": rows}


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True), flush=True)
