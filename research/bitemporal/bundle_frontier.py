"""Exact segment counts, shared-XML costs and integer per-packet sensitivity."""

import json
from collections import Counter
from hashlib import sha256

from bundle_limit_audit import fill, measurements
from bundle_limit_check import check
from bundle_limits import Limited


def by_count(sizes, n, cap):
    """Find least payload bytes at every feasible packet count."""
    costs = [{0: 0}]
    for i in range(1, n + 1):
        row = {}
        for j in range(i):
            price = sizes[j, i]
            if price > cap:
                continue
            for k, prev in costs[j].items():
                value = prev + price
                if k + 1 not in row or row[k + 1] > value:
                    row[k + 1] = value
        costs.append(row)
    return costs[-1]


def threshold(prices):
    m = min(prices)
    return max(
        [0]
        + [
            (prices[m] - price + k - m - 1) // (k - m)
            for k, price in prices.items()
            if k > m
        ]
    )


def frontier(items, sizes):
    n = len(items)
    budgets = sorted({s - d for s in sizes.values() for d in (0, 1)})
    summary = Counter()
    results = []
    for cap in budgets:
        prices = by_count(sizes, n, cap)
        if not prices:
            continue
        m = min(prices)
        greedy, used = fill(sizes, n, cap)
        if len(greedy) != m or prices[m] > used:
            raise AssertionError("fewest packet control")
        least = min(prices.values())
        fee = threshold(prices)
        for charge in sorted({0, fee, max(0, fee - 1)}):
            stream = Limited(cap, fee=charge)
            for item in items:
                stream.append(item)
            ends, labels = stream.plan()
            best = min(x + charge * k for k, x in prices.items())
            if best != labels[-1] or not check(sizes, n, cap, ends, labels, fee=charge):
                raise AssertionError("wrong weighted cost")
            if (best == prices[m] + charge * m) != (charge >= fee):
                raise AssertionError("fee threshold")
        summary["feasible"] += 1
        summary["same_count_improves"] += int(used > prices[m])
        summary["more_packets_help"] += int(prices[m] > least)
        summary["both"] += int(used > prices[m] > least)
        results.append(
            {
                "cap": cap,
                "greedy": used,
                "minimum_packets": m,
                "at_minimum": prices[m],
                "minimum_bytes": least,
                "first_best": min(k for k in prices if prices[k] == least),
                "fee": fee,
            }
        )
    return {
        "counts": dict(summary),
        "largest_fee": max(results, key=lambda r: r["fee"]),
        "max_same_gain": max(results, key=lambda r: r["greedy"] - r["at_minimum"]),
        "sha256": sha256(json.dumps(results, sort_keys=True).encode()).hexdigest(),
    }


def records():
    for name, order, items, sizes in measurements():
        yield {"case": name, "order": order, **frontier(items, sizes)}


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True), flush=True)
