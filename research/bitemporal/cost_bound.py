"""RP-5 display-cost bounds. No claim about cardinality or key tie breaks."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from cost_search import Requests, Source, _cover, _prices
from model import Log


@dataclass(frozen=True)
class CostInterval:
    lower: int
    upper: int


def dual_weights(
    log: Log,
    requests: Requests,
    certificates: tuple[str, ...],
    costs: Mapping[Source, int],
) -> tuple[int, ...]:
    """One weight per definite answer, in request order. Skip mandatory coverage."""
    cover = _cover(log, requests, certificates)
    slack = _prices(cover, costs)
    weights = [0] * len(cover.targets)
    for i, group in sorted(enumerate(cover.targets), key=lambda item: len(item[1])):
        if group.isdisjoint(cover.required):
            weight = min(slack[s] for s in group)
            weights[i] = weight
            for source in group:
                slack[source] -= weight
    return tuple(weights)


def check_cost(
    log: Log,
    requests: Requests,
    certificates: tuple[str, ...],
    costs: Mapping[Source, int],
    sources: tuple[Source, ...],
    weights: tuple[int, ...],
) -> CostInterval:
    """Check a primal cover and arbitrary dual witness against trusted inputs."""
    cover = _cover(log, requests, certificates)
    prices = _prices(cover, costs)
    if type(sources) is not tuple or any(
        type(s) is not tuple or len(s) != 2 or any(type(x) is not str for x in s)
        for s in sources
    ):
        raise ValueError("expected versioned sources")
    chosen = frozenset(sources)
    if len(chosen) != len(sources) or not cover.feasible(chosen):
        raise ValueError("infeasible or duplicate sources")
    if type(weights) is not tuple or len(weights) != len(cover.targets):
        raise ValueError("expected one weight per definite answer")
    loads = Counter()
    for group, weight in zip(cover.targets, weights, strict=True):
        if type(weight) is not int or weight < 0:
            raise ValueError("expected nonnegative integer weights")
        if weight and not group.isdisjoint(cover.required):
            raise ValueError("mandatory coverage already paid")
        for source in group:
            loads[source] += weight
    if any(load > prices[s] for s, load in loads.items()):
        raise ValueError("source capacity exceeded")
    lower = sum(prices[s] for s in cover.required) + sum(weights)
    return CostInterval(lower, sum(prices[s] for s in chosen))
