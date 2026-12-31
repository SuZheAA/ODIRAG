"""Late and out-of-order amendments. Only the pinned development corpus."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

import pytest
import wage_audit
import wage_controls
import wage_subsets
from policy_pilot import SOURCES, STOP, queries
from replay import export
from source_audit import archive
from source_receipt import issue
from wage_check import receipt, verify_chain
from wage_panel import WagePanel

ROOT = Path(__file__).parent / "results"
A, B, C = SOURCES


def test_archived_histories_and_wrong_adapter_controls():
    saved = ROOT / "20261228-wages.jsonl"
    rows = list(wage_audit.records())
    assert len(rows) == 12
    assert rows == list(map(json.loads, saved.read_text().splitlines()))
    counts = Counter()
    for row in rows:
        if not row["daily"]:
            counts.update(row["counts"])
    assert counts["snapshots"] == 168
    assert counts["visible_reuse"] == 33
    assert counts["gap_only"] == counts["reused_with_gap_change"] == 13
    assert counts["gap_closed"] == 11
    controls = ROOT / "20261228-wage-controls.jsonl"
    assert list(wage_controls.records()) == list(
        map(json.loads, controls.read_text().splitlines())
    )


@pytest.mark.parametrize("limit", [0, 4096])
def test_reversed_gap_only_proof_and_order_binding(limit):
    q = queries()[5]
    docs = archive()
    p = WagePanel((q, q), fanout_limit=limit)
    present = {}
    prefix = ()
    saved = []
    for row in (C, A, B):
        prefix += (row.instrument,)
        present[row.url] = docs[row.url]
        info = p.admit(row.instrument, docs[row.url])
        if row is not C:
            assert info.proof.affected == info.proof.decisions == ()
            assert info.gap_only == (0, 1)
        wire = export(p.proof(0))
        payload = receipt(wire, prefix, q, present)
        saved.append((wire, payload, prefix))
    assert p.missing(0) == p.missing(1) == ()
    assert [json.loads(packet)["missing"] for _, packet, _ in saved] == [
        [A.instrument, B.instrument],
        [B.instrument],
        [],
    ]
    assert p.proof(0, 1).steps == p.proof(0, 3).steps
    for k, (wire, packet, prefix) in enumerate(saved, 1):
        assert export(p.proof(0, k)) == wire
        assert verify_chain(packet, wire, prefix, q, docs)
    # The two older admissions can swap without changing the visible wire.
    wire, packet, prefix = saved[-1]
    swapped = (C.instrument, B.instrument, A.instrument)
    assert receipt(wire, swapped, q, docs) != packet
    assert not verify_chain(packet, wire, swapped, q, docs)
    assert not verify_chain(packet, wire, prefix, q, {C.url: docs[C.url]})
    assert issue(wire, p.log, q, 3, {C.url: docs[C.url]}) is not None
    assert not verify_chain(saved[0][1], wire, prefix, q, docs)


def test_clipped_end_needs_xml_and_is_not_retroactively_shortened():
    q = queries()[1]
    docs = archive()
    p = WagePanel((q,))
    p.admit(C.instrument, docs[C.url])
    p.admit(A.instrument, docs[A.url])
    assert p.proof(0).steps[0].rule.end == C.start
    p.admit(B.instrument, docs[B.url])
    assert p.proof(0).steps[0].rule.end == C.start
    prefix = (C.instrument, A.instrument, B.instrument)
    wire = export(p.proof(0))
    packet = receipt(wire, prefix, q, docs)
    assert json.loads(packet)["end_witness"] == C.instrument
    assert verify_chain(
        packet, wire, prefix, q, {A.url: docs[A.url], C.url: docs[C.url]}
    )
    assert not verify_chain(
        packet, wire, prefix, q, {A.url: docs[A.url], B.url: docs[B.url]}
    )
    assert not verify_chain(packet, wire, prefix, q, {**docs, C.url: docs[A.url]})
    assert not verify_chain(
        packet, wire, prefix, q, {**docs, C.url: docs[C.url] + b" "}
    )


def test_invalid_inputs_are_atomic_and_cannot_authorize_history():
    docs = archive()
    q = queries()[5]
    p = WagePanel((q,))
    p.admit(B.instrument, docs[B.url])
    old = p.log, p.proof(0), p.missing(0)
    for key, raw in (
        (A.instrument, docs[C.url]),
        (A.instrument, None),
        (B.instrument, docs[B.url]),
        ("unknown", b""),
    ):
        with pytest.raises(ValueError):
            p.admit(key, raw)
        assert (p.log, p.proof(0), p.missing(0)) == old
    assert p.admit(A.instrument, docs[A.url]).gap_only == (0,)
    wire = export(p.proof(0))
    prefix = (B.instrument, A.instrument)
    packet = receipt(wire, prefix, q, docs)
    for wrong in (prefix[::-1], prefix[:1], prefix * 2, list(prefix), ("unknown",)):
        assert not verify_chain(packet, wire, wrong, q, docs)
    for key, value in (
        ("state", "empty"),
        ("missing", [A.instrument]),
        ("xml", []),
        ("selected", A.instrument),
    ):
        data = json.loads(packet)
        data[key] = value
        forged = json.dumps(
            data, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        ).encode()
        assert not verify_chain(forged, wire, prefix, q, docs)
    for altered in (
        replace(q, scope="different"),
        replace(q, region="elsewhere"),
        replace(q, complete=False),
    ):
        with pytest.raises(ValueError):
            WagePanel((altered,))
        assert not verify_chain(packet, wire, prefix, altered, docs)
    assert not verify_chain(packet, wire, prefix, replace(q, valid=STOP), docs)


def test_all_admitted_xml_subsets_against_date_obligations():
    rows = list(wage_subsets.records())
    archived = ROOT / "20261228-wage-subsets.jsonl"
    assert rows == list(map(json.loads, archived.read_text().splitlines()))
    counts = Counter()
    for row in rows:
        counts.update(row["counts"])
    assert counts["snapshots"] == 168
    assert counts["subsets"] == 630
    assert counts["accepted"] == 358
    assert counts["selected_present_but_insufficient"] == 82
    assert counts["extra_sources_needed"] == 44
