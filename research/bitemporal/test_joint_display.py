"""Independent cutoff selection, rank reuse and evidence omission controls."""

import json
from dataclasses import replace

import pytest

import window_display
from fact_archive_audit import examples
from fact_public import obs
from fact_receipt import packet
from joint_audit import GRANTS, A, B, C, P, V, W, history
from joint_display import decide, extend, propose
from literal_audit import DAY, D, Q, rule
from suffix_retirement import Suffix


def inputs(v, cuts, prices=P, grants=GRANTS):
    return tuple(packet(v, k) for k in cuts), v.ledger, grants, cuts, prices


def solve(args):
    w = propose(*args, max_nodes=64, audit_nodes=64)
    assert w.rank is not None
    return w


def test_joint_optimum_can_beat_union_and_retain_withdrawal():
    v = history()
    early = solve(inputs(v, (1,), {A: 3, B: 2}))
    late = solve(inputs(v, (2,), {A: 3, C: 2, W: 1}))
    assert set(early.candidate + late.candidate) == {B, C, W}
    args = inputs(v, (1, 2))
    w = solve(args)
    assert set(w.candidate) == {A, W}
    assert decide(*args, w, cap=3).status == "over"
    assert decide(*args, w, cap=4).display == w.candidate
    rough = propose(*args, max_nodes=0)
    assert decide(*args, rough, cap=4).status == "unresolved"
    assert extend(*args, {A: 3, B: 2}, early) is None


def test_reissue_and_extend_after_only_source_change(monkeypatch):
    v = history()
    old = inputs(v, (1, 2))
    prior = solve(old)
    new = inputs(v, (1, 2, 3))
    assert json.loads(new[0][1])[-1][0][1] == json.loads(new[0][2])[-1][0][1]
    assert new[0][1] != new[0][2]
    monkeypatch.setattr(
        window_display, "search", lambda *a, **k: pytest.fail("reran search")
    )
    current = extend(*new, P, prior)
    assert current and prior.context != current.context
    assert decide(*new, current, cap=4).status == "fits"
    other = inputs(history("correction"), (1, 2, 3))
    with pytest.raises(ValueError, match="context"):
        decide(*other, current, cap=4)
    with pytest.raises(ValueError, match="context"):
        extend(
            *inputs(v, (1, 2, 3, 4), {**P, V: 7}),
            P,
            replace(current, context=prior.context)
        )
    with pytest.raises(ValueError):
        decide(*new, prior, cap=4)


def test_new_low_rank_opposition_keeps_answer_and_blocks_reuse():
    v = history()
    assert {v.read(DAY, k)[1].status for k in (1, 2, 3, 4)} == {"support"}
    old = solve(inputs(v, (1, 2, 3)))
    args = inputs(v, (1, 2, 3, 4), {**P, V: 7})
    assert extend(*args, P, old) is None
    fresh = solve(args)
    assert decide(*args, fresh, cap=10).status == "over"
    assert V in decide(*args, fresh, cap=11).display
    with pytest.raises(ValueError, match="infeasible"):
        decide(*args, replace(fresh, candidate=old.candidate), cap=11)


def test_same_price_domain_changed_mandatory_set():
    v = Suffix(Q, DAY + D, capacity=0)
    v.update(
        rule("shared", 1, "support", 0, 1),
        rule("left", 1, "support", 0, 1, requires=("x",)),
        obs(Q, 1, "x", 0, 1, True, "initial"),
    )
    v.update(obs(Q, 2, "x", 0, 1, False, "revision"))
    prices = {A: 1, B: 4}
    prior = solve(inputs(v, (1,), prices, ((1, 2),)))
    new = inputs(v, (1, 2), prices, ((1, 2),))
    assert prior.candidate == (A,)
    assert extend(*new, prices, prior) is None
    assert decide(*new, solve(new), cap=4).status == "over"


@pytest.mark.parametrize(
    "grants",
    [((1, 1), (2, 4)), ((1, 1), (3, 4)), ((1, 2), (2, 4)), ((1, 5),), ((True, 4),), ()],
)
def test_deny_cross_grant_before_verifying_packets(grants, monkeypatch):
    v = history()
    monkeypatch.setattr(
        window_display, "verify", lambda *a, **k: pytest.fail("read denied cut")
    )
    with pytest.raises(ValueError):
        propose(*inputs(v, (1, 3), grants=grants), max_nodes=8)


def test_reject_shape_price_and_grant_drift():
    v = history()
    args = inputs(v, (1, 2))
    prior = solve(args)
    for cuts, raws in [
        ((1, 1), args[0]),
        ((2, 1), args[0]),
        ((True, 2), args[0]),
        ((1, 2), args[0][::-1]),
        ((1, 2), args[0][:1]),
        ((), ()),
    ]:
        with pytest.raises(ValueError):
            decide(raws, v.ledger, GRANTS, cuts, P, prior, cap=4)
    with pytest.raises(ValueError, match="context"):
        decide(*inputs(v, (1, 2), grants=((1, 2),)), prior, cap=4)
    with pytest.raises(ValueError, match="context"):
        decide(*inputs(v, (1, 2), prices={**P, C: 8}), prior, cap=4)
    assert extend(*inputs(v, (1, 2, 3), {**P, C: 8}), P, prior) is None
    assert extend(*inputs(v, (1, 2, 3)), P, replace(prior, rank=None)) is None


def test_real_xml_through_granted_archives():
    pytest.importorskip("zstandard")
    from granted_receipts import open_grants, pack_grants

    for name, v, docs in examples():
        if name == "synthetic":
            continue
        end = v.ledger.head
        grants = ((0, 0), (1, end))
        kwargs = {"max_frames": end + 1, "documents": docs}
        packed = pack_grants(v, grants, 2, 1000000, **kwargs)
        read = open_grants(packed, v.ledger, grants, 2, 1000000, **kwargs)
        cuts = (1, end)
        prices = {
            (s.rule.evidence.document_id, s.rule.version): 1
            for k in cuts
            for c in v.cells(k)
            for s in c.steps
        }
        args = ((read(1), read(end)), v.ledger, grants, cuts, prices)
        w = propose(*args, max_nodes=64, audit_nodes=64, documents=docs)
        assert decide(*args, w, cap=len(prices), documents=docs).status == "fits"
        with pytest.raises(ValueError):
            decide(*args, w, cap=len(prices))
        with pytest.raises(ValueError, match="one grant"):
            propose(
                (read(0), read(end)),
                v.ledger,
                grants,
                (0, end),
                prices,
                max_nodes=0,
                documents=docs,
            )
