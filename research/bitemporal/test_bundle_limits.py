"""Independent partition enumeration, canonical packet tampering and public replay."""

import json
from dataclasses import replace
from itertools import pairwise, product

import lineage
import pytest
from bundle_catalog import panels
from bundle_frontier import by_count, threshold
from bundle_frontier import records as frontiers
from bundle_limit_audit import ROOT, records
from bundle_limit_check import check, verify_dispatch
from bundle_limits import Item, Limited, arrange, measure
from bundle_recut import previous_cuts
from bundle_recut import records as recuts
from model import Log
from reference import batch
from replay import export
from source_audit import archive
from source_bundle import FORMAT, pack


def dump(value):
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def test_small_exhaustive_against_canonical_bytes():
    # Shape-only inputs. No fictitious data goes through the real XML issuer.
    xml = {"a": '引号"\n', "b": "a\\b"}
    entries = [(str(i) * i, None) for i in range(4)]
    for keys in product(("", "a", "b", "ab"), repeat=4):
        items = [
            Item(
                len(dump(pair)) + 1,
                tuple((u, len(dump({u: xml[u]})) - 1) for u in files),
            )
            for pair, files in zip(entries, keys, strict=True)
        ]
        sizes = {}
        for stop in range(1, 5):
            for start in range(stop):
                docs = {u: xml[u] for group in keys[start:stop] for u in group}
                sizes[start, stop] = len(
                    dump(
                        {"format": FORMAT, "xml": docs, "entries": entries[start:stop]}
                    )
                )
        for cap in set(sizes.values()):
            expected = {}
            partitions = []
            for bits in product((False, True), repeat=3):
                cuts = [0] + [i for i, b in enumerate(bits, 1) if b] + [4]
                parts = [sizes[a, b] for a, b in pairwise(cuts)]
                if max(parts) <= cap:
                    partitions.append((sum(parts), cuts))
                    k = len(parts)
                    expected[k] = min(expected.get(k, sum(parts)), sum(parts))
            assert by_count(sizes, 4, cap) == expected
            if not expected:
                continue
            for fee in {0, 19, threshold(expected)}:
                view = Limited(cap, fee=fee)
                for item in items:
                    view.append(item)
                ends, prices = view.plan()
                assert check(sizes, 4, cap, ends, prices, fee=fee)
                if not fee:
                    assert previous_cuts(prices, sizes, cap) == {
                        j
                        for value, cuts in partitions
                        if value == min(expected.values())
                        for j in cuts
                    }
                assert prices[-1] == min(
                    total + k * fee for k, total in expected.items()
                )


def test_public_catalog_sweeps():
    for runner, name in (
        (records, "limits"),
        (frontiers, "frontier"),
        (recuts, "recut"),
    ):
        saved = (ROOT / f"20261229-bundle-{name}.jsonl").read_text().splitlines()
        assert list(runner()) == list(map(json.loads, saved))


def test_vat_dispatch_under_price_and_content_mutation():
    name, order, log, req, wires = next(panels())
    assert (name, order) == ("vat", "cutoff")
    cap = 26966
    args = log, req, wires, archive(), cap
    ends, prices, packets = arrange(*args)
    assert ends == (1, 5, 6) and prices[-1] == 54200
    assert all(len(x) <= cap for x in packets)
    assert verify_dispatch(*args, ends, prices, packets)
    assert not verify_dispatch(*args, ends, prices, packets[::-1])
    assert not verify_dispatch(*args, ends, prices, packets[:-1])
    assert not verify_dispatch(*args, (True, 5, 6), prices, packets)
    assert not verify_dispatch(*args, ends, (0, prices[1] + 1, *prices[2:]), packets)
    assert not verify_dispatch(*args, ends, prices, packets, fee=1)
    assert not verify_dispatch(*args, ends, prices, (*packets[:2], packets[2] + b" "))
    with pytest.raises(ValueError, match="scope"):
        arrange(
            log, ((replace(req[0][0], scope="other"), 0), *req[1:]), wires, args[3], cap
        )


def test_late_footnote_repeated_requests_and_atomic_cap():
    docs = archive()
    events = lineage.pilot().events
    log = Log((*events[1:], replace(events[0], recorded=3)))
    q = lineage.panel()[7]
    old, now = (export(batch(log, q, k)) for k in (2, 3))
    with pytest.raises(ValueError, match="not admitted"):
        arrange(log, ((q, 2), (q, 3)), (old, now), docs, 10**6)
    request = q, 3
    one = pack(log, (request,), (now,), docs)
    req, wires = (request,) * 2, (now,) * 2
    both = pack(log, req, wires, docs)
    assert len(one) < len(both) < 2 * len(one)
    assert len(json.loads(one)["xml"]) == 2
    for cap, count in ((len(one), 2), (len(both) - 1, 2), (len(both), 1)):
        args = log, req, wires, docs, cap
        out = arrange(*args, fee=13)
        assert len(out[-1]) == count
        assert verify_dispatch(*args, *out, fee=13)
    stream = Limited(len(one) - 1)
    empty = pack(log, ((q, 0),), (export(batch(log, q, 0)),), docs)
    stream.append(measure(empty, log, (q, 0)))
    before = stream.plan()
    with pytest.raises(ValueError, match="exceeds"):
        stream.append(measure(one, log, request))
    assert before == stream.plan()
    with pytest.raises(ValueError):
        measure(one + b" ", log, request)
    with pytest.raises(ValueError):
        arrange(log, req, wires, {lineage.NEW.url: docs[lineage.NEW.url]}, 10**6)


def test_wage_packet_fee_breakpoint():
    _, _, log, req, wires = next(p for p in panels() if p[:2] == ("wages", "cutoff"))
    docs = archive()
    args = log, req, wires, docs, 67260
    for fee in (0, 19620, 19621, 19622):
        ends, prices, packets = arrange(*args, fee=fee)
        assert prices[-1] == min(114019 + 3 * fee, 133640 + 2 * fee)
        assert prices[-1] == sum(map(len, packets)) + fee * len(ends)
        assert all(len(x) <= args[-1] for x in packets)
        if fee != 19621:
            assert len(ends) == (3 if fee < 19621 else 2)
    for bad in (True, 0.1, -1):
        with pytest.raises(ValueError):
            Limited(bad)
        with pytest.raises(ValueError):
            Limited(1, fee=bad)
