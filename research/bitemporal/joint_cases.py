"""Compare exact per-cut, union and joint displays on public and synthetic flows."""

import json
from hashlib import sha256

from deep_history import STOP, Q, prices, stream
from fact_archive_audit import examples
from fact_oracle import point
from fact_public import D
from fact_receipt import packet
from joint_audit import brute
from joint_display import decide, extend, propose
from suffix_retirement import Suffix


def daily(ledger, k):
    # Work from every effective day, without using receipt boundaries.
    sources = set()
    required = set()
    groups = []
    for i in range((ledger.stop - ledger.query.valid).days):
        _, proof = point(ledger, ledger.query.valid + i * D, k)
        winners = []
        for step in proof.steps:
            r = step.rule
            key = (r.evidence.document_id, r.version)
            sources.add(key)
            if step.state != "active" or r.effect != proof.status or r.unless:
                required.add(key)
            if step.state == "active" and r.effect == proof.status:
                winners.append((r.priority, key))
        if winners:
            level = max(p for p, _ in winners)
            groups.append({key for p, key in winners if p == level})
    return sources, required, groups


def measure(name, v, cuts, docs=None):
    ledger = v.ledger
    grants = ((1, ledger.head),)
    prices_now = {}
    required = set()
    groups = []
    packets = []
    separate = 0
    union = set()
    prior = None
    for i, k in enumerate(cuts, 1):
        sources, mandatory, obligations = daily(ledger, k)
        p = dict.fromkeys(sources, 1) if docs is not None else prices(v, k)
        assert p.keys() == sources
        cost, _, selection = brute(p, obligations, mandatory)
        separate += cost
        union.update(selection)
        required.update(mandatory)
        groups.extend(obligations)
        old_prices = prices_now
        prices_now = old_prices | p
        packets.append(packet(v, k, documents=docs))
        args = (tuple(packets), ledger, grants, cuts[:i], prices_now)
        verdict = (
            None if prior is None else extend(*args, old_prices, prior, documents=docs)
        )
        reused = verdict is not None
        if not reused:
            verdict = propose(*args, max_nodes=512, audit_nodes=512, documents=docs)
        exact, _, chosen = brute(prices_now, groups, required)
        assert verdict.rank and verdict.candidate == chosen
        assert decide(*args, verdict, cap=exact, documents=docs).display == chosen
        assert decide(*args, verdict, cap=exact - 1, documents=docs).status == "over"
        prior = verdict
        yield {
            "case": name,
            "cut": k,
            "separate": separate,
            "union": sum(prices_now[s] for s in union),
            "joint": exact,
            "mandatory": len(required),
            "selected": len(chosen),
            "transferred": reused,
            "receipt": sha256(packets[-1]).hexdigest(),
        }


def records():
    for name, v, docs in examples():
        if name != "synthetic":
            yield from measure(name, v, tuple(range(1, v.ledger.head + 1)), docs)
    for name in ("whole", "islands"):
        v = Suffix(Q, STOP, capacity=64)
        for row in stream(name, 192):
            v.update(*row)
        yield from measure(name, v, (17, 249, 250, 251, 385))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for row in records():
        print(json.dumps(row, sort_keys=True, separators=(",", ":")), flush=True)
