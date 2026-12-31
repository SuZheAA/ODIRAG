"""Cross-check separability on bounded worlds, late clauses and adverse inputs."""

import json
from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest
from component_audit import triangles
from cost_search import search
from incremental import Indexed
from rank_check import binding, check_rank, encode
from rank_proof import certify
from replay import export
from smt_control import fixtures
from source_audit import cases
from test_cost_search import panel, subsets
from triangle_tree import verify_size

ROOT = Path(__file__).parent / "results"


def test_shared_budget_and_fallback():
    data = triangles(12)
    for budget in (0, 1, 35):
        partial = certify(*data, max_nodes=budget, decompose=True)
        assert partial.nodes == budget and partial.payload is None
    done = certify(*data, max_nodes=36, decompose=True)
    assert done.nodes == 36 and check_rank(done.payload, *data) == "optimal"
    assert json.loads(done.payload)[1] == "components"
    assert certify(*data, max_nodes=4096).payload is None
    connected = triangles(4, True)
    full = certify(*connected, max_nodes=4096)
    assert check_rank(full.payload, *connected) == "optimal"
    assert full == certify(*connected, max_nodes=4096, decompose=True)


def test_exact_tree_controls():
    saved = (ROOT / "20261228-triangles.jsonl").read_text().splitlines()
    assert len(saved) == 12
    for i, line in enumerate(saved, 1):
        assert verify_size(i) == json.loads(line)


def test_malformed_or_incomplete_partition():
    args = triangles(3)
    done = certify(*args, max_nodes=9, decompose=True)
    digest, tag, parts = json.loads(done.payload)
    assert tag == "components"
    assert check_rank(encode([digest, tag, parts[::-1]]), *args) == "optimal"
    ids, tree = parts[0]
    for bad in (parts[:-1], parts + [parts[0]], parts[1:] + [None], parts + [[[], []]]):
        assert check_rank(encode([digest, tag, bad]), *args) is None
    for bad in (
        [ids, tree[:-1]],
        [ids, []],
        [ids + [9], tree],
        [[0, 0, 1, 2], tree],
        [[False, 1, 2], tree],
        [ids[::-1], tree],
        [ids[:-1], tree],
        [ids, None],
        [None, tree],
    ):
        assert check_rank(encode([digest, tag, [bad, *parts[1:]]]), *args) is None
    # Rebinding cannot authorize dropping the shared lower-priority rebuttal.
    log, req, wires, costs, selected = args
    missing = tuple(s for s in selected if s[0] != "counter")
    tampered = encode([binding(wires, costs, missing), tag, parts])
    assert check_rank(tampered, log, req, wires, costs, missing) is None


@pytest.mark.parametrize("limit", [0, 256])
def test_late_bridge_and_priority_change_affect_partition_only(limit):
    original, requests, _ = fixtures([["a", "b"], ["c", "d"], ["a", "b"]], False)
    engine = Indexed(tuple(q for q, _ in requests), fanout_limit=limit)
    engine.update(*original.events)
    d = next(e for e in original.events if e.evidence.document_id == "d")
    bridge = replace(d, slot=("p", "d", "2"), claim="2", recorded=2)
    prices = {(s, "1"): 1 for s in ("a", "b", "c", "d", "counter")}
    selected = (("a", "1"), ("c", "1"), ("counter", "1"))
    history = []
    for k in (1, 2, 3):
        if k > 1:
            info = engine.update(
                bridge if k == 2 else replace(bridge, recorded=3, priority=0)
            )
            assert info.rebuilt == (limit == 0)
            assert info.affected == (2,) and info.decisions == ()
        req = tuple((q, k) for q, _ in requests)
        wires = tuple(map(export, engine.proofs))
        assert wires == panel(engine.log, req)[2]
        args = engine.log, req, wires, prices, selected
        packet = certify(*args, max_nodes=64, decompose=True).payload
        assert check_rank(packet, *args) == "optimal"
        assert json.loads(packet)[1] == ("optimal" if k == 2 else "components")
        if k == 2:
            # Same selected keys, costs and number of groups. Only the cut is stale.
            stale = json.loads(history[0][0])
            stale[0] = binding(wires, prices, selected)
            assert check_rank(encode(stale), *args) is None
        history.append((packet, req, wires))
    for k, (packet, req, wires) in enumerate(history, 1):
        assert wires == tuple(export(engine.proof(j, k)) for j in range(3))
        assert check_rank(packet, engine.log, req, wires, prices, selected) == "optimal"


def test_interleaved_keys_all_feasible_choices():
    # Block order and sorted global source order differ. Zero prices exercise
    # cardinality and key ties. Each block has one or two winning obligations.
    for g1, g2 in product((["ac"], ["ac", "ce"]), (["bd"], ["bd", "df"])):
        groups = [*g1, *g2]
        data = fixtures(groups, False)
        keys = sorted({"counter"}.union(*groups))
        valid = [
            s
            for s in subsets(keys)
            if "counter" in s and all(set(s).intersection(g) for g in groups)
        ]
        for costs in (
            dict.fromkeys(keys, 0),
            dict.fromkeys(keys, 1),
            {s: i % 3 for i, s in enumerate(keys)},
        ):
            prices = {(s, "1"): c for s, c in costs.items()}
            best = min(
                (sum(costs[s] for s in pick), len(pick), pick) for pick in valid
            )[2]
            for pick in valid:
                args = (*data, prices, tuple((s, "1") for s in pick))
                result = certify(*args, max_nodes=64, decompose=True)
                assert check_rank(result.payload, *args) == (
                    "optimal" if pick == best else "better"
                )


def test_public_panels_and_unaffected_versions():
    for _, log, queries in cases():
        data = panel(log, tuple((q, k) for k in range(log.head + 1) for q in queries))
        prices = {(e.evidence.document_id, e.version): 1 for e in log.events}
        best = search(*data, prices, max_nodes=4096)
        assert best.proven_optimal
        args = (*data, prices, best.sources)
        result = certify(*args, max_nodes=4096, decompose=True)
        assert check_rank(result.payload, *args) == "optimal"
