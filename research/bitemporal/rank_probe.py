"""RP-5 bounded neighborhood refutations. A miss is always inconclusive."""

from collections import defaultdict
from dataclasses import dataclass
from itertools import chain, islice

from cost_search import _cover, _prices
from rank_check import binding, check_rank, encode
from rank_transfer import Snapshot


@dataclass(frozen=True)
class Probe:
    attempts: int
    deletion_checks: int
    packet: bytes | None
    joint_candidates: int = 0
    joint_group_visits: int = 0


def probe(
    snapshot: Snapshot, *, budget: int, priority: str, prior: Snapshot | None = None
) -> Probe:
    """Try deletion then one added source at a time. Verify every improvement."""
    if (
        type(budget) is not int
        or budget < 0
        or priority not in ("key", "exclusive", "delta", "joint")
    ):
        raise ValueError("invalid trial budget or source order")
    log, requests, wires, costs, selected = snapshot
    cover = _cover(log, requests, wires)
    prices = _prices(cover, costs)
    chosen = frozenset(selected)
    if selected != tuple(sorted(chosen)) or not cover.feasible(chosen):
        raise ValueError("expected a feasible sorted selection")

    readers = defaultdict(list)
    base = []
    for i, group in enumerate(cover.targets):
        base.append(len(group & chosen))
        for key in group:
            readers[key].append(i)

    candidates = sorted(cover.sources - chosen)
    scored = visits = 0
    if priority == "joint" and budget > 1 and candidates:
        # Count the extra pass building hits and both checks per candidate.
        # This is a stronger, more expensive baseline than a key sort.
        hits = [group & chosen for group in cover.targets]
        scored = len(candidates)
        visits = (1 + 2 * scored) * len(hits)

        def score(x):
            removable = set(chosen - cover.required)
            for group, hit in zip(cover.targets, hits, strict=True):
                if len(hit) == 1 and x not in group:
                    removable.difference_update(hit)
            violations = sum(
                x not in group and hit <= removable
                for group, hit in zip(cover.targets, hits, strict=True)
            )
            gain = (
                sum(prices[s] for s in removable) - prices[x] if not violations else 0
            )
            return bool(violations), -gain, x

        candidates.sort(key=score)
    elif priority in ("exclusive", "delta"):
        affected = set()
        if priority == "delta":
            if prior is None:
                raise ValueError("missing previous snapshot")
            old = _cover(*prior[:3])
            for group in set(old.targets) ^ set(cover.targets):
                affected.update(group)
            affected.intersection_update(chosen - cover.required)
        focused = [
            n == 1 and not group.isdisjoint(affected)
            for n, group in zip(base, cover.targets, strict=True)
        ]
        candidates.sort(
            key=lambda s: (
                -sum(focused[i] for i in readers[s]),
                -sum(base[i] == 1 for i in readers[s]),
                prices[s],
                s,
            )
        )
    removal = sorted(
        chosen - cover.required, key=lambda s: (prices[s], s), reverse=True
    )
    original = sum(prices[s] for s in chosen), len(chosen), selected
    attempts = checks = 0
    for addition in islice(chain([None], candidates), min(budget, len(candidates) + 1)):
        attempts += 1
        counts = base.copy()
        pick = set(chosen)
        if addition is not None:
            pick.add(addition)
            for i in readers[addition]:
                counts[i] += 1
        for s in removal:
            checks += 1
            if all(counts[i] > 1 for i in readers[s]):
                pick.remove(s)
                for i in readers[s]:
                    counts[i] -= 1
        rank = sum(prices[s] for s in pick), len(pick), tuple(sorted(pick))
        if rank < original:
            ids = [i for i, s in enumerate(sorted(prices)) if s in pick]
            packet = encode([binding(wires, prices, selected), "better", ids])
            if check_rank(packet, *snapshot) != "better":
                raise AssertionError("rejected proposed improvement")
            return Probe(attempts, checks, packet, scored, visits)
    return Probe(attempts, checks, None, scored, visits)
