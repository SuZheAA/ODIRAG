"""Bounded correctness, stale evidence, fallback and concurrent amendments."""

import json
from itertools import combinations, product

import pytest

from dated_facts import Ledger
from fact_oracle import point
from fact_receipt import packet, verify
from fragment_retirement import displaced
from literal_audit import DAYS, STOP, Q, rule
from literal_delta import Retiring
from suffix_retirement import Suffix, _suffix
from suffix_workload import DAY, D, engine, schedule
from test_literal_guard import history


def test_exhaustive_multiple_versions_against_daily_truth():
    intervals = tuple(combinations(range(-1, 6), 2))
    base = Ledger(Q, STOP).append(rule("s", 1, "support", -1, 5))
    for x, y in product(intervals, repeat=2):
        ledger = base.append(rule("s", 4, "oppose", *x, requires=("missing",))).append(
            rule("s", 7, "withdraw", *y)
        )
        keys = {(e.slot, e.recorded) for e in ledger.log.events}
        selected = {
            (s.rule.slot, s.rule.recorded)
            for day in DAYS
            for s in point(ledger, day, 7)[1].steps
        }
        assert _suffix(ledger, keys, 100) == displaced(ledger, keys) == keys - selected


def test_exact_budget_and_late_exhaustion_discard_all_results():
    # All dates covered twice. Both candidates hidden. One unit short fails
    # after the newer candidate has been classified, with no partial eviction.
    one = rule("s", 1, "support", 0, 4)
    ledger = (
        Ledger(Q, STOP)
        .append(one)
        .append(rule("s", 2, "oppose", 0, 4))
        .append(rule("s", 3, "withdraw", 0, 4))
    )
    keys = {(one.slot, 1), (one.slot, 2)}
    price = 2 + 2 + 3 + 1 + 4
    assert _suffix(ledger, keys, price) == keys
    for amount in range(price):
        assert _suffix(ledger, keys, amount) is None
    assert _suffix(ledger, {(one.slot, 5)}, 100) is None
    assert len(keys) == 2


@pytest.mark.parametrize("position", ["short", "prefix", "tail"])
@pytest.mark.parametrize("gap", [False, True])
def test_history_and_hidden_counterevidence(position, gap):
    v = engine(Suffix)
    ref = engine(Retiring)
    for row in schedule(position, 4, gap):
        assert v.update(*reversed(row)) == ref.update(*row)
        assert (v._polarity, v.remaining) == (ref._polarity, ref.remaining)
        if row[0].recorded == 11:
            old = packet(v, 11)
    assert v.remaining == (32 if gap else 64)
    assert old == packet(v, 11) and verify(old, ref.ledger, 11)
    assert v.read(DAY + 27 * D, 15)[1].status == ("conflict" if gap else "support")
    assert v.read(DAY + 27 * D, 14)[1].status == "support"
    assert verify(packet(v, 15), ref.ledger, 15)
    if position == "short" and gap:
        # Keep the final decision and all other evidence, remove one dissent.
        forged = json.loads(packet(v, 15))
        row = next(
            r
            for r in forged[-1]
            if json.loads(r[1])["query"]["valid"] == str(DAY + 27 * D)
        )
        body = json.loads(row[1])
        del body["steps"][
            next(
                i
                for i, s in enumerate(body["steps"])
                if s["rule"]["effect"] == "oppose"
            )
        ]
        row[1] = json.dumps(body, ensure_ascii=False, sort_keys=True)
        raw = json.dumps(
            forged, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        assert not verify(raw, ref.ledger, 15)


@pytest.mark.parametrize("limit", [7, 4096])
def test_rebuild_and_rejected_batch_do_not_corrupt_history(limit):
    v = Suffix(Q, STOP, capacity=18, limit=limit)
    ref = Retiring(Q, STOP, capacity=18, limit=limit)
    for row in history():
        assert v.update(*row) == ref.update(*row)
        with pytest.raises(ValueError):
            v.update(*row)
        assert v.remaining == ref.remaining
    for k in range(13):
        assert verify(packet(v, k), ref.ledger, k)
