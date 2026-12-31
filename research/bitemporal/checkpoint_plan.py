"""Offline reference-count minimum for a fixed maximum number of replayed writes."""

from collections import deque

from checkpoint_check import Plan


def optimize(widths, budget, *, costs=None, sizes=None, byte_limit=None, terminal=None):
    """One pass over positive widths. No future information enters online queries."""
    if type(budget) is not int or budget < 0:
        raise ValueError("invalid budget")
    prices = widths if costs is None else costs
    if len(prices) != len(widths):
        raise ValueError("one cost pair per width")
    if sizes is None:
        if byte_limit is not None or terminal is not None:
            raise ValueError("missing reconstructed sizes")
    elif (
        type(byte_limit) is not int
        or byte_limit < 0
        or len(sizes) != len(widths)
        or any(type(s) is not int or not 0 < s <= byte_limit for s in sizes)
    ):
        raise ValueError("invalid or infeasible reconstructed byte limit")
    if terminal is not None and (
        len(terminal) != len(widths)
        or any(
            type(t) is not int or t < 0 or t + sizes[i] > byte_limit
            for i, t in enumerate(terminal)
        )
    ):
        raise ValueError("invalid or infeasible terminal output")
    candidates = deque()
    first = materialized = 0
    parent, dual = [], []
    price = left = pending = 0
    for i, (size, writes) in enumerate(widths):
        if type(size) is not int or type(writes) is not int or not 0 < writes <= size:
            raise ValueError("invalid width")
        full, delta = prices[i]
        if type(full) is not int or type(delta) is not int or not 0 <= delta <= full:
            raise ValueError("invalid price")
        value = price + full - delta
        while candidates and candidates[-1][0] >= value:
            candidates.pop()
        candidates.append((value, i))
        pending += writes
        while pending > budget:
            pending -= widths[left][1]
            left += 1
        earliest = left - 1
        if sizes is not None:
            # Unlike delta writes, the starting checkpoint also emits a receipt.
            materialized += sizes[i]
            # A terminal reissue is charged once, only at the target. A restart
            # forced by an earlier target remains mandatory if this charge drops.
            extra = 0 if terminal is None else terminal[i]
            while materialized + extra > byte_limit:
                materialized -= sizes[first]
                first += 1
            earliest = max(earliest, first)
        if earliest < 0:
            parent.append(-1)
            continue
        # [earliest, i] must contain a checkpoint, possibly forced by a prefix.
        while candidates[0][1] < earliest:
            candidates.popleft()
        best, pos = candidates[0]
        if best > price:
            dual.append((earliest, i + 1, best - price))
        price = best
        parent.append(pos)
    selected = []
    end = len(parent)
    while end and parent[end - 1] >= 0:
        end = parent[end - 1]
        selected.append(end)
    return Plan(tuple(reversed(selected)), tuple(dual))
