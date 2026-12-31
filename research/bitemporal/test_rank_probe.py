"""Independent feasibility and strict improvement checks for local exchanges."""

import json
from itertools import product
from pathlib import Path

import delta_probe
import pytest
from rank_check import check_rank
from rank_probe import probe
from rank_proof import certify
from smt_control import fixtures
from test_cost_search import A, B, C, alternatives, subsets

ORDERS = ("key", "exclusive", "delta", "joint")
ROOT = Path(__file__).parent / "results"


def test_no_single_addition_can_replace_a_shared_expensive_source():
    data = (*alternatives(("ab", "ac")), {A: 9, B: 3, C: 3}, (A,))
    for method in ORDERS:
        trial = probe(data, budget=16, priority=method, prior=data)
        assert trial.attempts == 3 and trial.packet is None
    exact = certify(*data, max_nodes=15)
    assert check_rank(exact.payload, *data) == "better"


def test_rebuttal_retained_and_invalid_input_rejected():
    data = fixtures(["ab", "ac"], False)
    counter = ("counter", "1")
    prices = {A: 5, B: 3, C: 3, counter: 90}
    args = (*data, prices, (B, C, counter))
    for method in ORDERS:
        assert probe(args, budget=0, priority=method, prior=args).attempts == 0
        result = probe(args, budget=2, priority=method, prior=args)
        assert result.attempts == 2 and result.deletion_checks == 4
        assert check_rank(result.packet, *args) == "better"
        assert json.loads(result.packet)[2] == [0, 3]
    with pytest.raises(ValueError):
        probe((*data, prices, (B, C)), budget=16, priority="key")
    with pytest.raises(ValueError):
        probe(args, budget=2, priority="delta")
    for cap in (-1, True, 3.0):
        with pytest.raises(ValueError):
            probe(args, budget=cap, priority="joint")
    bad = (*data[:2], (data[2][0] + " ", data[2][1]), prices, args[-1])
    with pytest.raises(ValueError):
        probe(bad, budget=16, priority="exclusive")
    with pytest.raises(ValueError):
        probe(args, budget=16, priority="delta", prior=bad)


def test_probe_results_against_powersets():
    rows = list(subsets("abc"))[1:]
    checked = 0
    for groups in product(rows, repeat=2):
        data = alternatives(groups)
        keys = sorted(set().union(*groups))
        covers = [
            p for p in subsets(keys) if all(set(p).intersection(g) for g in groups)
        ]
        for amounts in ((0, 0, 0), (4, 2, 0)):
            price = dict(zip("abc", amounts, strict=True))
            prices = {(s, "1"): price[s] for s in keys}
            ranks = {p: (sum(price[s] for s in p), len(p), p) for p in covers}
            for chosen in covers:
                args = (*data, prices, tuple((s, "1") for s in chosen))
                for method in ORDERS:
                    result = probe(args, budget=4, priority=method, prior=args)
                    checked += 1
                    assert result.attempts <= 1 + len(keys) - len(chosen)
                    if result.packet is not None:
                        better = tuple(keys[i] for i in json.loads(result.packet)[2])
                        assert ranks[better] < ranks[chosen]
                        assert check_rank(result.packet, *args) == "better"
    assert checked == 1256


def test_delta_negative_controls():
    saved = (ROOT / "20261228-delta.jsonl").read_text().splitlines()
    assert len(saved) == 24
    for row, line in zip(delta_probe.records(), saved, strict=True):
        assert row == json.loads(line)
        assert (row["delta"] is not None) == (not row["many"] or row["target"] == 0)
    for many, i, _, snapshot in delta_probe.cases():
        if i not in (0, 11):
            continue
        result = probe(snapshot, budget=2, priority="joint")
        assert result.joint_candidates == 12
        assert result.joint_group_visits == 1175
        assert check_rank(result.packet, *snapshot) == "better"
