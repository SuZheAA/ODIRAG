"""Bounded counterexample search, not an optimizer for arbitrary compressed streams."""

import json
from itertools import pairwise

from bundle_limit_audit import exhaustive_dp
from bundle_limit_check import check
from range_certificate import representatives
from range_transport import TAG, dispatch, verify
from source_bundle import pack, verify_bundle
from transport_audit import CAPS, CUTS, ORDERS, QUERY, STOP, build, compressed


def compare(edges, n, cap):
    # Same raw cap, a different objective. Infeasible spans cannot be chosen.
    weights = {
        span: (cost if raw <= cap else cap + 1) for span, (raw, cost) in edges.items()
    }
    if any(cost > cap for raw, cost in edges.values() if raw <= cap):
        raise ValueError("unexpected expansion in this bounded grid")
    dp = exhaustive_dp(weights, n, cap)
    if len(dp) != n + 1:
        raise ValueError("infeasible input")
    best = None
    feasible = 0
    for mask in range(1 << (n - 1)):
        ends = tuple(i for i in range(1, n) if mask & (1 << (i - 1))) + (n,)
        chosen = [edges[a, b] for a, b in pairwise((0,) + ends)]
        if all(size <= cap for size, _ in chosen):
            feasible += 1
            item = (sum(cost for _, cost in chosen), len(ends), ends)
            if best is None or item < best:
                best = item
    if (
        best is None
        or best[:2] != dp[-1]
        or not check(weights, n, cap, best[2], tuple(x for x, _ in dp))
    ):
        raise AssertionError("optimal price mismatch")
    return feasible, best


def catalog(view, docs):
    pairs = [
        (q, k, wire)
        for k in CUTS
        for q, wire in representatives(view.log, QUERY, STOP, k)
    ]
    requests = tuple((q, k) for q, k, _ in pairs)
    wires = tuple(wire for _, _, wire in pairs)
    edges = {}
    if len(pairs) != 14:
        raise ValueError("expected 14 representatives")
    for b in range(1, len(pairs) + 1):
        for a in range(b):
            raw = pack(view.log, requests[a:b], wires[a:b], docs)
            if not verify_bundle(raw, view.log, requests[a:b]):
                raise AssertionError("invalid edge")
            edges[a, b] = len(raw) + TAG, compressed([raw])
    return edges


def records():
    for order in ORDERS:
        view, docs = build(order)
        edges = catalog(view, docs)
        for cap in CAPS:
            plan = dispatch(view, CUTS, docs, cap)
            if not verify(plan, view.log, QUERY, STOP, CUTS, cap):
                raise AssertionError("invalid original dispatch")
            n = plan.ends[-1]
            feasible, (minimum, _, ends) = compare(edges, n, cap)
            old = compressed(blob[TAG:] for blob in plan.packets)
            if old < minimum:
                raise AssertionError("missed original")
            yield {
                "order": list(order),
                "cap": cap,
                "feasible": feasible,
                "old": old,
                "minimum": minimum,
                "old_ends": list(plan.ends),
                "ends": list(ends),
                "raw_at_min": sum(edges[a, b][0] for a, b in pairwise((0,) + ends)),
            }


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True), flush=True)
