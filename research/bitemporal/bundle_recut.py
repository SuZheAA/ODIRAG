"""Can the previous draft's already closed packets stay fixed at equal cost?"""

import json
from collections import Counter

from bundle_limit_audit import measurements
from bundle_limits import Limited


def previous_cuts(prices, sizes, cap):
    """All nodes lying on a shortest path to this prefix. Reverse tight edges."""
    good = {len(prices) - 1}
    for end in range(len(prices) - 1, 0, -1):
        if end in good:
            good.update(
                j
                for j in range(end)
                if sizes[j, end] <= cap and prices[j] + sizes[j, end] == prices[end]
            )
    return good


def audit(items, sizes):
    counts = Counter()
    example = None
    for b in sorted({cost - drop for cost in sizes.values() for drop in (0, 1)}):
        if any(sizes[i, i + 1] > b for i in range(len(items))):
            continue
        stream = Limited(b)
        before = ()
        forced = changed = False
        for n, item in enumerate(items, 1):
            stream.append(item)
            ends, prices = stream.plan()
            if not set(before[:-1]).issubset(ends):
                changed = True
                counts["moves"] += 1
                closed = before[-2]
                if closed not in previous_cuts(prices, sizes, b):
                    forced = True
                    counts["forced_moves"] += 1
                    if example is None:
                        example = {
                            "cap": b,
                            "n": n,
                            "prior": list(before),
                            "after": list(ends),
                            "fixed_through": closed,
                        }
            before = ends
        counts["changed_caps"] += int(changed)
        counts["forced_caps"] += int(forced)
    return {"counts": dict(counts), "first_forced": example}


def records():
    for name, order, items, sizes in measurements():
        yield {"case": name, "order": order, **audit(items, sizes)}


if __name__ == "__main__":
    for r in records():
        print(json.dumps(r, sort_keys=True))
