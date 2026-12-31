"""Independent small covers, history counterexamples and scoped public XML replay."""

from dataclasses import replace
from itertools import permutations, product

import lineage
import pytest
from certificate import verify
from checkpoint_audit import encode, stats
from checkpoint_check import Plan, check
from checkpoint_plan import optimize
from checkpoints import Checkpoints, restore
from policy_pilot import SOURCES, queries
from reference import batch
from replay import export
from source_audit import archive
from source_receipt import issue, verify_receipt
from test_reference import Q, event
from wage_check import receipt, verify_chain
from wage_panel import WagePanel


def brute(widths, budget):
    best = sum(s for s, _ in widths)
    for mask in range(1 << len(widths)):
        replay = price = 0
        for j, (size, writes) in enumerate(widths):
            if mask & (1 << j):
                price += size
                replay = 0
            else:
                price += writes
                replay += writes
                if replay > budget:
                    break
        else:
            best = min(best, price)
    return best


def test_exhaustive_cover_prices():
    # Abstract width vectors, including some the current v0 engine cannot emit.
    for n in range(6):
        for widths in product(((1, 1), (3, 1), (3, 2), (4, 3)), repeat=n):
            for b in (0, 1, 2, 4, 9):
                assert check(widths, b, optimize(widths, b)) == brute(widths, b)


def test_greedy_is_not_optimal_even_if_every_verdict_survives():
    view = Checkpoints((Q,), budget=2)
    past = []
    for k, keys in enumerate(("abc", "ab", "c"), 1):
        view.update(*(event(key, k) for key in keys))
        past.append(batch(view.log, Q, k))
    assert stats(view._history[0], 2) == (8, 2)
    row, widths, plan, price = encode(past, 2)
    assert widths == ((3, 3), (3, 2), (3, 1))
    assert price == 7 == check(widths, 2, plan)
    for p in past:
        assert p.status == "support"
        assert restore(row, Q, p.cutoff) == view.proof(0, p.cutoff) == p
    # The proof of minimal reference count cannot authenticate a corrupted frame.
    bad = row[:-1] + [replace(row[-1], payload=())]
    assert not verify(export(restore(bad, Q, 3)), view.log, Q, 3)


def test_bad_placements_and_dual_mutations():
    widths = ((3, 3), (3, 2), (3, 1))
    valid = Plan((0, 1), ((1, 3, 1),))
    assert check(widths, 2, valid) == 7
    for chosen in (
        (),
        (0,),
        (1,),
        (0, 2),
        (0, 0, 1),
        (1, 0),
        (False, 1),
        (-1, 1),
        (0, 3),
    ):
        assert check(widths, 2, replace(valid, full=chosen)) is None
    for dual in (
        (),
        ((1, 2, 1),),
        ((1, 3, True),),
        ((0, 3, 1),),
        ((1, 3, 2),),
        ((-1, 3, 1),),
        ((1, 4, 1),),
        ((1, 3, -1),),
    ):
        assert check(widths, 2, replace(valid, dual=dual)) is None
    # Matching objectives alone do not establish feasible dual capacity.
    assert check(widths, 2, Plan((0, 2), ((1, 3, 2),))) is None
    for b in (-1, 0.5, False):
        assert check(widths, b, valid) is None
        with pytest.raises(ValueError):
            Checkpoints((Q,), budget=b)
        with pytest.raises(ValueError):
            optimize(widths, b)


@pytest.mark.parametrize("budget", [0, 1, 4, 16])
def test_sparse_overwrite_withdraw_and_invalid_batch(budget):
    k = 2**80
    panel = (Q, Q, replace(Q, complete=False), replace(Q, region="elsewhere"))
    view = Checkpoints(panel, budget=budget)
    view.update(event("a"), event("b"))
    view.update(event("a", k, "withdraw"))
    view.update(event("a", k + 3, "oppose", unless=("waiver",)))
    view.update(*(event(str(i), k + 9, "oppose") for i in range(17)))
    view.update(event("a", k + 10, "oppose"))
    with pytest.raises(ValueError):
        view.update(event("a", k + 11), event("a", k + 11))
    with pytest.raises(ValueError):
        view.proof(0, k + 11)
    with pytest.raises(IndexError):
        view.proof(False)
    assert view.proof(0, k).status == "support"
    assert view.proof(0, k + 4).status == "unknown"
    assert view.proof(0).status == "conflict"
    for i, q in enumerate(panel):
        stats(view._history[i], budget)
        for t in (0, 1, k - 1, k, k + 2, k + 3, k + 8, k + 9, k + 10):
            assert view.proof(i, t) == batch(view.log, q, t)


def test_public_partial_delta_and_counter_source():
    docs = archive()
    log, panel = lineage.pilot(), lineage.panel()
    view = Checkpoints(panel, budget=1)
    view.update(log.events[0])
    view.update(*log.events[1:])
    for i in (3, 4, 5):
        row = view._history[i]
        assert stats(row, 1) == (2, 1)
        q = panel[i]
        wire = export(view.proof(i, 2))
        assert wire == export(batch(log, q, 2))
        packet = issue(wire, log, q, 2, docs)
        assert verify_receipt(packet, wire, log, q, 2, docs)
        assert not verify_receipt(
            packet, wire, log, q, 2, {lineage.NEW.url: docs[lineage.NEW.url]}
        )
        assert not verify(
            export(replace(view.proof(i), steps=row[-1].payload)), log, q, 2
        )


def test_wage_all_order_receipts():
    docs = archive()
    panel = queries()
    for order in permutations(SOURCES):
        adapter = WagePanel(panel)
        view = Checkpoints(panel, budget=4)
        for row in order:
            adapter.admit(row.instrument, docs[row.url])
            view.update(adapter.log.events[-1])
        for k in range(4):
            prefix = tuple(s.instrument for s in order[:k])
            present = {s.url: docs[s.url] for s in order[:k]}
            for i, q in enumerate(panel):
                packet = receipt(export(adapter.proof(i, k)), prefix, q, present)
                assert verify_chain(
                    packet, export(view.proof(i, k)), prefix, q, present
                )
