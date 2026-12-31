"""Budgeted RP-5 audit of a frozen display selection. No change to search."""

from dataclasses import dataclass

from cost_search import Requests, Source, _Cover, _cover, _prices
from model import Log
from rank_check import binding, encode


@dataclass(frozen=True)
class Audit:
    nodes: int
    payload: bytes | None  # None means unresolved, never a proof


def certify(
    log: Log,
    requests: Requests,
    wires: tuple[str, ...],
    costs,
    selected: tuple[Source, ...],
    *,
    max_nodes: int,
    decompose: bool = False,
) -> Audit:
    if type(max_nodes) is not int or max_nodes < 0:
        raise ValueError("invalid audit budget")
    cover = _cover(log, requests, wires)
    prices = _prices(cover, costs)
    candidate = frozenset(selected)
    if selected != tuple(sorted(candidate)) or not cover.feasible(candidate):
        raise ValueError("expected a sorted feasible display set")
    digest = binding(wires, prices, selected)
    parts = _components(cover) if decompose else []
    if len(parts) < 2 or not (candidate - cover.required) <= frozenset().union(
        *(c.sources for c in parts)
    ):
        nodes, trace, better = _prove(cover, prices, candidate, max_nodes)
        if better is None:
            return Audit(
                nodes, None if trace is None else encode([digest, "optimal", trace])
            )
    else:
        ids = {s: i for i, s in enumerate(sorted(prices))}
        nodes, trees = 0, []
        for part in parts:
            used, trace, improvement = _prove(
                part,
                {s: prices[s] for s in part.sources},
                candidate & part.sources,
                max_nodes - nodes,
            )
            nodes += used
            if improvement is not None:
                better = (candidate - part.sources) | improvement
                break
            if trace is None:
                return Audit(nodes, None)
            trees.append([sorted(ids[s] for s in part.sources), trace])
        else:
            return Audit(nodes, encode([digest, "components", trees]))
    indices = [i for i, s in enumerate(sorted(prices)) if s in better]
    return Audit(nodes, encode([digest, "better", indices]))


def _components(cover):
    """Connect remaining obligations by shared source keys, in first-row order."""
    groups = [g for g in cover.targets if g.isdisjoint(cover.required)]
    readers = {}
    for i, group in enumerate(groups):
        for key in group:
            readers.setdefault(key, []).append(i)
    seen, parts = set(), []
    for i in range(len(groups)):
        if i in seen:
            continue
        rows, keys, stack = [], set(), [i]
        while stack:
            j = stack.pop()
            if j in seen:
                continue
            seen.add(j)
            rows.append(j)
            for key in groups[j] - keys:
                keys.add(key)
                stack.extend(readers[key])
        parts.append(
            _Cover(frozenset(keys), frozenset(), tuple(groups[j] for j in sorted(rows)))
        )
    return parts


def _prove(cover, prices, candidate, max_nodes):
    """Return consumed nodes, closed trace or improving set, never partial proof."""
    ids = {s: i for i, s in enumerate(sorted(prices))}
    base = 1 << len(ids)
    weights = {
        s: (cost * (len(ids) + 1) + 1) * base - (base >> (ids[s] + 1))
        for s, cost in prices.items()
    }
    target = sum(weights[s] for s in candidate)
    trace = []
    stack = [(cover.required, frozenset())]
    while stack:
        if len(trace) == max_nodes:
            return len(trace), None, None
        inside, outside = stack.pop()
        active = [
            (i, g - outside)
            for i, g in enumerate(cover.targets)
            if g.isdisjoint(inside)
        ]
        active.sort(key=lambda pair: len(pair[1]))
        if active and not active[0][1]:
            trace.append(None)
            continue
        slack = weights.copy()
        dual = [0] * len(cover.targets)
        for i, group in active:
            dual[i] = min(slack[s] for s in group)
            for s in group:
                slack[s] -= dual[i]
        if sum(weights[s] for s in inside) + sum(dual) >= target:
            trace.append(dual)
        elif not active:
            return len(trace) + 1, None, inside
        else:
            choice = min(active[0][1], key=weights.__getitem__)
            trace.append(ids[choice])
            stack.append((inside, outside | {choice}))
            stack.append((inside | {choice}, outside))
    return len(trace), trace, None
