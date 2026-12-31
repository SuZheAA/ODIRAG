"""Faults at the external store boundary, independent of policy event updates."""

import json

import lineage
import pytest
from availability import Availability, Changes
from reference import batch
from replay import export
from source_audit import archive
from source_bundle import pack
from source_receipt import verify_receipt

OLD, NEW = lineage.OLD.url, lineage.NEW.url


def register(k=2):
    log, q = lineage.pilot(), lineage.panel()[7]
    requests = ((q, k),)
    return pack(log, requests, (export(batch(log, q, k)),), archive()), log, requests


@pytest.mark.parametrize("limit", [0, 2, 3, 4])
def test_joint_loss_repair_and_blocker_swap(limit):
    row = register()
    panel = Availability((row, register(0), row), fanout_limit=limit)
    docs = archive()
    both = {OLD: docs[OLD], NEW: docs[NEW]}
    rows = frozenset({0, 2})
    assert panel.missing(1) is None
    assert panel.missing(0) == {OLD, NEW}
    assert panel.update(both) == Changes(rows, set(), rows, limit < 4)
    assert panel.update({OLD: docs[NEW]}) == Changes(rows, rows, set(), limit < 2)
    assert panel.update({OLD: b"corrupt"}) == Changes(set(), set(), set(), False)
    assert panel.update({OLD: None}) == Changes(set(), set(), set(), False)
    assert panel.missing(0) == {OLD}
    assert panel.update({OLD: docs[OLD], NEW: None}) == Changes(
        rows, set(), set(), limit < 4
    )
    assert panel.missing(0) == panel.missing(2) == {NEW}
    assert panel.update(both).restored == rows
    assert panel.missing(2) == set()
    assert panel.missing(1) is None
    wire, receipt = json.loads(row[0])["entries"][0]
    q, k = row[2][0]
    assert verify_receipt(receipt, wire, row[1], q, k, both)
    assert not verify_receipt(receipt, wire, row[1], q, k, {NEW: docs[NEW]})


def test_reject_whole_batch_and_unverified_registrations():
    row = register()
    panel = Availability((row,))
    for bad in ({"extra": None}, {NEW: bytearray()}, {NEW: 0}):
        with pytest.raises(ValueError):
            panel.update({OLD: archive()[OLD], **bad})
        assert panel.missing(0) == {OLD, NEW}
    assert panel.update({OLD: archive()[OLD]}).touched == {0}
    for bad in (-1, 1, False):
        with pytest.raises(IndexError):
            panel.missing(bad)
    for limit in (-1, True, 0.5):
        with pytest.raises(ValueError):
            Availability((row,), fanout_limit=limit)
    with pytest.raises(ValueError, match="unverified"):
        Availability(((row[0], row[1], register(0)[2]),))
    with pytest.raises(ValueError, match="unverified"):
        Availability(((row[0] + b" ", *row[1:]),))


def test_cycle_and_archived_totals_by_dependency_cardinality():
    from itertools import pairwise, product
    from pathlib import Path

    from availability_audit import walk

    assert sorted(pairwise(walk(8))) == list(product(range(8), repeat=2))
    folder = Path(__file__).parent / "results"
    rows = [
        json.loads(line)
        for line in (folder / "20261227-bundles.jsonl").read_text().splitlines()
    ]
    results = json.loads((folder / "20261227-availability.json").read_text())
    n = 2 ** len(results["files"])
    changed = lost = 0
    for row in rows:
        # For every initial mask, the final mask leaves the same missing set
        # iff all required bits agree. Exactly that many masks are complete.
        complete = n >> row["files"]
        changed += n * (n - complete)
        lost += complete * (n - complete)
    assert results["totals"] == {
        "edges": n**2,
        "changed": changed,
        "lost": lost,
        "restored": lost,
        "still_blocked": changed - 2 * lost,
    }
    assert results["states"]["single"]["direct_false_ready"] == sum(
        (n >> (r["files"] - len(r["indirect"]))) - (n >> r["files"])
        for r in rows
        if "row" in r
    )
    assert results["states"]["panel"]["direct_false_ready"] == 0


def test_repair_never_backdates_knowledge_or_rebinds_a_receipt():
    from dataclasses import replace

    from admission import AdmissionPanel
    from source_receipt import issue

    old, *later = lineage.pilot().events
    q = lineage.panel()[7]
    engine = AdmissionPanel((q,))
    docs = archive()
    engine.update(*later)
    before = export(engine.proof(0))
    assert engine.update(replace(old, recorded=3)).source_only == (0,)
    admitted = export(engine.proof(0))
    # Duplicate admission changes the cutoff but no step, verdict or dependency.
    report = engine.update(replace(old, recorded=4))
    assert report.source_only == report.proof.affected == ()
    latest = export(engine.proof(0))
    log = engine.log
    rows = tuple(
        (pack(log, ((q, k),), (wire,), docs), log, ((q, k),))
        for k, wire in ((3, admitted), (4, latest))
    )
    panel = Availability(rows)
    assert not panel.update({NEW: docs[NEW]}).restored
    assert panel.update({OLD: docs[OLD]}).restored == {0, 1}
    assert export(engine.proof(0, 2)) == before
    with pytest.raises(ValueError, match="not admitted"):
        issue(before, log, q, 2, docs)
    receipt = issue(admitted, log, q, 3, docs)
    assert verify_receipt(receipt, admitted, log, q, 3, docs)
    assert not verify_receipt(receipt, latest, log, q, 4, docs)
    assert panel.update({NEW: b""}).lost == {0, 1}
    assert export(engine.proof(0, 3)) == admitted
