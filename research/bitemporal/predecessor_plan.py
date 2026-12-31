"""Bounded RP-5 control: choose stored points and restart frames together."""

from predecessor_check import Certificate


def solve(raw, table, depth, limit, *, max_states=100000):
    """One trusted contiguous sequence. No fallback to an unproven minimum."""
    if (
        not raw
        or any(type(x) is not int or x < 0 for x in (depth, limit, max_states))
        or any(len(frame) > limit for frame in raw)
    ):
        raise ValueError("invalid or infeasible problem")
    body, full, delta = table
    labels = []
    parents = []
    layer = {(-1, 0, 0): 0}
    remaining = max_states
    for j, frame in enumerate(raw):
        n = len(frame)
        costs = {}
        previous = {}

        for state, price in layer.items():
            i, d, s = state
            moves = [((j, 0, n), price + full[j], "F")]
            if i >= 0 and s + n <= limit:
                if body[i] == body[j]:
                    moves.append((state, price, "R"))
                if d < depth:
                    moves.append(((j, d + 1, s + n), price + delta[i, j], "W"))
            for key, cost, action in moves:
                if key not in costs and len(costs) >= remaining:
                    raise OverflowError("state budget exhausted")
                if key not in costs or cost < costs[key]:
                    costs[key] = cost
                    previous[key] = (state, action)
        remaining -= len(costs)
        labels.append(tuple((*state, cost) for state, cost in costs.items()))
        parents.append(previous)
        layer = costs
    end = min(layer, key=layer.get)
    price = layer[end]
    actions = []
    for links in reversed(parents):
        end, action = links[end]
        actions.append(action)
    return Certificate("".join(reversed(actions)), price, tuple(labels))
