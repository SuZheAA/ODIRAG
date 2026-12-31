"""Bitemporal bridge and invalidation controls on the existing triangle fixtures."""

import json
from dataclasses import replace
from hashlib import sha256

from component_audit import triangles
from incremental import Indexed
from rank_check import binding, check_rank, encode
from rank_proof import certify
from rank_transfer import transfer
from reference import batch
from replay import export


def stream(k, fanout_limit):
    log, requests, _, prices, selected = triangles(k, True)
    queries = tuple(q for q, _ in requests)
    panel = Indexed(queries, fanout_limit=fanout_limit)
    first = tuple(e for e in log.events if int(e.claim) < 3 * k)
    second = tuple(replace(e, recorded=2) for e in log.events if int(e.claim) >= 3 * k)
    other = next(e for e in first if e.evidence.document_id == "01a")
    third = (replace(other, claim="0", slot=("p", "01a", "0"), recorded=3),)
    reports = [panel.update(*events) for events in (first, second, third)]
    if any(report.rebuilt != (fanout_limit == 0) for report in reports):
        raise AssertionError("unexpected routing")
    if reports[2].affected != (0,) or reports[2].decisions:
        raise AssertionError("expected proof-only replacement")
    snapshots = []
    for tick in (1, 2, 3):
        req = tuple((q, tick) for q in queries)
        wires = tuple(export(panel.proof(i, tick)) for i in range(len(queries)))
        if wires != tuple(export(batch(panel.log, q, tick)) for q in queries):
            raise AssertionError(("history", k, tick))
        snapshots.append((panel.log, req, wires, prices, selected))
    return snapshots


def trial(k):
    prior, current, changed = stream(k, 4096)
    if [prior, current, changed] != stream(k, 0):
        raise AssertionError("rebuild mismatch")
    first = certify(*prior, max_nodes=4096, decompose=True)
    if check_rank(first.payload, *prior) != "optimal":
        raise AssertionError("missing initial proof")
    cold = certify(*current, max_nodes=4096, decompose=True)
    if cold.payload is not None and check_rank(cold.payload, *current) != "optimal":
        raise AssertionError("invalid cold result")
    stale = json.loads(first.payload)
    stale[0] = binding(*current[2:])
    if check_rank(encode(stale), *current) is not None:
        raise AssertionError("stale partition accepted")
    fresh = transfer(first.payload, prior, current)
    if check_rank(fresh, *current) != "optimal":
        raise AssertionError("transfer failed")
    indices, tag, trees = json.loads(fresh)[2]
    if [tag, trees] != stale[1:]:
        raise AssertionError("unexpected tree modification")
    if any(
        transfer(fresh, current, changed, retry_tree=flag) is not None
        for flag in (False, True)
    ):
        raise AssertionError("missed cheaper alternative")
    # In group 0, the new 01a covers ab and 00c covers bc and ac.
    # All other groups and the bridge to 01a remain covered.
    domain = sorted(changed[3])
    better = (set(changed[4]) - {("00a", "1"), ("00b", "1")}) | {("00c", "1")}
    ids = [i for i, s in enumerate(domain) if s in better]
    refutation = encode([binding(*changed[2:]), "better", ids])
    if check_rank(refutation, *changed) != "better":
        raise AssertionError("invalid refutation")
    # New inputs cannot silently inherit an older bound by changing its digest.
    forged = json.loads(fresh)
    forged[0] = binding(*changed[2:])
    if check_rank(encode(forged), *changed) is not None:
        raise AssertionError("accepted cross-group substitution")
    return {
        "k": k,
        "initial_nodes": first.nodes,
        "cold_nodes": cold.nodes,
        "cold_status": "optimal" if cold.payload else "open",
        "cold_bytes": len(cold.payload or b""),
        "basis_groups": len(indices),
        "replayed_nodes": sum(len(tree) for _, tree in trees),
        "basis_bytes": len(fresh),
        "sha256": sha256(fresh).hexdigest(),
        "candidate_cost": len(changed[4]),
        "better_cost": len(better),
    }


if __name__ == "__main__":
    for size in range(2, 13):
        print(json.dumps(trial(size), sort_keys=True))
