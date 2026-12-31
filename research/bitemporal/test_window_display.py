"""Fail closed on underfunded, stale, or incomplete window witnesses."""

import json
from dataclasses import replace

import pytest

import window_display as display
from deep_history import DAYS, KEYS, STOP, Q, prices, rule, stream
from fact_archive_audit import examples
from fact_public import obs
from fact_receipt import packet
from literal_audit import DAY, D
from suffix_retirement import Suffix
from window_display import decide, propose


def fixture():
    v = Suffix(Q, STOP, capacity=64)
    for row in stream("islands", 12):
        v.update(*row)
    k = v.ledger.head
    p = prices(v, k)
    optimum = 3 + sum(c for (name, _), c in p.items() if name == "veto")
    return (packet(v, k), v.ledger, k, p), optimum


def test_exact_boundary_and_inconclusive_search(monkeypatch):
    args, limit = fixture()
    rough = propose(*args, max_nodes=0)
    solved = propose(*args, max_nodes=64)
    monkeypatch.setattr(
        display, "search", lambda *a, **k: pytest.fail("reran optimizer")
    )
    for candidate in (rough, solved):
        answer = decide(*args, candidate, cap=limit - 1)
        assert answer.status == "over" and answer.display is None
    answer = decide(*args, rough, cap=limit)
    assert answer.status == "unresolved" and answer.display is None
    assert decide(*args, rough, cap=limit + 1).display == rough.candidate
    answer = decide(*args, solved, cap=limit)
    assert (
        answer.status == "fits" and answer.bounds.lower == answer.bounds.upper == limit
    )
    assert set(answer.display) == {x for x in args[-1] if x[0] in ("veto", "shared")}


def test_omissions_and_price_change():
    args, limit = fixture()
    w = propose(*args, max_nodes=64)
    for s in w.candidate:
        if s[0] == "veto":
            with pytest.raises(ValueError, match="infeasible"):
                decide(
                    *args,
                    replace(w, candidate=tuple(x for x in w.candidate if x != s)),
                    cap=limit
                )
    with pytest.raises(ValueError):
        decide(*args, replace(w, weights=(10000,) * len(w.weights)), cap=limit)
    # A change in an unselected source price also invalidates the context.
    changed = {**args[-1], ("left", "1"): 10}
    with pytest.raises(ValueError, match="context"):
        decide(*args[:3], changed, w, cap=limit)
    for invalid in (True, -1, 1.0):
        with pytest.raises(ValueError):
            decide(*args, w, cap=invalid)
    damaged = json.loads(args[0])
    del damaged[-1][1]
    raw = json.dumps(
        damaged, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode()
    with pytest.raises(ValueError, match="window"):
        propose(raw, *args[1:], max_nodes=64)


def test_same_policy_wire_different_observation_receipt():
    def world(source):
        view = Suffix(Q, STOP, capacity=64)
        for row in stream("whole", 1):
            view.update(*row)
        view.update(obs(Q, 4, KEYS[0], 0, DAYS, False, source))
        return packet(view, 4), view.ledger, 4, prices(view, 4)

    a = world("original")
    b = world("corrected")
    assert [x[1] for x in json.loads(a[0])[-1]] == [x[1] for x in json.loads(b[0])[-1]]
    witness = propose(*a, max_nodes=8)
    with pytest.raises(ValueError, match="context"):
        decide(*b, witness, cap=50)


def test_triangle_needs_rank_to_prove_cap_impossible():
    # AB, BC, AC. Three unit costs. The first greedy dual only proves one.
    v = Suffix(Q, DAY + 3 * D, capacity=32)
    a = rule("a", 1, "support", 0, 1)
    v.update(
        a,
        rule("b", 1, "support", 0, 2),
        rule("c", 1, "support", 1, 3),
        replace(
            a, slot=("p", "a-second", "clause"), start=DAY + 2 * D, end=DAY + 3 * D
        ),
    )
    args = (packet(v, 1), v.ledger, 1, {(s, "1"): 1 for s in "abc"})
    plain = propose(*args, max_nodes=64)
    assert decide(*args, plain, cap=1).status == "unresolved"
    full = propose(*args, max_nodes=64, audit_nodes=64)
    assert full.rank and decide(*args, full, cap=1).status == "over"
    assert decide(*args, full, cap=2).status == "fits"
    with pytest.raises(ValueError, match="rank"):
        decide(*args, replace(full, rank=full.rank[:-1]), cap=1)


def test_public_xml_versions_and_unknowns():
    for name, view, docs in examples():
        if name == "synthetic":
            continue
        k = view.ledger.head
        p = {
            (s.rule.evidence.document_id, s.rule.version): 1
            for cell in view.cells(k)
            for s in cell.steps
        }
        args = (packet(view, k, documents=docs), view.ledger, k, p)
        w = propose(*args, max_nodes=32, documents=docs)
        assert decide(*args, w, cap=len(p), documents=docs).status == "fits"
        assert decide(*args, w, cap=0, documents=docs).status == "over"
        with pytest.raises(ValueError, match="window"):
            decide(*args, w, cap=len(p))


def test_no_policy_has_zero_price_and_no_claim_of_answerability():
    view = Suffix(Q, STOP, capacity=0)
    args = (packet(view, 0), view.ledger, 0, {})
    result = decide(*args, propose(*args, max_nodes=0), cap=0)
    assert result.status == "fits" and result.display == ()
    assert view.read(DAY, 0)[1].status == "unknown"
