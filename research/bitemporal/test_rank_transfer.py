"""Controls for reusing lower bounds while rechecking the whole current panel."""

import json
from collections import Counter
from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest
from cost_search import search
from model import Log
from rank_check import binding, check_rank, encode
from rank_proof import certify
from rank_transfer import transfer
from source_audit import cases
from test_cost_search import A, B, C, alternatives, panel, subsets
from test_reference import Q, event
from transfer_audit import stream, trial


def test_bridge_replay_and_counterexample():
    rows = (
        (Path(__file__).parent / "results" / "20261228-transfer.jsonl")
        .read_text()
        .splitlines()
    )
    assert len(rows) == 11
    for k in (2, 6, 8, 12):
        assert trial(k) == json.loads(rows[k - 2])


def test_pure_reordering_duplicate_and_flattened_transfer():
    prices = {A: 2, B: 3, C: 4}
    first = (*alternatives(["ab", "ac", "ac"]), prices, (A,))
    original = certify(*first, max_nodes=64).payload
    assert check_rank(original, *first) == "optimal"
    prior, payload = first, original
    for groups in (
        ["ac", "a", "ab"],
        ["ab", "ac", "abc", "ac"],
        ["ac", "ab"],
        ["ab", "ac", "ac"],
    ):
        current = (*alternatives(groups), prices, (A,))
        payload = transfer(payload, prior, current)
        assert check_rank(payload, *current) == "optimal"
        if current != first:
            _, tag, (indices, mode, _) = json.loads(payload)
            assert tag == "basis" and mode == "optimal" and indices[1] == indices[2]
        prior = current
    assert payload == original


def test_recheck_candidate_against_every_current_row():
    prices = {A: 0, B: 5}
    first = (*alternatives(["ab"]), prices, (A,))
    now = (*alternatives(["ab", "b"]), prices, (A,))
    packet = certify(*first, max_nodes=64).payload
    assert transfer(packet, first, now) is None
    # The first obligation is a valid lower bound. A misses the new one.
    forged = encode([binding(*now[2:]), "basis", [[0], *json.loads(packet)[1:]]])
    assert check_rank(forged, *now) is None
    # Attempt to hide adverse evidence behind the projection, with valid wires.
    log = Log((replace(event("a"), priority=1), event("b", effect="oppose")))
    adverse = (*panel(log, ((Q, 1),)), prices, (A,))
    assert transfer(packet, first, adverse) is None
    assert (
        check_rank(
            encode([binding(*adverse[2:]), "basis", [[0], *json.loads(packet)[1:]]]),
            *adverse
        )
        is None
    )
    # A price change or replacing a witness with a refutation invalidates reuse.
    assert transfer(packet, first, (*first[:3], {A: 7, B: 5}, (A,))) is None
    worse = (*first[:4], (B,))
    refuted = certify(*worse, max_nodes=64).payload
    assert check_rank(refuted, *worse) == "better"
    assert transfer(refuted, worse, worse) is None


def test_malformed_indices_and_corrupt_omitted_row():
    early, now, _ = stream(2, 4096)
    old = certify(*early, max_nodes=64, decompose=True).payload
    assert transfer(old + b" ", early, now) is None
    good = transfer(old, early, now)
    digest, tag, (indices, kind, trees) = json.loads(good)
    for bad in (
        [-1],
        [0.0],
        [True],
        None,
        indices[:-1],
        [True, *indices[1:]],
        [*indices[:-1], 7],
    ):
        assert check_rank(encode([digest, tag, [bad, kind, trees]]), *now) is None
    for bad_tag in ("better", "basis", "other"):
        assert (
            check_rank(encode([digest, tag, [indices, bad_tag, trees]]), *now) is None
        )
    wires = now[2][:-1] + (now[2][-1] + " ",)
    malformed = (*now[:2], wires, *now[3:])
    forged = encode([binding(*malformed[2:]), tag, [indices, kind, trees]])
    assert check_rank(forged, *malformed) is None
    with pytest.raises(ValueError, match="unverified"):
        transfer(old, early, malformed)


def bounded():
    # Direct matrix powersets. Both domains contain all three priced keys.
    groups = list(subsets("abc"))[1:]
    for x, y in product(groups, repeat=2):
        if len(set(x + y)) < 3:
            continue
        for vector in ((1, 1, 1), (4, 2, 0)):
            price = dict(zip("abc", vector, strict=True))
            costs = {(s, "1"): v for s, v in price.items()}

            def best(rows, price):
                return min(
                    (
                        sum(price[s] for s in pick),
                        len(pick),
                        tuple((s, "1") for s in pick),
                    )
                    for pick in subsets("abc")
                    if all(set(pick).intersection(g) for g in rows)
                )[2]

            chosen = best((x, y), price)
            prior = (*alternatives((x, y)), costs, chosen)
            packet = certify(*prior, max_nodes=64, decompose=True).payload
            for z in groups:
                for action, rows in (
                    ("append", (x, y, z)),
                    ("expand", (tuple(sorted(set(x + z))), y)),
                ):
                    now = (*alternatives(rows), costs, chosen)
                    witness = transfer(packet, prior, now)
                    optimal = best(rows, price) == chosen
                    rebound = encode([binding(*now[2:]), *json.loads(packet)[1:]])
                    direct = rebound if check_rank(rebound, *now) == "optimal" else None
                    combined = witness or transfer(packet, prior, now, retry_tree=True)
                    for mode, result in (
                        ("exact", witness),
                        ("replay", direct),
                        ("combined", combined),
                    ):
                        if result is not None:
                            assert check_rank(result, *now) == "optimal" and optimal
                            state = "reused"
                        elif optimal:
                            state = "missed"
                        else:
                            state = "invalidated"
                        yield mode, action, state


def test_bounded():
    table = Counter(bounded())
    for mode, append_hits, expand_hits in (
        ("exact", 228, 182),
        ("replay", 0, 238),
        ("combined", 228, 238),
    ):
        for action, hits, invalid in (
            ("append", append_hits, 122),
            ("expand", expand_hits, 108),
        ):
            assert table[mode, action, "reused"] == hits
            assert table[mode, action, "invalidated"] == invalid
            assert table[mode, action, "missed"] == 350 - invalid - hits


@pytest.mark.parametrize("first,second", [("b", "ac"), ("c", "ab")])
def test_new_shared_key_can_force_recomputation_even_when_selection_survives(
    first, second
):
    costs = {A: 4, B: 2, C: 0}
    prior = (*alternatives((first, second)), costs, (B, C))
    current = (*alternatives(("a" + first, second)), costs, (B, C))
    old = certify(*prior, max_nodes=64, decompose=True).payload
    assert json.loads(old)[1] == "components"
    assert transfer(old, prior, current, retry_tree=True) is None
    cold = certify(*current, max_nodes=1, decompose=True)
    assert cold.nodes == 1 and check_rank(cold.payload, *current) == "optimal"


def test_public_versioned_panels():
    for _, log, queries in cases():
        req = tuple((q, k) for k in range(log.head + 1) for q in queries)
        prices = {(e.evidence.document_id, e.version): 1 for e in log.events}
        data = panel(log, req)
        best = search(*data, prices, max_nodes=4096)
        assert best.proven_optimal
        old = (*data, prices, best.sources)
        prior = certify(*old, max_nodes=4096, decompose=True).payload
        more = (*panel(log, req[::-1] + req), prices, best.sources)
        assert check_rank(prior, *more) is None
        assert check_rank(transfer(prior, old, more), *more) == "optimal"
