"""Rank witness mutations and direct incidence oracles. Development only."""

import json
from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest
from cost_search import search
from incremental import Indexed
from model import Log
from rank_check import binding, check_rank, encode
from rank_proof import certify
from replay import export
from smt_control import fixtures
from source_audit import cases
from test_cost_search import A, B, C, alternatives, panel, subsets
from test_reference import Q, event


def test_partition_replay_and_invalid_leaf_mutations():
    data = alternatives(("ab", "bc", "ac"))
    args = (*data, {A: 1, B: 1, C: 1}, (A, B))
    complete = certify(*args, max_nodes=15)
    assert complete.nodes == 3
    for n in range(complete.nodes):
        stopped = certify(*args, max_nodes=n)
        assert stopped.nodes == n and stopped.payload is None
        assert check_rank(stopped.payload, *args) is None
    assert check_rank(complete.payload, *args) == "optimal"
    digest, kind, trace = json.loads(complete.payload)
    split, left, right = trace
    for bad in (
        trace[:-1],
        trace + [left],
        [left],
        [None],
        [True, left, right],
        [-1, left, right],
        [split, split, left, right, right],
        [split, None, right],
        [split, [0, 0, 0], right],
        [split, [1, 38, 0], right],
        [split, [0, 39, 0], right],
        [split, [0, 38.0, 0], right],
        [split, [True, 38, 0], right],
        [split, [0, 38], right],
        [split, [0, 38, -1], right],
        [split, left, [39, 0, 39]],
        [split, left, [38, 0, 35]],
        [split, left, [0, 40, 40]],
    ):
        assert check_rank(encode([digest, kind, bad]), *args) is None
    # Different valid weights on the same partition.
    assert (
        check_rank(encode([digest, kind, [0, [0, 38, 0], [38, 0, 38]]]), *args)
        == "optimal"
    )
    for bad in (
        b"",
        b"null",
        b"{}",
        complete.payload + b" ",
        b"\xff",
        complete.payload.decode(),
        encode([digest, "better", [0, 1]]),
    ):
        assert check_rank(bad, *args) is None


def test_strict_improvement_and_context_binding():
    log, req, wires = alternatives(("ab", "ac"))
    prices = {A: 5, B: 3, C: 3}
    args = (log, req, wires, prices, (B, C))
    proof = certify(*args, max_nodes=15).payload
    assert check_rank(proof, *args) == "better"
    digest, kind, ids = json.loads(proof)
    assert ids == [0]
    for bad in ([False], [0, 0], [1], [1, 2], [-1], [0, 3], [2, 1], []):
        assert check_rank(encode([digest, kind, bad]), *args) is None
    assert check_rank(proof, log, req, wires, {**prices, A: 4}, (B, C)) is None
    assert check_rank(proof, log, req[::-1], wires[::-1], prices, (B, C)) is None
    assert check_rank(proof, log, req, wires, prices, (A, B, C)) is None
    # Even a recomputed binding cannot rescue incomplete proofs or a worse set.
    for supplied, cost in (
        (wires[::-1], prices),
        (wires[:1], prices),
        (wires, {**prices, A: 7}),
    ):
        payload = encode([binding(supplied, cost, (B, C)), kind, ids])
        assert check_rank(payload, log, req, supplied, cost, (B, C)) is None
    for invalid in (True, 1.5, -1):
        with pytest.raises(ValueError):
            certify(*args, max_nodes=invalid)


def test_checker_enforces_adverse_conditional_and_unresolved_sources():
    query = replace(Q, facts=(("permit", False),))
    data = panel(
        Log().append(
            replace(event("a"), priority=2),
            event("low"),
            event("counter", effect="oppose"),
            event("blocked", requires=("permit",)),
            event("conditional", unless=("permit",)),
            event("pending", requires=("unseen",)),
            event("gone", effect="withdraw"),
        ),
        ((query, 1),),
    )
    for inputs in (
        data,
        panel(Log((event("a"), event("b", effect="oppose"))), ((Q, 1),)),
        panel(Log((event("a"), event("b"))), ((replace(Q, complete=False), 1),)),
        panel(Log(), ((Q, 0),)),
    ):
        prices = {(e.evidence.document_id, e.version): 0 for e in inputs[0].events}
        chosen = tuple(sorted(s for s in prices if s[0] != "low"))
        proof = certify(*inputs, prices, chosen, max_nodes=16).payload
        assert check_rank(proof, *inputs, prices, chosen) == "optimal"
        for s in chosen:
            smaller = tuple(x for x in chosen if x != s)
            # Adversarial rebinding, not just corruption of the digest.
            forged = encode(
                [binding(inputs[2], prices, smaller), *json.loads(proof)[1:]]
            )
            assert check_rank(forged, *inputs, prices, smaller) is None


def test_every_feasible_display_in_bounded_worlds():
    counts = {"optimal": 0, "better": 0}
    for groups in product(list(subsets("abc"))[1:], repeat=3):
        data = alternatives(groups)
        domain = sorted(set().union(*groups))
        feasible = [
            pick
            for pick in subsets(domain)
            if all(set(pick).intersection(g) for g in groups)
        ]
        for values in ((1, 1, 1), (4, 2, 0)):
            costs = dict(zip("abc", values, strict=True))
            prices = {(s, "1"): costs[s] for s in domain}
            best = min(
                (sum(costs[s] for s in pick), len(pick), pick) for pick in feasible
            )[2]
            for pick in feasible:
                args = (*data, prices, tuple((s, "1") for s in pick))
                answer = certify(*args, max_nodes=15)
                status = check_rank(answer.payload, *args)
                assert status == ("optimal" if pick == best else "better")
                counts[status] += 1
    assert counts == {"optimal": 686, "better": 1428}


def test_frozen_candidates_against_earlier_smt_and_powerset_archive():
    folder = Path(__file__).parent / "results"
    archive = (folder / "20261226-smt.jsonl").read_text().splitlines()[1:]
    saved = (folder / "20261227-rank.jsonl").read_text().splitlines()

    assert len(saved) == 4 * len(archive) == 192
    records = iter(map(json.loads, saved))
    for row in map(json.loads, archive):
        data = fixtures(row["groups"], row["case"][2])
        prices = {(s, "1"): price for s, price in row["prices"].items()}
        for pick in row["budgets"]:
            record = next(records)
            assert (record["case"], record["search_limit"], record["candidate"]) == (
                row["case"],
                pick["limit"],
                pick["selected"],
            )
            selected = tuple((s, "1") for s in pick["selected"])
            args = (*data, prices, selected)
            payload = record["witness"].encode()
            expected = "optimal" if pick["selected"] == row["optimum"][1] else "better"
            assert check_rank(payload, *args) == expected
            result = certify(*args, max_nodes=4096)
            assert result.payload == payload
            assert record["search_proved"] == pick["proven"]
            assert [check[0] for check in record["checks"]] == [0, 4, 32, 4096]
            for cap, n, status, size in record["checks"]:
                assert n == min(result.nodes, cap)
                assert (status, size) == (
                    (expected, len(payload)) if result.nodes <= cap else ("open", 0)
                )


@pytest.mark.parametrize("name,log,queries", list(cases()))
def test_public_versions_across_cutoffs(name, log, queries):
    requests = tuple((q, k) for k in range(log.head + 1) for q in queries)
    data = panel(log, requests)
    prices = {(e.evidence.document_id, e.version): 1 for e in log.events}
    chosen = search(*data, prices, max_nodes=4096)
    assert chosen.proven_optimal
    args = (*data, prices, chosen.sources)
    proof = certify(*args, max_nodes=4096).payload
    assert check_rank(proof, *args) == "optimal"
    assert (
        check_rank(proof, log, requests[:-1], data[2][:-1], prices, chosen.sources)
        is None
    )


@pytest.mark.parametrize("limit", [0, 64])
def test_new_alternative_breaks_optimality_without_decision_or_price_change(limit):
    # Synthetic late admission of another clause from an already priced file.
    index = Indexed((Q,), fanout_limit=limit)
    a = replace(event("a"), priority=2)
    b = event("b")
    index.update(a, b)
    old_wire = export(index.proof(0))
    prices = {A: 5, B: 3}
    earlier = index.log, ((Q, 1),), (old_wire,), prices, (A,)
    prior = certify(*earlier, max_nodes=16).payload
    assert check_rank(prior, *earlier) == "optimal"
    update = index.update(replace(b, slot=("p", "second", "b"), recorded=2, priority=2))
    assert update.rebuilt == (limit == 0)
    assert update.affected == (0,) and update.decisions == ()
    log = index.log
    current = (export(index.proof(0)),)
    assert current == panel(log, ((Q, 2),))[2]
    now = log, ((Q, 2),), current, prices, (A,)
    assert check_rank(prior, *now) is None
    forged = encode([binding(current, prices, (A,)), *json.loads(prior)[1:]])
    assert check_rank(forged, *now) is None
    counter = certify(*now, max_nodes=16).payload
    assert check_rank(counter, *now) == "better"
    assert json.loads(counter)[2] == [1]
    assert export(index.proof(0, 1)) == old_wire
    assert check_rank(prior, log, *earlier[1:]) == "optimal"
