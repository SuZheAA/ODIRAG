"""Developer replay of public XML against sparse simulated ingestion times."""

import json
from dataclasses import replace
from hashlib import sha256
from itertools import product

from apprentice_text import documents as worker_docs
from checkpoint_bytes import _dump
from fact_archive import choose
from fact_calendar import Calendar
from fact_oracle import point
from fact_patches import Patched
from fact_public import D, Q, apprentice
from fact_receipt import expected, packet
from sick_versions import QUERY, SPARSE, documents
from sparse_receipts import boundaries, open_span, pack
from zstd_history import admit, candidates

TICKS = (2, 5, 9, 10, 16, 23, 31)
ORDERS = (tuple(range(7)), tuple(reversed(range(7))), (6, 0, 3, 5, 1, 4, 2))


def workloads():
    docs = documents(SPARSE)
    for order in ORDERS:
        batches = tuple(
            (SPARSE[i].rule(k, docs[SPARSE[i].url]),)
            for k, i in zip(TICKS, order, strict=True)
        )
        yield "ssp-" + "".join(map(str, order)), QUERY, SPARSE[-1].stop, batches, docs

    # A no-gap control with exactly the same official versions.
    yield "ssp-dense", QUERY, SPARSE[-1].stop, tuple(
        (pin.rule(k, docs[pin.url]),) for k, pin in enumerate(SPARSE, 1)
    ), docs

    for order in ((0, 1), (1, 0)):
        batches = tuple(
            tuple(replace(e, recorded=k) for e in group)
            for k, group in zip(TICKS[1:], apprentice(order), strict=True)
        )
        yield f"worker-{order[0]}", Q, Q.valid + 9 * D, batches, worker_docs()


def replay(q, stop, batches, docs):
    view = Patched(q, stop)
    fallback = Calendar(q, stop, limit=0)
    saved = {}
    for group in batches:
        k = group[0].recorded
        result = view.update(*group)
        full = fallback.update(*reversed(group))
        if (
            not full.rebuilt
            or result != replace(full, rebuilt=False, evaluated=result.evaluated)
            or view.cells(k) != fallback.cells(k)
        ):
            raise AssertionError(("impact", k))
        saved[k] = packet(view, k, documents=docs)
    for k, raw in saved.items():
        if raw != packet(view, k, documents=docs):
            raise AssertionError(("historical mutation", k))
    return view, fallback


def exhaustive(pairs, cuts, sizes, depth, limit):
    # Inspect every requested k directly, including gaps and digit transitions.
    best = None
    for tail in product((0, 1), repeat=len(cuts) - 1):
        flags = (0,) + tail
        cost = sum(len(pair[flag]) for pair, flag in zip(pairs, flags, strict=True))
        work = emitted = 0
        for k, size in enumerate(sizes):
            if k in cuts:
                delta = flags[cuts.index(k)]
                work = work + 1 if delta else 0
                emitted = emitted + size if delta else size
            if work > depth or emitted + (0 if k in cuts else size) > limit:
                break
        else:
            best = cost if best is None else min(best, cost)
    return best


def run(name, q, stop, batches, docs):
    view, fallback = replay(q, stop, batches, docs)
    hi = view.ledger.head
    dense = tuple(range(hi + 1))
    truth = tuple(expected(view.ledger, k, documents=docs) for k in dense)
    days = (stop - q.valid).days
    for k in dense:
        if packet(view, k, documents=docs) != truth[k]:
            raise AssertionError(("canonical bytes", name, k))
        for i in range(days):
            day = q.valid + i * D
            value = point(view.ledger, day, k)
            if view.read(day, k) != value or fallback.read(day, k) != value:
                raise AssertionError(("point", name, k, i))
    # An exhaustive byte-based control ignores only the requested outer cutoff.
    normalized = []
    for raw in truth:
        obj = json.loads(raw)
        obj[2] = 0
        normalized.append(_dump(obj))
    starts = tuple(
        i for i, row in enumerate(normalized) if not i or row != normalized[i - 1]
    )
    cuts = boundaries(view.ledger, 0, hi)
    if starts != cuts:
        raise AssertionError(("unexpected redundant or missing tick", cuts, starts))
    sizes = tuple(map(len, truth))
    pairs = candidates(truth)["whole"]
    subset = candidates(truth[i] for i in starts)["whole"]
    reserve = max((s for i, s in enumerate(sizes) if i not in starts), default=0)
    cases = []
    for depth in (0, 1, 2, 4):
        limit = 3 * max(sizes)
        base = choose(pairs, depth, sizes=sizes, byte_limit=limit)
        dense_read = admit(base, depth, pairs, truth, byte_limit=limit)
        small = pack(view, 0, hi, depth, limit, documents=docs)
        read = open_span(small, view.ledger, 0, hi, depth, limit, documents=docs)
        if not reserve and small != base:
            raise AssertionError("no-gap control")
        peak = 0
        for k in reversed(dense):
            raw = read(k)
            if raw != truth[k] or raw != dense_read(k):
                raise AssertionError(("incorrect reissue", k))
            j = max(i for i, c in enumerate(cuts) if c <= k)
            start = max(i for i in small.plan.full if i <= j)
            cost = sum(sizes[c] for c in cuts[start : j + 1]) + (
                len(raw) if cuts[j] != k else 0
            )
            if cost > limit or j - start > depth:
                raise AssertionError(("budget", k))
            peak = max(peak, cost)
        uniform = choose(
            subset,
            depth,
            sizes=tuple(sizes[i] for i in starts),
            byte_limit=limit - reserve,
        )
        uniform_price = sum(map(len, uniform.frames))
        price = sum(map(len, small.frames))
        if price > uniform_price or price != exhaustive(
            subset, starts, sizes, depth, limit
        ):
            raise AssertionError(("price", name, depth))
        cases.append(
            {
                "depth": depth,
                "limit": limit,
                "peak": peak,
                "dense": sum(map(len, base.frames)),
                "sparse": price,
                "uniform": uniform_price,
                "full": small.plan.full,
                "dual": small.plan.dual,
            }
        )
    return {
        "case": name,
        "days": days,
        "cuts": cuts,
        "sizes": sizes,
        "sha256": [sha256(t).hexdigest() for t in truth],
        "plans": cases,
    }


if __name__ == "__main__":
    for args in workloads():
        print(json.dumps(run(*args), sort_keys=True), flush=True)
