"""Date-window controls separate from point-based tests."""

import json
from dataclasses import replace
from datetime import timedelta
from itertools import combinations, product
from pathlib import Path

import lineage
import pytest
from proof_ranges import LocalRanges, Ranges
from range_certificate import packet, verify_range
from range_public import records
from reference import batch
from sick_versions import QUERY, STOP, VERSIONS, documents
from source_audit import archive
from test_reference import DAY, Q, event

D = timedelta(days=1)
END = DAY + 4 * D


def segment(key, k, effect, interval):
    a, b = interval
    return replace(event(key, k, effect), start=DAY + a * D, end=DAY + b * D)


def test_every_two_overwrites_and_opposing_rule():
    intervals = tuple(combinations(range(5), 2))
    signs = ("support", "oppose", "withdraw")
    for a, b, x, y in product(intervals, intervals, signs, signs):
        stream = (
            (segment("a", 1, x, a),),
            (segment("a", 2, y, b),),
            (segment("b", 3, "oppose", a), segment("c", 3, "support", b)),
        )
        local = LocalRanges(Q, END)
        full = Ranges(Q, END, split_limit=0)
        for delta in stream:
            change = local.update(*delta)
            rebuilt = full.update(*reversed(delta))
            assert (change.affected, change.decisions) == (
                rebuilt.affected,
                rebuilt.decisions,
            )
            assert local.runs() == full.runs()
        for k in range(4):
            for t in range(4):
                day = DAY + t * D
                assert local.proof(day, k) == batch(local.log, replace(Q, valid=day), k)


def test_hidden_middle_revision_even_when_verdict_is_unchanged():
    v = LocalRanges(Q, END)
    v.update(event())
    v.update(segment("base", 2, "support", (1, 3)))
    assert v.proof(DAY).steps == v.proof(END - D).steps
    assert v.proof(DAY).steps != v.proof(DAY + D).steps
    raw = packet(v, 2)
    assert verify_range(raw, v.log, Q, END, 2)
    for mode in ("omit", "collapse", "reorder", "duplicate"):
        body = json.loads(raw)
        rows = body[-1]
        body[-1] = {
            "omit": rows[::2],
            "collapse": rows[:1],
            "reorder": rows[::-1],
            "duplicate": rows + rows[:1],
        }[mode]
        altered = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
        assert not verify_range(altered, v.log, Q, END, 2)
    for q in (
        replace(Q, facts=(("other", True),)),
        replace(Q, scope="alternate"),
        replace(Q, complete=False),
    ):
        assert not verify_range(raw, v.log, q, END, 2)
    assert not verify_range(raw, v.log, Q, END + D, 2)
    assert not verify_range(raw, v.log, Q, END, 1)
    assert not verify_range(raw, v.log, Q, END, True)


def test_late_admission_cannot_certify_an_earlier_knowledge_cut():
    docs = archive()
    q = lineage.panel()[7]
    v = LocalRanges(q, q.valid + D)
    old, *new = lineage.pilot().events
    v.update(*new)
    past = packet(v, 2)
    with pytest.raises(ValueError, match="not admitted"):
        packet(v, 2, documents=docs)
    report = v.update(replace(old, recorded=3))
    assert not report.affected and not report.decisions
    assert packet(v, 2) == past
    assert verify_range(past, v.log, q, v.stop, 2)
    now = packet(v, 3, documents=docs)
    assert verify_range(now, v.log, q, v.stop, 3, documents=docs)
    assert not verify_range(now, v.log, q, v.stop, 2, documents=docs)
    assert not verify_range(
        now, v.log, q, v.stop, 3, documents={lineage.NEW.url: docs[lineage.NEW.url]}
    )


def test_cutoff_gaps_and_rejection_do_not_publish_new_boundaries():
    v = LocalRanges(Q, END, split_limit=3)
    first = segment("base", 1, "oppose", (1, 2))
    assert not v.update(first).rebuilt
    prior = packet(v, 1)
    k = 2**86
    assert v.update(event(tick=k)).rebuilt
    assert len(v.runs()) == 1
    assert packet(v, 1) == prior and v.runs(k - 1) == v.runs(1)
    assert verify_range(packet(v, k - 1), v.log, Q, END, k - 1)
    previous = v.log, v.runs()
    with pytest.raises(ValueError):
        v.update(event(tick=k + 1), event(tick=k + 1))
    assert (v.log, v.runs()) == previous
    for day in (END, DAY - D, None):
        with pytest.raises(ValueError):
            v.proof(day)
    for cutoff in (True, -1, k + 1):
        with pytest.raises(ValueError):
            v.runs(cutoff)
    with pytest.raises(ValueError):
        LocalRanges(Q, DAY)
    with pytest.raises(ValueError):
        LocalRanges(Q, END, split_limit=False)


def test_public_frames_and_xml_omission():
    saved = Path(__file__).parent / "results/20261229-range-public.jsonl"
    assert list(records()) == list(map(json.loads, saved.read_text().splitlines()))
    v = LocalRanges(QUERY, STOP)
    docs = documents()
    for i, s in enumerate(VERSIONS, 1):
        v.update(s.rule(i, docs[s.url]))
    raw = packet(v, 3, documents=docs)
    assert [r.status for r in v.runs()] == ["support", "oppose", "oppose"]
    assert not verify_range(raw, v.log, QUERY, STOP, 3)
    for pin in VERSIONS:
        assert not verify_range(
            raw,
            v.log,
            QUERY,
            STOP,
            3,
            documents={k: r for k, r in docs.items() if k != pin.url},
        )
        assert not verify_range(
            raw,
            v.log,
            QUERY,
            STOP,
            3,
            documents={**docs, pin.url: docs[pin.url] + b" "},
        )
