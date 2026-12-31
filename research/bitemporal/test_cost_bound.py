"""Independent small-world objective checks and untrusted witness mutations."""

import json
from itertools import product
from pathlib import Path

import pytest
from cost_bound import CostInterval, check_cost, dual_weights
from policy_pilot import pilot, queries
from reference import batch
from replay import export
from smt_control import fixtures
from test_cost_search import A, B, C, alternatives, subsets


def test_shared_source_cannot_pay_twice_and_gap_can_be_strict():
    triangle = alternatives(("ab", "bc", "ac"))
    costs = {A: 1, B: 1, C: 1}
    weights = dual_weights(*triangle, costs)
    assert weights == (1, 0, 0)
    assert check_cost(*triangle, costs, (A, B), weights) == CostInterval(1, 2)
    with pytest.raises(ValueError, match="capacity"):
        check_cost(*triangle, costs, (A, B), (1, 1, 0))
    # Feasible but different witness. Must not require the generator's own output.
    assert check_cost(*triangle, costs, (A, B), (0, 0, 1)) == CostInterval(1, 2)


def test_untrusted_weights_sources_and_wires():
    data = alternatives(("ab", "ac"))
    prices = {A: 5, B: 3, C: 3}
    weights = dual_weights(*data, prices)
    assert check_cost(*data, prices, (B, C), weights) == CostInterval(5, 6)
    for bad in ((True, 0), (1, -1), (0,), (1, 2.0), [3, 2], (3, 3)):
        with pytest.raises(ValueError):
            check_cost(*data, prices, (A,), bad)
    for sources in ((B,), (A, A), (("a", "2"),), (["a", "1"],)):
        with pytest.raises(ValueError):
            check_cost(*data, prices, sources, weights)
    log, req, wires = data
    with pytest.raises(ValueError, match="unverified"):
        check_cost(log, req, wires[::-1], prices, (A,), weights)
    with pytest.raises(ValueError):
        check_cost(*data, {A: True, B: 3, C: 3}, (A,), weights)


def test_mandatory_cost_for_unknown_and_counter_source():
    data = fixtures([["a", "b"], ["b", "c"]], True)
    counter = ("counter", "1")
    prices = {A: 2, B: 3, C: 4, counter: 5}
    assert dual_weights(*data, prices) == (0,)
    assert check_cost(*data, prices, (A, B, counter), (0,)) == CostInterval(10, 10)
    with pytest.raises(ValueError, match="mandatory"):
        check_cost(*data, prices, (A, B, counter), (1,))
    with pytest.raises(ValueError, match="infeasible"):
        check_cost(*data, prices, (A, B), (0,))


def test_public_versions_and_repeated_request_do_not_double_charge():
    log, q = pilot(), queries()[5]
    requests = ((q, 2), (q, 2), (q, 3))
    wires = tuple(export(batch(log, query, k)) for query, k in requests)
    sources = tuple((e.evidence.document_id, e.version) for e in log.events[1:])
    costs = dict.fromkeys(sources, 3)
    data = log, requests, wires, costs
    weights = dual_weights(*data)
    assert weights == (3, 0, 3)
    assert check_cost(*data, sources, weights) == CostInterval(6, 6)
    with pytest.raises(ValueError, match="capacity"):
        check_cost(*data, sources, (3, 3, 3))
    with pytest.raises(ValueError, match="infeasible"):
        check_cost(*data, sources[1:], weights)


def test_bounds_against_direct_powersets():
    costs = dict(zip("abc", (4, 2, 0), strict=True))
    for groups in product(list(subsets("abc"))[1:], repeat=3):
        domain = sorted(set().union(*groups))
        prices = {(s, "1"): costs[s] for s in domain}
        data = alternatives(groups)
        optimum, selected = min(
            (sum(costs[s] for s in pick), tuple((s, "1") for s in pick))
            for pick in subsets(domain)
            if all(set(pick).intersection(g) for g in groups)
        )
        weights = dual_weights(*data, prices)
        interval = check_cost(*data, prices, selected, weights)
        assert 0 <= interval.lower <= optimum == interval.upper


def replay_bounds():
    path = Path(__file__).parent / "results" / "20261226-smt.jsonl"
    with path.open() as f:
        header = json.loads(next(f))
        for row in map(json.loads, f):
            data = fixtures(row["groups"], row["case"][2])
            prices = {(s, "1"): c for s, c in row["prices"].items()}
            weights = dual_weights(*data, prices)
            optimum, expected = row["optimum"]
            for limit, run in zip(header["budgets"], row["budgets"], strict=True):
                selected = tuple((s, "1") for s in run["selected"])
                result = check_cost(*data, prices, selected, weights)
                assert result.lower <= optimum <= result.upper == run["cost"]
                yield {
                    "case": row["case"],
                    "limit": limit,
                    "weights": weights,
                    "lower": result.lower,
                    "upper": result.upper,
                    "exact_cost": optimum,
                    "exact_choice": run["selected"] == expected,
                    "search_proved": run["proven"],
                }


def test_smt_bounds():
    path = Path(__file__).parent / "results" / "20261226-cost-bounds.jsonl"
    rows = list(replay_bounds())
    assert len(rows) == 48 * 4
    assert path.read_text() == "".join(json.dumps(item) + "\n" for item in rows)
    tie = next(
        item
        for item in rows
        if item["case"] == [9803, 8, False, True] and item["limit"] == 32
    )
    assert tie["upper"] == tie["lower"] == 4
    assert not tie["exact_choice"] and not tie["search_proved"]


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("enable assertions")
    for record in replay_bounds():
        print(json.dumps(record))
