"""All six simulated knowledge orders of the public regulation 4 pilot."""

import json
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from itertools import permutations

from app.policy_intelligence.temporal import TemporalStatus
from model import Log
from policy_pilot import SOURCES, STOP, admitted_statuses, pilot, queries
from rank_check import check_rank
from rank_proof import certify
from rank_transfer import prepare, reuse
from reference import batch
from replay import export
from source_audit import archive
from wage_check import receipt, verify_chain
from wage_panel import WagePanel


def daily():
    first = queries()[0]
    return tuple(
        replace(first, valid=first.valid + timedelta(days=i))
        for i in range((STOP - first.valid).days + 1)
    )


def direct(prefix, day):
    eligible = [s for s in SOURCES if s in prefix and s.start <= day < STOP]
    if not eligible:
        return None, "unknown", None
    winner = eligible[-1]
    gaps = tuple(
        s.instrument for s in SOURCES if s.start < winner.start and s not in prefix
    )
    return winner.url, ("support" if winner.new == "12.21" else "oppose"), gaps


def key(proof):
    return proof.steps[0].rule.evidence.document_id if proof.steps else None


def check_boundary(engine, i, k, q, admitted, docs, expected, previous, counts):
    # The native baseline only determines commencement. This outer selection
    # uses the explicit study order, never database insertion order.
    statuses = admitted_statuses(q.valid, admitted)
    effective = [
        s.url
        for s, status in zip(SOURCES, statuses, strict=True)
        if status == TemporalStatus.EFFECTIVE_NO_END_STATED and q.valid < STOP
    ]
    if (effective[-1] if effective else None) != expected:
        raise AssertionError("commencement mismatch")
    proof = engine.proof(i)
    wire = export(proof)
    prefix = tuple(s.instrument for s in admitted)
    packet = receipt(wire, prefix, q, docs)
    info = json.loads(packet)
    if info["missing"] != list(engine.missing(i) or ()):
        raise AssertionError("receipt gap mismatch")
    counts[info["state"]] += 1
    counts["end_witness"] += int(info["end_witness"] is not None)
    required = {name for name, _ in info["xml"]}
    for row in admitted:
        reduced = {url: raw for url, raw in docs.items() if url != row.url}
        if verify_chain(packet, wire, prefix, q, reduced) == (
            row.instrument in required
        ):
            raise AssertionError(("deletion", prefix, row.instrument))
        counts[
            "required_deletions" if row.instrument in required else "unneeded_deletions"
        ] += 1

    sources = tuple((s.rule.evidence.document_id, s.rule.version) for s in proof.steps)
    snap = engine.log, ((q, k),), (wire,), dict.fromkeys(sources, 1), sources
    cold = certify(*snap, max_nodes=4).payload
    if check_rank(cold, *snap) != "optimal":
        raise AssertionError("single-row rank")
    if previous is not None:
        old, cache, old_packet = previous
        if verify_chain(old_packet, wire, prefix, q, docs):
            raise AssertionError("accepted stale receipt")
        result = reuse(cache, snap)
        if result != (cold if sources == old else None):
            raise AssertionError("rank reuse differs from source continuity")
        if not result:
            counts["changed_selection"] += 1
        elif not sources:
            counts["empty_reuse"] += 1
        else:
            counts["visible_reuse"] += 1
            prior = json.loads(old_packet)
            if prior["missing"] != info["missing"]:
                counts["reused_with_gap_change"] += 1
                counts["gap_closed"] += int(not info["missing"])
    return (sources, prepare(cold, snap), packet)


def audit(order, dense, documents):
    panel = daily() if dense else queries()
    local = WagePanel(panel)
    rebuilt = WagePanel(panel, fanout_limit=0)
    templates = {e.evidence.document_id: e for e in pilot().events}
    naive = Log()
    docs = {}
    prior = [None] * len(panel)
    snapshots = []
    counts = Counter()
    for k in range(len(order) + 1):
        prefix = order[:k]
        if k:
            row = prefix[-1]
            docs[row.url] = documents[row.url]
            naive = naive.append(replace(templates[row.url], recorded=k))
            step = local.admit(row.instrument, docs[row.url])
            full = rebuilt.admit(row.instrument, docs[row.url])
            if step.proof.rebuilt or not full.proof.rebuilt or local.log != rebuilt.log:
                raise AssertionError("routing control")
        affected, decisions, only = [], [], []
        frozen = []
        for i, q in enumerate(panel):
            truth = direct(prefix, q.valid)
            expected, status, gaps = truth
            got = local.proof(i)
            if got != batch(local.log, q, k) or got != rebuilt.proof(i):
                raise AssertionError(("proof", k, i))
            if (key(got), got.status, local.missing(i)) != truth or rebuilt.missing(
                i
            ) != gaps:
                raise AssertionError(("selection", k, i))
            raw = batch(naive, q, k)
            counts["snapshots"] += 1
            if key(raw) != expected:
                counts["raw_wrong_source"] += 1
                counts[
                    "raw_wrong_status" if raw.status != status else "raw_same_status"
                ] += 1
            if k:
                old, verdict, before = direct(prefix[:-1], q.valid)
                if old != expected:
                    affected.append(i)
                elif before != gaps:
                    only.append(i)
                if verdict != status:
                    decisions.append(i)
            packet = None
            if not dense:
                prior[i] = check_boundary(
                    local, i, k, q, prefix, docs, expected, prior[i], counts
                )
                packet = prior[i][-1]
            frozen.append((got, packet))
        if k:
            for report in (step, full):
                if (report.proof.affected, report.proof.decisions, report.gap_only) != (
                    tuple(affected),
                    tuple(decisions),
                    tuple(only),
                ):
                    raise AssertionError(("delta", k))
            counts["affected"] += len(affected)
            counts["decisions"] += len(decisions)
            counts["gap_only"] += len(only)
        snapshots.append(frozen)
    digest = sha256()
    for k, rows in enumerate(snapshots):
        for i, (proof, packet) in enumerate(rows):
            if (
                proof != local.proof(i, k)
                or proof != rebuilt.proof(i, k)
                or proof != batch(local.log, panel[i], k)
            ):
                raise AssertionError("history drift")
            wire = export(proof)
            digest.update(sha256(wire.encode()).digest())
            if packet is not None:
                prefix = tuple(s.instrument for s in order[:k])
                scoped = {s.url: docs[s.url] for s in order[:k]}
                if not verify_chain(packet, wire, prefix, panel[i], scoped):
                    raise AssertionError("historical receipt")
                digest.update(sha256(packet).digest())
    return {
        "order": [s.instrument for s in order],
        "daily": dense,
        "counts": dict(counts),
        "sha256": digest.hexdigest(),
    }


def records():
    documents = archive()
    for order in permutations(SOURCES):
        for dense in (False, True):
            yield audit(order, dense, documents)


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True))
