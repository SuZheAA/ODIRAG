"""Bounded mixed-load differential replay and ablation, using synthetic facts."""

import gc
import json
import platform
import tracemalloc
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from random import Random
from time import perf_counter_ns, thread_time_ns

from benchmark import DAY, quantiles, synthetic_rule
from dated_facts import Ledger, Observation
from fact_calendar import Calendar
from fact_oracle import point
from fact_receipt import packet, verify
from model import Query

Q = Query("A", "grant", DAY, (), "dev/subject-A", True)
D = timedelta(days=1)
DAYS = tuple(DAY + i * D for i in range(32))
STOP = DAY + 32 * D
SEEDS = (8301, 8302, 8303)
CASES = ("sparse", "fanout", "fragment")
METHODS = ("rebuild", "recheck", "dependent", "project")


def inputs(case, seed):
    rng = Random(seed)

    def rule(slot, k, a, width):
        e = synthetic_rule(rng, slot, k, a, width)
        if e.effect == "withdraw":
            return e
        key = "common" if case == "fanout" else f"f{slot}"
        return replace(e, requires=(key,), unless=("exception",))

    def fact(k, key, a, width):
        return Observation(
            Q.scope,
            key,
            k,
            DAY + a * D,
            DAY + (a + width) * D,
            rng.choice((True, False, None)),
            f"source-{k}",
        )

    stream = [
        tuple(rule(i, 1, 0, 32) for i in range(12)) + (fact(1, "exception", 0, 32),)
    ]
    for k in range(2, 25):
        slot = rng.randrange(12)
        a, width = 0, 32
        if case == "fragment" or k % 5 == 0:
            width = rng.randrange(1, 7)
            a = rng.randrange(33 - width)
        key = "common" if case == "fanout" else f"f{slot}"
        row = [fact(k, key, a, width)]
        if k % 4 == 0:
            row.append(rule(slot, k, 0, 32))
        if k % 6 == 0:
            row.append(fact(k, "exception", 0, 32))
        stream.append(tuple(row))
    return tuple(stream)


def engine(method):
    return (
        Calendar(Q, STOP, limit=0)
        if method == "rebuild"
        else Calendar(Q, STOP, mode=method)
    )


def expand(regions):
    return [d for d in DAYS if any(a <= d < b for a, b in regions)]


def audit(stream):
    ledger = Ledger(Q, STOP)
    for group in stream:
        ledger = ledger.append(*group)
    views = {m: engine(m) for m in METHODS}
    counts = Counter()
    digest = sha256()
    saved = []
    for k in range(len(stream) + 1):
        target = [point(ledger, d, k) for d in DAYS]
        if k:
            old = saved[-1]
            obs = [d for d, x, y in zip(DAYS, old, target, strict=True) if x[0] != y[0]]
            steps = [
                d
                for d, x, y in zip(DAYS, old, target, strict=True)
                if x[1].steps != y[1].steps
            ]
            verdict = [
                d
                for d, x, y in zip(DAYS, old, target, strict=True)
                if x[1].status != y[1].status
            ]
            counts.update(
                observations=len(obs), steps=len(steps), decisions=len(verdict)
            )
            for m, v in views.items():
                report = v.update(*stream[k - 1])
                if (
                    expand(report.observations),
                    expand(report.steps),
                    expand(report.decisions),
                ) != (obs, steps, verdict) or report.rebuilt != (m == "rebuild"):
                    raise AssertionError(("impact", m, k))
                counts[m] += report.evaluated
        saved.append(target)
        raw = packet(views["project"], k)
        if not verify(raw, ledger, k):
            raise AssertionError(("certificate", k))
        digest.update(sha256(raw).digest())
        counts.update(cells=len(views["project"].cells(k)), points=len(target))
        for m, v in views.items():
            if [v.read(d, k) for d in DAYS] != target or v.cells(k) != views[
                "project"
            ].cells(k):
                raise AssertionError(("joint", m, k))
    for m, v in views.items():
        history = sha256()
        for k, target in enumerate(saved):
            if [v.read(d, k) for d in DAYS] != target:
                raise AssertionError(("history", m, k))
            history.update(sha256(packet(v, k)).digest())
        if history.digest() != digest.digest():
            raise AssertionError(("history certificate", m))
    return dict(counts, sha256=digest.hexdigest())


def timing(stream, m):
    gc.collect()
    v = engine(m)
    update = []
    begin = thread_time_ns()
    for group in stream:
        start = perf_counter_ns()
        v.update(*group)
        update.append(perf_counter_ns() - start)
    cpu = thread_time_ns() - begin
    reads = []
    for k in range(len(stream) + 1):
        day = DAYS[k * 7 % len(DAYS)]
        start = perf_counter_ns()
        v.read(day, k)
        reads.append(perf_counter_ns() - start)
    return {"cpu": cpu, "update": update, "reads": reads}


def memory(stream, m):
    gc.collect()
    tracemalloc.start()
    try:
        v = engine(m)
        for group in stream:
            v.update(*group)
        gc.collect()
        return tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()


def measure(case, seed):
    stream = inputs(case, seed)
    identity = sha256(repr(stream).encode()).hexdigest()
    reference = audit(stream)
    samples = {m: [] for m in METHODS}
    for i in range(len(METHODS)):
        for m in METHODS[i:] + METHODS[:i]:
            samples[m].append(timing(stream, m))
    return {
        "case": case,
        "seed": seed,
        "python": platform.python_version(),
        "input_sha256": identity,
        "audit": reference,
        "samples": samples,
        "memory": {m: memory(stream, m) for m in METHODS},
    }


def summarize(samples, key):
    return quantiles([x for r in samples for x in r[key]])


if __name__ == "__main__":
    for case in CASES:
        for seed in SEEDS:
            print(json.dumps(measure(case, seed), sort_keys=True), flush=True)
