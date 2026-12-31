"""Verify a weighted interval cover and matching packing without a planner."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Plan:
    full: tuple[int, ...]  # zero-based indices of changed rows, not cutoff times
    dual: tuple[tuple[int, int, int], ...]  # [start, stop), positive weight


def check(
    widths, budget, plan, *, costs=None, sizes=None, byte_limit=None, terminal=None
):
    """Given trusted (row size, writes) pairs, return certified cost or None."""
    if type(budget) is not int or budget < 0 or type(plan) is not Plan:
        return None
    n = len(widths)
    prices = widths if costs is None else costs
    if n != len(prices):
        return None
    if type(plan.full) is not tuple or type(plan.dual) is not tuple:
        return None
    if len(plan.full) > n or len(plan.dual) > n:
        return None
    last = -1
    for i in plan.full:
        if type(i) is not int or not last < i < n:
            return None
        last = i
    full = set(plan.full)
    if sizes is None:
        if byte_limit is not None or terminal is not None:
            return None
    elif (
        type(byte_limit) is not int
        or byte_limit < 0
        or len(sizes) != n
        or (n and 0 not in full)
    ):
        return None
    if terminal is not None and (
        len(terminal) != n or any(type(t) is not int or t < 0 for t in terminal)
    ):
        return None
    output = [0]
    start = 0
    replay = price = 0
    prefix = [0]
    for i, (size, writes) in enumerate(widths):
        if type(size) is not int or type(writes) is not int or not 0 < writes <= size:
            return None
        complete, partial = prices[i]
        if (
            type(complete) is not int
            or type(partial) is not int
            or not 0 <= partial <= complete
        ):
            return None
        if sizes is not None:
            if type(sizes[i]) is not int or sizes[i] <= 0:
                return None
            if i in full:
                start = i
            output.append(output[-1] + sizes[i])
            extra = 0 if terminal is None else terminal[i]
            if output[-1] - output[start] + extra > byte_limit:
                return None
        prefix.append(prefix[-1] + writes)
        if i in full:
            replay = 0
            price += complete
        else:
            replay += writes
            price += partial
            if replay > budget:
                return None
    loads = [0] * (n + 1)
    lower = sum(delta for _, delta in prices)
    for item in plan.dual:
        if (
            type(item) is not tuple
            or len(item) != 3
            or any(type(x) is not int for x in item)
        ):
            return None
        a, b, weight = item
        if not 0 <= a < b <= n or weight <= 0:
            return None
        # Without a checkpoint here, the closest possible restart is a-1.
        extra = 0 if terminal is None else terminal[b - 1]
        forced = sizes is not None and (
            a == 0 or output[b] - output[a - 1] + extra > byte_limit
        )
        if not forced and prefix[b] - prefix[a] <= budget:
            return None
        loads[a] += weight
        loads[b] -= weight
        lower += weight
    load = 0
    for (complete, partial), change in zip(prices, loads[:-1], strict=True):
        load += change
        if load > complete - partial:
            return None
    return price if lower == price else None
