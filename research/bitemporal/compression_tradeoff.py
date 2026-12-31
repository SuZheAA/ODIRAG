"""Check for disjoint minimizers across all raw capacity change points."""

import json
from itertools import pairwise

from bundle_limit_audit import exhaustive_dp
from compressed_cuts import catalog
from transport_audit import ORDERS, build


def sweep(edges, n):
    # A partition first becomes feasible at its largest raw packet length.
    frontier = {}
    for mask in range(1 << (n - 1)):
        cuts = tuple(i for i in range(1, n) if mask & (1 << (i - 1))) + (n,)
        chosen = [edges[a, b] for a, b in pairwise((0,) + cuts)]
        raw, compressed = zip(*chosen, strict=True)
        frontier.setdefault(max(raw), []).append((sum(raw), sum(compressed), cuts))
    cheapest = smallest = None
    raw_table = {k: v[0] for k, v in edges.items()}
    for cap in sorted(frontier):
        options = frontier[cap]
        if cheapest is not None:
            options.extend((cheapest, smallest))
        cheapest = min(options)
        smallest = min(options, key=lambda x: (x[1], x[0], x[2]))
        alt_table = {k: (v if r <= cap else cap + 1) for k, (r, v) in edges.items()}
        if any(c > r for r, c in edges.values()):
            raise ValueError("compression expanded an edge")
        for table, price in ((raw_table, cheapest[0]), (alt_table, smallest[1])):
            dp = exhaustive_dp(table, n, cap)
            if len(dp) != n + 1 or dp[-1][0] != price:
                raise AssertionError("price disagreement")
        yield {
            "cap": cap,
            "raw_first": cheapest,
            "compressed_first": smallest,
            "disjoint": cheapest[1] > smallest[1],
        }


def records():
    for order in ORDERS:
        edges = catalog(*build(order))
        rows = list(sweep(edges, 14))
        yield {"order": order, "rows": rows}


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True), flush=True)
