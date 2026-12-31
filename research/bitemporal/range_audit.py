"""CPU-only comparison of point panels and complete date-window maintenance."""

import argparse
import gc
import itertools
import json
import platform
import tracemalloc
from collections import Counter
from datetime import timedelta
from hashlib import sha256
from random import Random
from time import perf_counter_ns

from benchmark import DAY, quantiles, synthetic_rule
from incremental import Indexed
from model import Log, Query
from proof_ranges import LocalRanges, Ranges
from range_certificate import packet, verify_range
from reference import batch

WIDTH = 96
STOP = DAY + timedelta(days=WIDTH)
PANEL = tuple(
    Query(
        "A", "grant", DAY + timedelta(days=i), (("eligible", True),), "range-dev", True
    )
    for i in range(WIDTH)
)
METHODS = ("days", "ranges", "rebuild")
CASES = ("broad", "fragment", "reset")
SEEDS = (7, 9803, 20261226)


def inputs(case, seed):
    rng = Random(seed)
    stream = [tuple(synthetic_rule(rng, s, 1, 0, WIDTH) for s in range(6))]
    for k in range(2, 26):
        full = case == "broad" or (case == "reset" and (k - 1) % 6 == 0)
        n = 6 if full else 1 + (k % 3 == 0)
        slots = rng.sample(range(6), n)
        events = []
        for slot in slots:
            width = WIDTH if full else rng.randrange(1, 9)
            start = rng.randrange(WIDTH - width + 1)
            events.append(synthetic_rule(rng, slot, k, start, width))
        stream.append(tuple(events))
    return stream


class Runner:
    def __init__(self, name):
        self.daily = name == "days"
        engine = LocalRanges if name == "local" else Ranges
        self.engine = (
            Indexed(PANEL)
            if self.daily
            else engine(PANEL[0], STOP, split_limit=0 if name == "rebuild" else 4096)
        )

    def proof(self, i, k=None):
        return self.engine.proof(i if self.daily else PANEL[i].valid, k)


def materialize(regions):
    return tuple(
        i for i, q in enumerate(PANEL) if any(a <= q.valid < b for a, b in regions)
    )


def audit(stream, methods=METHODS):
    frozen = Log(tuple(e for group in stream for e in group))
    runs = {name: Runner(name) for name in methods}
    digest = sha256()
    stats = Counter()
    prev = [batch(frozen, q, 0) for q in PANEL]
    past = [prev]
    for delta in stream:
        k = delta[0].recorded
        truth = [batch(frozen, q, k) for q in PANEL]
        past.append(truth)
        changed = tuple(i for i, p in enumerate(truth) if p.steps != prev[i].steps)
        decisions = tuple(i for i, p in enumerate(truth) if p.status != prev[i].status)
        boundaries = [
            q.query.valid
            for i, q in enumerate(truth)
            if i == 0 or q.steps != truth[i - 1].steps
        ]
        stats["runs"] += len(boundaries)
        stats["snapshots"] += WIDTH
        stats["verdict_only_omissions"] += sum(
            1
            for a, b in itertools.pairwise(truth)
            if a.steps != b.steps and a.status == b.status
        )
        stats["affected"] += len(changed)
        stats["decisions"] += len(decisions)
        if truth[0].steps == truth[-1].steps and len(boundaries) > 1:
            stats["endpoint_failures"] += 1
        for name, runner in runs.items():
            report = runner.engine.update(*delta)
            stats[name] += report.evaluated
            if runner.daily:
                impact = report.affected, report.decisions
            else:
                if [
                    r.start for r in runner.engine.runs()
                ] != boundaries or report.rebuilt != (name == "rebuild"):
                    raise AssertionError(("partition", name, k))
                impact = materialize(report.affected), materialize(report.decisions)
            if impact != (changed, decisions) or any(
                runner.proof(i) != p for i, p in enumerate(truth)
            ):
                raise AssertionError(("current", name, k))
        prev = truth
    for k, truth in enumerate(past):
        for runner in runs.values():
            if any(runner.proof(i, k) != p for i, p in enumerate(truth)):
                raise AssertionError(("history", k))
        raw = packet(runs["ranges"].engine, k)
        if any(
            raw != packet(runs[name].engine, k)
            for name in methods
            if name not in ("days", "ranges")
        ) or not verify_range(raw, frozen, PANEL[0], STOP, k):
            raise AssertionError(("certificate", k))
        digest.update(sha256(raw).digest())
        stats["certificates"] += 1
    return dict(stats, sha256=digest.hexdigest())


def sample(name, stream):
    gc.collect()
    start = perf_counter_ns()
    run = Runner(name)
    run.engine.update(*stream[0])
    init = perf_counter_ns() - start
    updates, reads = [], []
    for delta in stream[1:]:
        i = (delta[0].recorded * 37) % WIDTH
        start = perf_counter_ns()
        run.engine.update(*delta)
        run.proof(i)
        updates.append(perf_counter_ns() - start)
    for k in range(len(stream) + 1):
        i = (k * 13) % WIDTH
        start = perf_counter_ns()
        run.proof(i, k)
        reads.append(perf_counter_ns() - start)
    return {"init": init, "update": updates, "history": reads}


def memory(name, stream):
    gc.collect()
    tracemalloc.start()
    try:
        run = Runner(name)
        for delta in stream:
            run.engine.update(*delta)
        gc.collect()
        return tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()


def summarize(samples):
    return {
        key: quantiles(
            [
                value
                for sample in samples
                for value in ([sample[key]] if key == "init" else sample[key])
            ]
        )
        for key in ("init", "update", "history")
    }


def experiment(case, seed, methods=METHODS):
    stream = inputs(case, seed)
    evidence = audit(stream, methods)
    samples = {name: [] for name in methods}
    for i in range(len(methods)):
        for name in methods[i:] + methods[:i]:
            samples[name].append(sample(name, stream))
    summary = {}
    for name, rows in samples.items():
        live, peak = memory(name, stream)
        summary[name] = dict(summarize(rows), live=live, peak=peak)
    return {
        "case": case,
        "seed": seed,
        "python": platform.python_version(),
        "input_sha256": sha256(repr((PANEL, stream)).encode()).hexdigest(),
        "audit": evidence,
        "samples": samples,
        "summary": summary,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    selected = (*METHODS, "local") if parser.parse_args().local else METHODS
    for case in CASES:
        for seed in SEEDS:
            print(
                json.dumps(experiment(case, seed, selected), sort_keys=True), flush=True
            )
