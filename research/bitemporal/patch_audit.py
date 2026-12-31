"""Paired localized fact updates. Synthetic input, fixed v0 contract."""

import gc
import json
import platform
import tracemalloc
from collections import Counter
from dataclasses import replace
from hashlib import sha256
from itertools import permutations
from random import Random
from time import perf_counter_ns, thread_time_ns

from benchmark import synthetic_rule
from dated_facts import Observation
from fact_audit import DAY, D, Q
from fact_calendar import Calendar
from fact_oracle import point
from fact_patches import Patched, spans
from fact_receipt import packet, verify

SEEDS = (9411, 9412, 9413)
CASES = ("near", "apart", "wide")
METHODS = ("scan", "envelope", "groups")
DAYS = tuple(DAY + i * D for i in range(128))
STOP = DAY + 128 * D


def stream(case, seed):
    rng = Random(seed)

    def obs(k, key, start, end, value):
        return Observation(
            Q.scope, key, k, DAY + start * D, DAY + end * D, value, f"s{k}"
        )

    first = tuple(
        replace(
            synthetic_rule(rng, i, 1, 0, 128), requires=("enabled",), unless=("except",)
        )
        for i in range(4)
    )
    prefix = [
        (*first, obs(1, "enabled", 0, 128, True), obs(1, "except", 0, 128, False))
    ]
    for j in range(32):
        prefix.append((obs(2 + j, "record", 4 * j, 4 * j + 2, bool(j % 2)),))
    batches = []
    for k in range(34, 52):
        a = rng.randrange(1, 16)
        b = rng.randrange(110, 124)
        if case == "near":
            b = a + 2
        x, y = (0, 128) if case == "wide" else (a, a + 3)
        u, v = (0, 128) if case == "wide" else (b, b + 3)
        row = [
            obs(k, "enabled", x, y, rng.choice((True, False, None))),
            obs(k, "except", u, v, rng.choice((True, False, None))),
        ]
        if k % 3 == 0:
            e = synthetic_rule(rng, k % 4, k, u, v - u)
            if e.effect != "withdraw":
                e = replace(e, requires=("enabled",), unless=("except",))
            row.append(e)
        batches.append(tuple(row))
    return tuple(prefix), tuple(batches)


def prepare(method, prefix):
    if method == "rebuild":
        view = Calendar(Q, STOP, limit=0)
    elif method == "scan":
        view = Calendar(Q, STOP)
    else:
        view = Patched(Q, STOP, separate=method == "groups")
    for batch in prefix:
        view.update(*batch)
    return view


def audit(prefix, batches):
    views = {m: prepare(m, prefix) for m in (*METHODS, "rebuild")}
    scan = views["scan"]
    counts = Counter()
    frozen = []
    digest = sha256()
    for batch in batches:
        k = batch[0].recorded
        old = scan.cells(k - 1)
        counts["scan"] += len(old)
        for m in ("envelope", "groups"):
            ranges = list(spans(old, batch, separate=m == "groups"))
            counts[m] += sum(b - a for a, b, _ in ranges)
            if m == "groups":
                counts["separated"] += int(len(ranges) > 1)
        expected = scan.update(*batch)
        counts["evaluated"] += expected.evaluated
        for method in ("groups", "envelope", "rebuild"):
            report = views[method].update(*reversed(batch))
            if method == "rebuild":
                if not report.rebuilt:
                    raise AssertionError("fallback bypassed")
                report = replace(report, evaluated=expected.evaluated, rebuilt=False)
            if report != expected or views[method].cells(k) != scan.cells(k):
                raise AssertionError(("patch", method, k))
        # Canonical boundary checks cover the first and final measured windows.
        if k in (34, 51):
            raw = packet(views["groups"], k)
            frozen.append((k, raw))
            digest.update(sha256(raw).digest())
        counts["points"] += len(DAYS)
    for batch in batches:
        k = batch[0].recorded
        for d in DAYS:
            truth = point(scan.ledger, d, k)
            if any(view.read(d, k) != truth for view in views.values()):
                raise AssertionError(("point", k, d))
    for k, raw in frozen:
        if not verify(raw, scan.ledger, k) or any(
            packet(v, k) != raw for v in views.values()
        ):
            raise AssertionError(("packet", k))
    return dict(counts, sha256=digest.hexdigest())


def trial(method, prefix, batches):
    view = prepare(method, prefix)
    gc.collect()
    update, reads = [], []
    begin = thread_time_ns()
    for row in batches:
        start = perf_counter_ns()
        view.update(*row)
        update.append(perf_counter_ns() - start)
    cpu = thread_time_ns() - begin
    for i, row in enumerate(batches):
        d = DAYS[(i * 43) % 128]
        k = row[0].recorded
        start = perf_counter_ns()
        view.read(d, k)
        reads.append(perf_counter_ns() - start)
    return {"cpu": cpu, "update": update, "reads": reads}


def peak(method, prefix, batches):
    v = prepare(method, prefix)
    gc.collect()
    tracemalloc.start()
    try:
        for row in batches:
            v.update(*row)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def measure(case, seed):
    data = stream(case, seed)
    result = audit(*data)
    samples = {m: [] for m in METHODS}
    for order in permutations(METHODS):
        for m in order:
            samples[m].append(trial(m, *data))
    return {
        "case": case,
        "seed": seed,
        "python": platform.python_version(),
        "input": sha256(repr(data).encode()).hexdigest(),
        "audit": result,
        "samples": samples,
        "peak": {m: peak(m, *data) for m in METHODS},
    }


if __name__ == "__main__":
    for case in CASES:
        for seed in SEEDS:
            print(json.dumps(measure(case, seed), sort_keys=True), flush=True)
