"""RP-5. A display cap applies to verified policy sources, never to the receipt."""

import json
from dataclasses import dataclass, replace
from datetime import date
from hashlib import sha256

from cost_bound import CostInterval, check_cost, dual_weights
from cost_search import Source, search
from fact_receipt import verify
from rank_check import binding, check_rank, encode
from rank_proof import certify


@dataclass(frozen=True)
class Witness:
    context: str
    candidate: tuple[Source, ...]
    weights: tuple[int, ...]
    rank: bytes | None


@dataclass(frozen=True)
class Decision:
    status: str
    bounds: CostInterval
    display: tuple[Source, ...] | None


def _panel(raw, ledger, k, documents):
    # Do not accept a caller-selected subset of days, even when every supplied
    # inner certificate would pass the point verifier by itself.
    if not verify(raw, ledger, k, documents=documents):
        raise ValueError("invalid full window")
    requests, wires = [], []
    for facts, wire, _ in json.loads(raw)[-1]:
        proof = json.loads(wire)
        q = replace(
            ledger.query,
            valid=date.fromisoformat(proof["query"]["valid"]),
            facts=tuple(
                (item["key"], item["value"])
                for item in facts
                if item["value"] is not None
            ),
        )
        requests.append((q, proof["cutoff"]))
        wires.append(wire)
    return ledger.log, tuple(requests), tuple(wires)


def _context(raw, wires, prices, candidate):
    # The inner wire does not bind same-value observation source corrections.
    return sha256(
        encode(
            [
                "window-display-v1",
                sha256(raw).hexdigest(),
                binding(wires, prices, candidate),
            ]
        )
    ).hexdigest()


def propose(raw, ledger, k, prices, *, max_nodes, audit_nodes=0, documents=None):
    return _propose(
        raw, _panel(raw, ledger, k, documents), prices, max_nodes, audit_nodes
    )


def _propose(raw, panel, prices, max_nodes, audit_nodes):
    if type(audit_nodes) is not int or audit_nodes < 0:
        raise ValueError("invalid audit budget")
    prices = dict(prices)
    candidate = search(*panel, prices, max_nodes=max_nodes).sources
    weights = dual_weights(*panel, prices)
    rank = None
    if audit_nodes:
        attempt = certify(*panel, prices, candidate, max_nodes=audit_nodes)
        if check_rank(attempt.payload, *panel, prices, candidate) == "optimal":
            rank = attempt.payload
    return Witness(_context(raw, panel[2], prices, candidate), candidate, weights, rank)


def decide(raw, ledger, k, prices, witness, *, cap, documents=None):
    """Recheck without search. The trusted caller can vary the cap on one witness."""
    return _decide(raw, _panel(raw, ledger, k, documents), prices, witness, cap)


def _check(raw, panel, prices, witness):
    if type(witness) is not Witness:
        raise ValueError("invalid witness")
    prices = dict(prices)
    sources = witness.candidate
    bounds = check_cost(*panel, prices, sources, witness.weights)
    if sources != tuple(sorted(sources)) or witness.context != _context(
        raw, panel[2], prices, sources
    ):
        raise ValueError("mismatched display context")
    if witness.rank is not None:
        if check_rank(witness.rank, *panel, prices, sources) != "optimal":
            raise ValueError("unverified rank")
        bounds = CostInterval(bounds.upper, bounds.upper)
    return bounds


def _decide(raw, panel, prices, witness, cap):
    if type(cap) is not int or cap < 0:
        raise ValueError("invalid display cap")
    bounds = _check(raw, panel, prices, witness)
    if bounds.upper <= cap:
        return Decision("fits", bounds, witness.candidate)
    return Decision("over" if bounds.lower > cap else "unresolved", bounds, None)
