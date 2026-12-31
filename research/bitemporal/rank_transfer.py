"""Opt-in RP-5 witness transport. No search and no historical acceptance flag."""

import json
from collections.abc import Mapping
from dataclasses import dataclass

from cost_search import Requests, Source, _cover, _prices
from model import Log
from rank_check import binding, check_rank, encode

Snapshot = tuple[
    Log, Requests, tuple[str, ...], Mapping[Source, int], tuple[Source, ...]
]


def transfer(
    payload: bytes, prior: Snapshot, current: Snapshot, *, retry_tree: bool = False
) -> bytes | None:
    """Propose a current certificate, or return None to request cold evaluation.

    Invalid prior witnesses and changed assumptions are misses. Malformed
    current proofs/prices raise as in certify. Independently check the result
    with check_rank against current before using it.
    """
    if check_rank(payload, *prior) != "optimal":
        return None
    log, requests, wires, costs, selected = current
    now = _cover(log, requests, wires)
    prices = _prices(now, costs)
    if (
        selected != prior[4]
        or prices != prior[3]
        or not now.feasible(frozenset(selected))
    ):
        return None
    old = _cover(*prior[:3])
    if old.required != now.required:
        return None

    return _project(payload, old.targets, now.targets, current, prices, retry_tree)


@dataclass(frozen=True, slots=True)
class Prepared:
    """Immutable input to proposal generation. Never evidence of current validity."""

    payload: bytes
    selected: tuple[Source, ...]
    prices: frozenset[tuple[Source, int]]
    required: frozenset[Source]
    targets: tuple[frozenset[Source], ...]


def prepare(payload: bytes, prior: Snapshot) -> Prepared | None:
    """Check once at registration. Retain no mutable price map or prior log."""
    if check_rank(payload, *prior) != "optimal":
        return None
    old = _cover(*prior[:3])
    return Prepared(
        payload, prior[4], frozenset(prior[3].items()), old.required, old.targets
    )


def reuse(prepared: Prepared, current: Snapshot) -> bytes | None:
    """Exact transfer only. Release a packet only after full current verification."""
    log, requests, wires, costs, selected = current
    now = _cover(log, requests, wires)
    prices = _prices(now, costs)
    if (
        selected != prepared.selected
        or prepared.prices != prices.items()
        or prepared.required != now.required
        or not now.feasible(frozenset(selected))
    ):
        return None
    proposed = _project(
        prepared.payload, prepared.targets, now.targets, current, prices, False
    )
    if proposed is None or check_rank(proposed, *current) != "optimal":
        return None
    return proposed


def _project(payload, old_targets, now_targets, current, prices, retry_tree):
    _, _, wires, _, selected = current
    _, kind, tokens = json.loads(payload)
    groups = old_targets
    if kind == "basis":
        # Flatten the prior projection. The new checker does not need the
        # previous packet, log, cutoff or any chain of earlier projections.
        indices, kind, tokens = tokens
        groups = tuple(old_targets[i] for i in indices)
    positions = {}
    for i, group in enumerate(now_targets):
        positions.setdefault(group, i)
    digest = binding(wires, prices, selected)
    if any(g not in positions for g in groups):
        if not retry_tree:
            return None
        # A wider group might still admit the old branch bounds, e.g. if
        # a newly eligible source has enough unused capacity. Never infer this
        # from prices alone. Treat the entire previous trace as untrusted.
        trial = encode([digest, *json.loads(payload)[1:]])
        return trial if check_rank(trial, *current) == "optimal" else None
    if groups == now_targets:
        return encode([digest, kind, tokens])
    return encode([digest, "basis", [[positions[g] for g in groups], kind, tokens]])
