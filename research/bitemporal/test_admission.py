"""Differential admission checks using the independent batch + receipt path."""

from dataclasses import replace
from itertools import permutations

import lineage
import pytest
from admission import AdmissionPanel
from model import Log
from reference import batch
from replay import export
from source_audit import archive
from source_bundle import pack, verify_bundle
from source_receipt import issue


@pytest.mark.parametrize("force", [False, True])
def test_new_source_without_any_proof_change(force):
    q = lineage.panel()[7]
    old, *later = lineage.pilot().events
    panel = AdmissionPanel((q, q))
    docs = archive()
    first = panel.update(*later, rebuild=force)
    assert first.proof.rebuilt == force
    assert panel.waiting == {0, 1}
    before = panel.proof(0)
    with pytest.raises(ValueError):
        panel.update(old)
    assert panel.log.head == 2 and panel.waiting == {0, 1}
    late = panel.update(replace(old, recorded=3), rebuild=force)
    assert late.proof.rebuilt == force
    assert late.proof.affected == late.proof.decisions == ()
    assert late.source_only == (0, 1) and not panel.waiting
    assert panel.proof(0).steps == before.steps
    assert panel.proof(0, 2) == before
    with pytest.raises(ValueError, match="not admitted"):
        pack(panel.log, ((q, 2),), (export(before),), docs)
    payload = pack(panel.log, ((q, 3),), (export(panel.proof(0)),), docs)
    assert verify_bundle(payload, panel.log, ((q, 3),))
    assert not verify_bundle(payload, panel.log, ((q, 2),))
    assert panel.update(replace(old, recorded=4)).source_only == ()


def test_different_version_and_removal_of_last_dependent():
    q = lineage.panel()[7]
    old, _, support, oppose = lineage.pilot().events
    panel = AdmissionPanel((q,))
    panel.update(support, oppose)
    panel.update(replace(old, recorded=3, version="unrelated"))
    assert panel.waiting == {0}
    panel.update(replace(support, recorded=4, version="another-projection"))
    assert panel.waiting == {0}
    panel.update(replace(oppose, recorded=5, version="another-projection"))
    assert not panel.waiting
    assert panel.update(replace(old, recorded=6)).source_only == ()


@pytest.mark.parametrize("limit", [0, 256])
def test_all_admission_orders_against_full_replay(limit):
    docs = archive()
    queries = lineage.panel()
    for order in permutations(lineage.pilot().events):
        panel = AdmissionPanel(queries, fanout_limit=limit)
        frozen = Log(tuple(replace(e, recorded=k) for k, e in enumerate(order, 1)))
        previous = set()
        for delta in frozen.events:
            k = delta.recorded
            report = panel.update(delta)
            blocked = set()
            for i, q in enumerate(queries):
                proof = batch(frozen, q, k)
                assert panel.proof(i) == proof
                try:
                    issue(export(proof), frozen, q, k, docs)
                except ValueError as e:
                    assert "not admitted" in str(e)
                    blocked.add(i)
            assert panel.waiting == blocked
            assert set(report.source_only) == previous - blocked - set(
                report.proof.affected
            )
            previous = blocked
        for k in range(5):
            for i, q in enumerate(queries):
                assert panel.proof(i, k) == batch(frozen, q, k)
