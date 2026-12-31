"""Check a subset recurrence by actual reordering of small ground updates."""

import json
from fractions import Fraction
from itertools import permutations, product
from math import factorial
from pathlib import Path

import pytest
from crossing_orders import quiet_fraction, records


def exhaustive(old, new):
    slots = sorted(old.keys() | new.keys())
    votes = set(old.values())
    quiet = 0
    for order in permutations(slots):
        current = old.copy()
        for key in order:
            if key in new:
                current[key] = new[key]
            else:
                current.pop(key, None)
            if set(current.values()) != votes:
                break
        else:
            quiet += 1
    return Fraction(quiet, factorial(len(slots)))


def test_all_four_slot_transitions_with_two_vote_keys():
    states = [
        {i: v for i, v in enumerate(cells) if v is not None}
        for cells in product((None, "A", "B"), repeat=4)
    ]
    for before, after in product(states, repeat=2):
        assert quiet_fraction(before, after) == exhaustive(before, after)


def test_cycle_can_force_transient_crossings_despite_identical_endpoint_counts():
    assert quiet_fraction({0: "A", 1: "B"}, {0: "B", 1: "A"}) == 0
    assert quiet_fraction({0: "A"}, {1: "A"}) == Fraction(1, 2)
    assert quiet_fraction({0: "A"}, {1: "A", 2: "A"}) == Fraction(2, 3)
    with pytest.raises(ValueError):
        quiet_fraction(dict.fromkeys(range(6), "A"), dict.fromkeys(range(6, 12), "A"))


def test_order_archive_and_timed_streams_agree():
    root = Path(__file__).parent / "results"
    saved = (root / "20261228-crossings.jsonl").read_text().splitlines()
    timings = (root / "20261228-counted.jsonl").read_text().splitlines()[1:]
    rows = list(records())
    assert rows == list(map(json.loads, saved))
    for row, run in zip(rows, map(json.loads, timings), strict=True):
        assert row["input_sha256"] == run["input_sha256"]
        audit, counts = run["audit"], row["counts"]
        assert counts["forward_quiet"] == audit["stale_if_crossing_only"]
        assert counts["touched"] == audit["affected"]
        assert audit["affected"] - audit["decisions"] == audit["stale_if_status_only"]
