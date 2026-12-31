"""Synthetic scope limits, stale proofs, source changes and budget counterexamples."""

from dataclasses import replace
from itertools import groupby

import pytest

from fact_calendar import Calendar
from fact_receipt import expected, packet
from test_fact_calendar import DAY, D, Q, event, fact

pytest.importorskip("zstandard")
from granted_receipts import open_grants, pack_grants
from sparse_receipts import pack


def history():
    view = Calendar(Q, DAY + 3 * D)
    view.update(event(), fact(1, False))
    view.update(fact(2, True, 3, 6))
    view.update(fact(3, True, source="gap-only"))
    view.update(fact(4, False, source="correction"))
    view.update(replace(event("other", tick=5), claim="another"))
    view.update(fact(6, False, source="same-value-new-source"))
    return view


def test_all_grant_masks():
    v = history()
    truths = [expected(v.ledger, k) for k in range(7)]
    for mask in range(1, 128):
        yes = {i for i in range(7) if mask & (1 << i)}
        spans = []
        for allowed, run in groupby(range(7), key=yes.__contains__):
            if allowed:
                keys = list(run)
                spans.append((keys[0], keys[-1]))
        grants = tuple(spans)
        parts = pack_grants(v, grants, 2, 100000, max_frames=7)
        read = open_grants(parts, v.ledger, grants, 2, 100000, max_frames=7)
        for k in reversed(range(7)):
            if k in yes:
                assert read(k) == truths[k]
            else:
                with pytest.raises(ValueError):
                    read(k)


def test_no_gap_decode_and_no_cross_grant_predecessor(monkeypatch):
    import granted_receipts as gr
    import zstd_history

    v = history()
    grants = ((1, 2), (4, 6))
    calls = []

    def guarded(fn):
        def invoke(obj, k, **kwargs):
            assert k in (1, 2, 4, 5, 6)
            calls.append(k)
            return fn(obj, k, **kwargs)

        return invoke

    monkeypatch.setattr(gr, "packet", guarded(packet))
    monkeypatch.setattr(gr, "expected", guarded(expected))
    parts = pack_grants(v, grants, 2, 100000, max_frames=4)
    assert calls == [1, 4, 5, 6]
    assert tuple(len(p.frames) for p in parts) == (1, 3)
    assert all(p.frames[0].startswith(b"F") for p in parts)
    read = open_grants(parts, v.ledger, grants, 2, 100000, max_frames=4)
    for i, grant in enumerate(grants):
        single = open_grants((parts[i],), v.ledger, (grant,), 2, 100000, max_frames=3)
        assert single(grant[0]) == read(grant[0])
    for corrupted in (parts[::-1], parts[:1], (parts[0], parts[0])):
        with pytest.raises(ValueError):
            open_grants(corrupted, v.ledger, grants, 2, 100000, max_frames=4)
    monkeypatch.setattr(
        zstd_history, "_restore", lambda *_: pytest.fail("decoded before authorization")
    )
    for k in (3, 0, 7, -1, True, 2.0):
        with pytest.raises(ValueError):
            read(k)


def test_dense_suffix_is_mandatory_even_if_state_never_changes():
    v = Calendar(Q, DAY + D)
    v.update(event(tick=7))
    v.update(fact(14, True, 1, 2))
    size = len(packet(v, 7))
    limit = 2 * size
    # k=8,9 fit; at k=10 the extra decimal digit requires a fresh frame.
    grants = ((7, 13),)
    with pytest.raises(ValueError):
        pack(v, 7, 13, 1, limit)
    parts = pack_grants(v, grants, 1, limit, max_frames=5)
    assert len(parts[0].frames) == 5
    read = open_grants(parts, v.ledger, grants, 1, limit, max_frames=5)
    for k in range(7, 14):
        assert read(k) == expected(v.ledger, k)
    with pytest.raises(ValueError):
        pack_grants(v, grants, 1, limit, max_frames=4)
    with pytest.raises(ValueError):
        open_grants(parts, v.ledger, grants, 1, limit, max_frames=4)


def test_huge_gap_and_infeasible_suffix_are_bounded():
    v = Calendar(Q, DAY + D)
    end = 10**30
    v.update(event())
    v.update(fact(end, True, 1, 2))
    grants = ((1, 9), (end - 9, end))
    parts = pack_grants(v, grants, 1, 100000, max_frames=2)
    read = open_grants(parts, v.ledger, grants, 1, 100000, max_frames=2)
    assert read(end) == expected(v.ledger, end)
    with pytest.raises(ValueError):
        read(end - 10)
    with pytest.raises(ValueError, match="frame cap"):
        pack_grants(v, ((1, end),), 1, len(packet(v, end)), max_frames=10)


@pytest.mark.parametrize(
    "bad",
    [
        (),
        ((0, 7),),
        ((2, 1),),
        ((1, 3), (3, 6)),
        ((4, 4), (1, 1)),
        ((0, False),),
        [(1, 2)],
        ((1,),),
    ],
)
def test_invalid_grants(bad):
    with pytest.raises(ValueError):
        pack_grants(history(), bad, 1, 100000, max_frames=10)


def test_gap_only_changes_and_still_effective_facts_are_distinct():
    grants = ((1, 2), (5, 6))

    def variant(source, override):
        view = Calendar(Q, DAY + 3 * D)
        view.update(event(), fact(1, False))
        view.update(fact(3, True, source=source))
        if override:
            view.update(fact(4, False, source="correction"))
        view.update(fact(6, False, source="confirmation"))
        return view

    changed = variant("changed-gap-source", True)
    original = variant("first-gap-source", True)
    store = pack_grants(original, grants, 2, 100000, max_frames=4)
    assert store == pack_grants(changed, grants, 2, 100000, max_frames=4)
    assert open_grants(store, changed.ledger, grants, 2, 100000, max_frames=4)(
        5
    ) == expected(changed.ledger, 5)
    live = variant("still-effective", False)
    with pytest.raises(ValueError):
        open_grants(store, live.ledger, grants, 2, 100000, max_frames=4)
    current = pack_grants(live, grants, 2, 100000, max_frames=4)
    read = open_grants(current, live.ledger, grants, 2, 100000, max_frames=4)
    assert b"still-effective" in read(5)
    with pytest.raises(ValueError):
        read(3)


def test_oracle_does_not_imply_global_optimality_for_arbitrary_prices():
    from grant_audit import oracle

    # Abstract fixed prices, not measurements. Reissuing the second target
    # prevents using it as a cheaper predecessor for the third.
    assert oracle(
        (b"x", b"x", b"x"),
        (("a", "a", "b"), (9, 9, 9), {(0, 1): 1, (0, 2): 8, (1, 2): 1}),
        2,
        3,
    ) == (11, "FWW")
