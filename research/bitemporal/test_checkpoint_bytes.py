"""Objective separation, tampering, sparse cutoffs and scope checks."""

from dataclasses import replace
from itertools import product

import lineage
import pytest
from checkpoint_bytes import package
from checkpoint_check import check
from checkpoint_plan import optimize
from checkpoint_verify import review
from model import Log
from reference import batch
from test_reference import Q, event


def long_clause():
    c = event("c")
    text = "旧版依据" * 1000
    c = replace(c, text=text, evidence=replace(c.evidence, quote=text, end=len(text)))
    return Log((event("a"), event("b"), c, event("a", 2), event("b", 2), event("c", 3)))


def test_fewer_step_references_can_mean_more_bytes():
    log = long_clause()
    proofs = [batch(log, Q, k) for k in (1, 2, 3)]
    raw, refs = package(Q, 3, proofs, 2, by_bytes=False)
    compact, size = package(Q, 3, proofs, 2, by_bytes=True)
    assert refs.full == (0, 1) and size.full == (0, 2)
    assert len(raw) > len(compact) + 10_000
    assert review(raw, refs, log, Q, 3, 2, by_bytes=False)
    assert review(compact, size, log, Q, 3, 2, by_bytes=True)
    assert not review(raw, refs, log, Q, 3, 2, by_bytes=True)
    assert not review(compact, size, log, Q, 3, 2, by_bytes=False)
    assert not review(compact, refs, log, Q, 3, 2, by_bytes=True)


def test_wire_does_not_authorize_the_log_or_query():
    log = lineage.pilot()
    q = lineage.panel()[5]
    proofs = tuple(batch(log, q, k) for k in (1, 2))
    raw, plan = package(q, 2, proofs, 1, by_bytes=True)
    assert review(raw, plan, log, q, 2, 1, by_bytes=True)
    header, first, last = raw.splitlines(keepends=True)
    for wrong in (
        raw[:-1],
        raw + b" ",
        header + last,
        header + last + first,
        header + first + first,
        raw.replace(b"pending", b"blocked"),
        raw.replace(b"oppose", b"ignore"),
    ):
        assert wrong != raw
        assert not review(wrong, plan, log, q, 2, 1, by_bytes=True)
    for altered in (
        replace(q, scope="new"),
        replace(q, complete=False),
        lineage.panel()[4],
    ):
        assert not review(raw, plan, log, altered, 2, 1, by_bytes=True)
        with pytest.raises(ValueError):
            package(altered, 2, proofs, 1, by_bytes=True)
    assert not review(raw, plan, log, q, 2, 2, by_bytes=True)
    other = Log((replace(log.events[0], version="other"), *log.events[1:]))
    assert not review(raw, plan, other, q, 2, 1, by_bytes=True)


def test_sparse_head_and_empty_history():
    k = 2**80
    log = Log((event(), replace(event("outside", k), region="other")))
    for head in (0, k - 1, k):
        proofs = (batch(log, Q, 1),) if head else ()
        wire, plan = package(Q, head, proofs, 0, by_bytes=True)
        assert review(wire, plan, log, Q, head, 0, by_bytes=True)
        assert not review(wire, plan, log, Q, head + 1, 0, by_bytes=True)
    raw, plan = package(Q, k, (), 0, by_bytes=True)
    assert not review(raw, plan, log, Q, k, 0, by_bytes=True)


def test_weighted_placements_against_exhaustive_costs():
    widths = ((3, 1), (4, 2), (3, 1), (7, 4), (2, 1))
    for costs in product(((1, 1), (3, 0), (100, 7)), repeat=5):
        for b in (0, 2, 4, 7):
            best = sum(full for full, _ in costs)
            for pattern in product((0, 1), repeat=5):
                work = price = 0
                for (_, w), (full, delta), flag in zip(
                    widths, costs, pattern, strict=True
                ):
                    price += full if flag else delta
                    work = 0 if flag else work + w
                    if work > b:
                        break
                else:
                    best = min(best, price)
            plan = optimize(widths, b, costs=costs)
            assert check(widths, b, plan, costs=costs) == best
