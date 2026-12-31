"""Safety checks and paired measurements. Never require a timing win."""

import json
from dataclasses import FrozenInstanceError, replace
from hashlib import sha256

import pytest
from rank_check import binding, check_rank, encode
from rank_transfer import prepare, reuse, transfer
from transfer_bench import LIMIT, METHODS, ROUNDS, resolve, trials
from transfer_report import read, summarize


def test_frozen_registration_and_price_mismatch():
    t = next(trials())
    assert prepare(t.payload + b" ", t.prior) is None
    mutable = dict(t.prior[3])
    registered = prepare(t.payload, (*t.prior[:3], mutable, t.prior[4]))
    assert registered is not None
    with pytest.raises(FrozenInstanceError):
        registered.targets = ()
    mutable[next(iter(mutable))] += 1
    assert reuse(registered, (*t.current[:3], mutable, t.current[4])) is None
    assert reuse(registered, t.current) == transfer(t.payload, t.prior, t.current)


def test_malicious_proposal_and_current_proof_corruption():
    t = next(trials())
    original = prepare(t.payload, t.prior)
    data = json.loads(t.payload)
    data[2][0][1].pop()
    damaged = replace(original, payload=encode(data))
    assert reuse(damaged, t.current) is None
    assert resolve("prepared", t, damaged) == resolve("cold", t, None)
    # Last row was not used by the original bound, but it must still verify.
    wires = t.current[2]
    with pytest.raises(ValueError, match="unverified"):
        reuse(
            original, (*t.current[:2], (*wires[:-1], wires[-1] + " "), *t.current[3:])
        )


def test_registered_projection_does_not_transfer_to_cheaper_case():
    runs = trials()
    earlier = next(runs)
    later = next(runs)
    assert (
        reuse(prepare(earlier.payload, earlier.prior), earlier.current) == later.payload
    )
    cache = prepare(later.payload, later.prior)
    assert reuse(cache, later.current) is None
    status, packet, nodes = resolve("prepared", later, cache)
    assert status == check_rank(packet, *later.current) == "better"
    assert nodes > 0


def test_archived_outcomes_and_rotated_order():
    rows = list(read())
    assert len(rows) == 17
    for row, t in zip(rows, trials(), strict=True):
        assert row["name"] == t.name and row["expected"] == t.expected
        assert row["prior_sha256"] == sha256(t.payload).hexdigest()
        assert row["current_binding"] == binding(*t.current[2:])
        assert len(row["rounds"]) == ROUNDS
        for i, sample in enumerate(row["rounds"]):
            start = i % len(METHODS)
            assert (
                tuple(m for m in sample if m != "setup")
                == METHODS[start:] + METHODS[:start]
            )
            assert all(wall > 0 and cpu > 0 for wall, cpu in sample.values())
        cache = prepare(t.payload, t.prior)
        for method in METHODS:
            stored = row["results"][method]
            status, packet, nodes = resolve(method, t, cache)
            assert stored["status"] == status and stored["nodes"] == nodes
            assert stored["bytes"] == len(packet or b"")
            if packet is None:
                assert status == "open" and nodes == LIMIT and stored["digest"] is None
            else:
                assert check_rank(packet, *t.current) == t.expected == status
                assert stored["digest"] == sha256(packet).hexdigest()
        report = summarize(row)
        if row["results"]["cold"]["status"] == "open":
            assert report["paired_wins"] is None
        else:
            assert 0 <= report["paired_wins"] <= ROUNDS
