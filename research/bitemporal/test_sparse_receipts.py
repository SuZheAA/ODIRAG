"""Independent restart checks, real versions and stale cross-cut counterexamples."""

import json
from dataclasses import replace
from itertools import product

import pytest

from checkpoint_check import Plan, check
from checkpoint_plan import optimize
from fact_calendar import Calendar
from fact_receipt import expected, packet, verify
from sick_versions import QUERY, SPARSE, documents
from test_fact_calendar import DAY, D, Q, event, fact


def test_nonmonotone_terminal_exhaustive():
    # A charge can disappear at the next target. Old constraints still bind.
    costs = ((6, 1), (3, 1), (2, 2), (4, 1))
    widths = ((1, 1),) * 4
    for sizes in product((1, 3), repeat=4):
        for terminal in product((0, 1, 3), repeat=4):
            possibilities = []
            for flags in product((0, 1), repeat=3):
                cost = work = emitted = max_work = peak = 0
                for i, delta in enumerate((0,) + flags):
                    cost += costs[i][delta]
                    work = work + 1 if delta else 0
                    emitted = emitted + sizes[i] if delta else sizes[i]
                    peak = max(peak, emitted + terminal[i])
                    max_work = max(max_work, work)
                possibilities.append((max_work, peak, cost))
            for b, r in product((0, 1, 3), (6, 7, 9)):
                opts = {
                    "costs": costs,
                    "sizes": sizes,
                    "byte_limit": r,
                    "terminal": terminal,
                }
                plan = optimize(widths, b, **opts)
                assert check(widths, b, plan, **opts) == min(
                    c for w, t, c in possibilities if w <= b and t <= r
                )


def test_surcharge_can_drop_but_not_erase_a_required_checkpoint():
    widths = ((2, 1),) * 3
    opts = {"sizes": (2, 2, 2), "byte_limit": 6, "terminal": (0, 3, 0)}
    plan = optimize(widths, 2, **opts)
    assert plan.full == (0, 1)
    assert check(widths, 2, plan, **opts) == 5
    # The earlier target forces a restart, the last one alone does not.
    assert check(widths, 2, Plan((0, 1), ((0, 1, 1), (1, 3, 1))), **opts) is None
    for bad in ((1,), (-1, 0, 0), (True, 0, 0), (0, 5, 0)):
        opts["terminal"] = bad
        with pytest.raises(ValueError):
            optimize(widths, 2, **opts)
        assert check(widths, 2, plan, **opts) is None


def test_equal_wording_and_changed_reference():
    docs = documents(SPARSE)
    view = Calendar(QUERY, SPARSE[-1].stop)
    for i, pin in enumerate(SPARSE, 1):
        view.update(pin.rule(i, docs[pin.url]))
        if i > 1:
            assert SPARSE[i - 2].stop == pin.start
        assert view.read(pin.start, i - 1)[1].status == "unknown"
        p = view.read(pin.start, i)[1]
        assert p.status == ("support" if i == 1 else "oppose")
        assert p.steps[0].rule.version == str(pin.start)
    a, b, c = SPARSE[-3:]
    assert a.phrase == b.phrase == "the Schedule"
    assert c.phrase == "Schedule 1"
    raw = packet(view, 7, documents=docs)
    assert verify(raw, view.ledger, 7, documents=docs)
    assert not verify(raw, view.ledger, 7, documents={**docs, a.url: docs[b.url]})


def test_unrelated_rule_and_source_only_events_break_relabeling():
    pytest.importorskip("zstandard")
    from sparse_receipts import boundaries, open_span, pack

    view = Calendar(Q, DAY + 3 * D)
    view.update(event(), fact(1, False))
    view.update(replace(event("other", tick=10), claim="unrelated"))
    view.update(fact(13, False, source="corrected"))
    view.update(fact(23, True))
    assert boundaries(view.ledger, 3, 19) == (3, 10, 13)
    store = pack(view, 3, 19, 2, 100000)
    read = open_span(store, view.ledger, 3, 19, 2, 100000)
    for k in range(3, 20):
        assert read(k) == expected(view.ledger, k)
    for k in (2, 20, False, 10.0):
        with pytest.raises(ValueError):
            read(k)
    for k in (10, 13):
        stale = json.loads(read(k - 1))
        stale[2] = k
        forged = json.dumps(
            stale, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        assert view.read(DAY, k - 1)[1].status == view.read(DAY, k)[1].status
        assert not verify(forged, view.ledger, k)
    with pytest.raises(ValueError):
        open_span(
            replace(store, frames=store.frames[:-1]), view.ledger, 3, 19, 2, 100000
        )


def test_decimal_growth_and_very_large_gap():
    pytest.importorskip("zstandard")
    from sparse_receipts import open_span, pack

    end = 10**30
    view = Calendar(Q, DAY + D)
    view.update(event(tick=9))
    view.update(fact(end + 1, True))
    limit = len(packet(view, 9)) + len(packet(view, end))
    store = pack(view, 9, end, 0, limit)
    assert len(store.frames) == 1
    read = open_span(store, view.ledger, 9, end, 0, limit)
    assert read(10) == expected(view.ledger, 10)
    assert read(end) == expected(view.ledger, end)
    with pytest.raises(ValueError):
        open_span(store, view.ledger, 9, end, 0, limit - 1)
    with pytest.raises(ValueError):
        pack(view, 9, end, 0, limit - 1)
    with pytest.raises(ValueError):
        pack(view, True, end, 0, limit)
