"""Bound the size of canonical UTF-8 history frames, excluding placement witnesses."""

import json
from dataclasses import asdict

from checkpoint_plan import optimize
from replay import export


def _dump(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=False, default=str, separators=(",", ":")
    ).encode()


def package(query, head, proofs, budget, *, by_bytes):
    """One complete proof per changed row in tick order. Verify before accepting."""
    if type(head) is not int or head < 0 or type(by_bytes) is not bool:
        raise ValueError("invalid history header")
    widths, options = [], []
    prior = 0
    for proof in proofs:
        if (
            proof.query != query
            or type(proof.cutoff) is not int
            or not prior < proof.cutoff <= head
        ):
            raise ValueError("unexpected proof scope or time")
        prior = proof.cutoff
        body = json.loads(export(proof))
        steps = body["steps"]
        delta = [s for s in steps if s["rule"]["recorded"] == proof.cutoff]
        if not delta:
            raise ValueError("unchanged row")
        widths.append((len(steps), len(delta)))
        options.append(
            tuple(
                _dump([proof.cutoff, proof.status, flag, payload])
                for flag, payload in ((1, steps), (0, delta))
            )
        )
    costs = tuple((len(a), len(b)) for a, b in options) if by_bytes else None
    plan = optimize(widths, budget, costs=costs)
    full = set(plan.full)
    header = _dump(["rp5-row-v1", asdict(query), head, budget])
    lines = [pair[0 if i in full else 1] for i, pair in enumerate(options)]
    return b"\n".join([header, *lines]) + b"\n", plan
