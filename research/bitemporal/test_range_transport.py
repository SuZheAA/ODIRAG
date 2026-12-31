"""Public developer controls. No independent acceptance inputs."""

import json
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import lineage
import pytest
from bundle_limit_check import catalog
from proof_ranges import LocalRanges
from range_certificate import packet, representatives, verify_range
from range_transport import TAG, _scope, _sizes, _tag, dispatch, verify
from sick_versions import EXTENDED, QUERY
from source_audit import archive
from source_bundle import _encode, verify_bundle
from transport_audit import CUTS, ORDERS, STOP, build

DAY = timedelta(days=1)
CAP = 500000


def test_same_quote_cannot_extend_the_march_edition():
    v, docs = build(ORDERS[0])
    march, april = EXTENDED[-2:]
    x = v.proof(march.start)
    y = v.proof(april.start)
    assert x.status == y.status == "oppose"
    assert x.steps[0].rule.text == y.steps[0].rule.text == "the Schedule"
    assert x.steps[0].rule.version != y.steps[0].rule.version
    q = replace(QUERY, valid=april.start)
    broken = LocalRanges(q, STOP)
    broken.update(replace(march.rule(1, docs[march.url]), end=STOP))
    # A consistent replay against a misdated input can pass without XML.
    raw = packet(broken, 1)
    assert verify_range(raw, broken.log, q, STOP, 1)
    with pytest.raises(ValueError, match="XML date window"):
        packet(broken, 1, documents=docs)
    with pytest.raises(ValueError, match="XML date window"):
        dispatch(broken, (1,), docs, CAP)
    # The exact previously accepted d79cb63 certificate, with the same inputs.
    path = Path(__file__).parent / "results/20261229-extended-march.json"
    legacy = path.read_bytes().removesuffix(b"\n")
    assert json.loads(legacy)[-1][0][0] == json.loads(raw)[-1][0][0]
    assert not verify_range(legacy, broken.log, q, STOP, 1, documents=docs)


def test_tagged_dispatch_matches_actual_cost_of_every_cut():
    v, docs = build(ORDERS[2])
    cuts = (4,)
    plan = dispatch(v, cuts, docs, CAP)
    assert verify(plan, v.log, QUERY, STOP, cuts, CAP)
    assert plan.ends == (4,)
    data = json.loads(plan.packets[0][TAG:])
    prices = _sizes(data["entries"], data["xml"])
    pairs = tuple(representatives(v.log, QUERY, STOP, 4))
    observed, _ = catalog(
        v.log, tuple((q, 4) for q, _ in pairs), tuple(w for _, w in pairs), docs
    )
    assert prices == {edge: size + TAG for edge, size in observed.items()}
    minimum = max(prices[i, i + 1] for i in range(4))
    tight = dispatch(v, cuts, docs, minimum)
    assert verify(tight, v.log, QUERY, STOP, cuts, minimum)
    assert len(tight.packets) == 4
    with pytest.raises(ValueError, match="exceeds cap"):
        dispatch(v, cuts, docs, minimum - 1)
    assert not verify(tight, v.log, QUERY, STOP, cuts, minimum - 1)
    # All four packets still fit, but that plan is suboptimal at the larger cap.
    assert not verify(tight, v.log, QUERY, STOP, cuts, CAP)


def test_retagging_cannot_hide_deleted_segments_or_equal_text_xml_swap():
    v, docs = build(ORDERS[0])
    cuts = (4,)
    plan = dispatch(v, cuts, docs, CAP)
    scope = _scope(QUERY, STOP, cuts, v.log.head, CAP)
    for edit in ("drop", "swap", "copy", "omit_xml", "extra"):
        data = json.loads(plan.packets[0][TAG:])
        rows = data["entries"]
        a, b = (pin.url for pin in EXTENDED[-2:])
        if edit == "drop":
            del rows[-2]
        elif edit == "swap":
            data["xml"][a], data["xml"][b] = data["xml"][b], data["xml"][a]
        elif edit == "copy":
            rows[-1] = rows[-2]
        elif edit == "omit_xml":
            del data["xml"][a]
        else:
            data["xml"]["unrequested"] = data["xml"][a]
        raw = _encode(data)
        altered = replace(plan, packets=(_tag(scope, 0, 4, raw) + raw,))
        assert not verify(altered, v.log, QUERY, STOP, cuts, CAP)


def test_authorized_window_and_cutoff_sequence_are_external():
    v, docs = build(ORDERS[1])
    plan = dispatch(v, CUTS, docs, 50000)

    def valid(p=plan, q=QUERY, end=STOP, cuts=CUTS):
        return verify(p, v.log, q, end, cuts, 50000)

    assert valid()
    # Shortening the last run alone leaves all representative dates untouched.
    assert not valid(end=STOP - DAY)
    assert not valid(q=replace(QUERY, scope="other"))
    for cuts in ((0, 1, 3, 4), (0, 1, 2, 3, 3), (4, 3), (True,), (-1,), (), (5,)):
        assert not valid(cuts=cuts)
    assert not valid(replace(plan, ends=plan.ends[:-1], packets=plan.packets[:-1]))
    assert not valid(replace(plan, packets=plan.packets[::-1]))
    assert not valid(replace(plan, prices=(False,) + plan.prices[1:]))
    assert not valid(replace(plan, prices=plan.prices[:-1] + (plan.prices[-1] - 1,)))


def test_later_footnote_does_not_license_an_earlier_window():
    q = lineage.panel()[7]
    view = LocalRanges(q, q.valid + DAY)
    old, *new = lineage.pilot().events
    view.update(*new)
    prior = view.proof(q.valid)
    view.update(replace(old, recorded=3))
    assert view.proof(q.valid).steps == prior.steps
    docs = archive()
    good = dispatch(view, (3,), docs, CAP)
    assert verify(good, view.log, q, view.stop, (3,), CAP)
    with pytest.raises(ValueError, match="not admitted"):
        dispatch(view, (2, 3), docs, CAP)
    raw = good.packets[0][TAG:]
    assert not verify_bundle(raw, view.log, ((q, 2),))
    data = json.loads(raw)
    del data["xml"][lineage.OLD.url]
    assert not verify_bundle(_encode(data), view.log, ((q, 3),))


def test_compressed_objective_can_prefer_otherwise_tied_cuts():
    from compressed_cuts import compare

    # Raw cost 14 either way. Only one compressed cost is minimal.
    edges = {(0, 1): (7, 5), (1, 2): (7, 6), (0, 2): (14, 12)}
    assert compare(edges, 2, 14) == (2, (11, 2, (1, 2)))
    # A cheap compressed candidate still cannot override the raw byte cap.
    edges[0, 2] = (14, 7)
    assert compare(edges, 2, 10) == (1, (11, 2, (1, 2)))
    with pytest.raises(ValueError, match="infeasible"):
        compare({(0, 1): (7, 5)}, 1, 6)


def test_budget_sweep_distinguishes_disjoint_optima_from_tied_raw_costs():
    from compression_tradeoff import sweep

    edges = {(0, 1): (7, 4), (1, 2): (7, 5), (0, 2): (13, 11)}
    small, large = list(sweep(edges, 2))
    assert small["cap"] == 7 and not small["disjoint"]
    assert large["cap"] == 13 and large["disjoint"]
    assert large["raw_first"] == (13, 11, (2,))
    assert large["compressed_first"] == (14, 9, (1, 2))
    edges[0, 2] = (14, 11)
    _, tied = list(sweep(edges, 2))
    assert not tied["disjoint"]
    assert tied["raw_first"] == tied["compressed_first"] == (14, 9, (1, 2))
