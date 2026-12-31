"""Synthetic only. Historical reads include full observations and policy steps."""

import json
from dataclasses import replace
from datetime import timedelta
from itertools import combinations, product

import pytest
from dated_facts import Ledger, Observation
from fact_calendar import Calendar
from fact_oracle import point
from fact_receipt import packet, verify
from test_reference import DAY, Q, event

D = timedelta(days=1)
END = DAY + 3 * D


def fact(k, value, a=0, b=3, key="exception", source="record"):
    return Observation(Q.scope, key, k, DAY + a * D, DAY + b * D, value, source)


def test_exhaustive_corrections_and_simultaneous_counterevidence():
    intervals = tuple(combinations(range(4), 2))
    for a, b, x, y in product(
        intervals, intervals, (True, False, None), (True, False, None)
    ):
        stream = (
            (fact(1, x, *a), event(unless=("exception",))),
            (
                fact(2, y, *b),
                replace(
                    event("veto", 2, "oppose", requires=("exception",)),
                    start=DAY + b[0] * D,
                    end=DAY + b[1] * D,
                ),
            ),
        )
        candidate = Calendar(Q, END)
        fallback = Calendar(Q, END, limit=0)
        for group in stream:
            delta = candidate.update(*group)
            rebuilt = fallback.update(*reversed(group))
            assert rebuilt.rebuilt and not delta.rebuilt
            assert delta == replace(rebuilt, rebuilt=False, evaluated=delta.evaluated)
        for k in range(3):
            assert candidate.cells(k) == fallback.cells(k)
            for i in range(3):
                day = DAY + i * D
                assert candidate.read(day, k) == point(candidate.ledger, day, k)
        assert verify(packet(candidate, 2), fallback.ledger, 2)


def test_source_only_update_and_explicit_retraction_never_restore_old_fact():
    run = Calendar(Q, END)
    run.update(event(unless=("exception",)), fact(1, False))
    earlier = packet(run, 1)
    change = run.update(fact(3, False, 1, 2, source="second"))
    assert change.observations == ((DAY + D, DAY + 2 * D),)
    assert not change.steps and not change.decisions and change.evaluated == 0
    same = packet(run, 3)
    assert len(run.cells(3)) == 3
    change = run.update(fact(4, None, 1, 2))
    assert change.steps == change.observations == change.decisions
    assert run.read(DAY + D, 4)[1].status == "unknown"
    assert run.read(DAY + D, 4)[1].steps[0].missing == ("exception",)
    run.update(event("other", 2**80, "oppose"))
    assert run.read(DAY + D, 2**80 - 1)[1].cutoff == 1
    assert packet(run, 1) == earlier and packet(run, 3) == same
    assert verify(same, run.ledger, 3)
    assert not verify(same, run.ledger, 2)
    for attack in ("middle", "source", "outer", "order", "inner"):
        forged = json.loads(same)
        if attack == "middle":
            del forged[-1][1]
        elif attack == "source":
            forged[-1][1][0][0]["source"] = "record"
        elif attack == "outer":
            forged[2] = 1
        elif attack == "order":
            forged[-1].reverse()
        else:
            forged[-1][1][1] = forged[-1][0][1]
        raw = json.dumps(forged, sort_keys=True, separators=(",", ":")).encode()
        assert not verify(raw, run.ledger, 3)


def test_new_rule_wins_over_old_dependencies_at_same_tick():
    run = Calendar(Q, END)
    run.update(fact(1, True))
    assert run.read(DAY, 1)[1].cutoff == 0
    run.update(event(tick=2, requires=("exception",)))
    run.update(fact(3, False), event(tick=3, unless=("exception",)))
    p = run.read(DAY, 3)[1]
    assert p.status == "support" and p.steps[0].rule.recorded == 3
    assert verify(packet(run, 1), run.ledger, 1)


def test_fallback_rejects_duplicate_and_scope_leak_atomically():
    run = Calendar(Q, END, limit=1)
    run.update(event())
    raw = packet(run, 1)
    f = fact(2, False)
    for entries in (
        (),
        (f, f),
        (replace(f, scope="other"), event(tick=2)),
        (f, event(tick=4)),
        (f, event(tick=2), event(tick=2)),
        (fact(1, None),),
    ):
        with pytest.raises(ValueError):
            run.update(*entries)
        assert run.ledger.head == 1 and packet(run, 1) == raw
    for k in (False, -1, 2):
        assert not verify(raw, run.ledger, k)
        with pytest.raises(ValueError):
            run.read(DAY, k)
    for value in (1, 0, "yes"):
        with pytest.raises(ValueError):
            fact(2, value)
    with pytest.raises(ValueError):
        Ledger(replace(Q, facts=(("x", False),)), END)
    with pytest.raises(ValueError):
        run.read(END, 1)


def test_public_controls_and_pinned_version_swap():
    from pathlib import Path

    from apprentice_text import EDITIONS, documents
    from fact_public import Q as worker
    from fact_public import apprentice, records

    saved = Path(__file__).parent / "results/20261229-fact-public.jsonl"
    assert list(records()) == list(map(json.loads, saved.read_text().splitlines()))
    view = Calendar(worker, worker.valid + 9 * D)
    for entries in apprentice((0, 1)):
        view.update(*entries)
    docs = documents()
    cert = packet(view, 6, documents=docs)
    a, b = EDITIONS
    assert not verify(
        cert, view.ledger, 6, documents={a.url: docs[b.url], b.url: docs[a.url]}
    )
    assert not verify(cert, view.ledger, 6, documents={a.url: docs[a.url]})
    assert not verify(cert, view.ledger, 6)
    for offset in (1, 2):
        p = view.read(worker.valid + offset * D, 2)[1]
        assert p.status == "support"
        assert sum(s.state == "active" for s in p.steps) == 3 - offset
    day = worker.valid + 3 * D
    assert [view.read(day, k)[1].status for k in range(2, 7)] == [
        "support",
        "oppose",
        "unknown",
        "oppose",
        "oppose",
    ]
    assert view.read(day, 5)[1] == view.read(day, 6)[1]
    assert view.read(day, 5)[0] != view.read(day, 6)[0]


def test_mixed_ablation_proofs_and_certificate_history():
    from fact_audit import audit, inputs

    saved = audit(inputs("fragment", 8301))
    assert saved["points"] == 800
    assert saved["project"] < saved["dependent"] < saved["recheck"] < saved["rebuild"]
