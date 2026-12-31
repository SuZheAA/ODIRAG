"""Paired historical reads on new fragmented streams. Offline, fixed panel only."""

import gc
import json
import platform
from hashlib import sha256
from itertools import permutations
from random import Random
from time import perf_counter_ns, thread_time_ns

from incremental import Indexed
from model import Log
from proof_ranges import LocalRanges, RegisteredRanges
from range_audit import PANEL, STOP, inputs
from reference import batch

SEEDS = tuple(range(41701, 41707))
RATIOS = (0, 1, 4, 16, 64)
METHODS = ("days", "local", "bound")
ORDERS = tuple(permutations(METHODS))


def workload(seed):
    stream = inputs("fragment", seed)
    rng = Random(seed + 100000)
    reads = tuple(
        tuple(
            (rng.randrange(len(PANEL)), rng.randrange(events[0].recorded))
            for _ in range(max(RATIOS))
        )
        for events in stream[1:]
    )
    return stream, reads


def start(method):
    if method == "days":
        run = Indexed(PANEL)
        return run.update, run.proof
    if method == "bound":
        run = RegisteredRanges(PANEL[0], STOP, PANEL)
        return run.update, run.point
    if method != "local":
        raise ValueError(method)
    run = LocalRanges(PANEL[0], STOP)
    return run.update, lambda i, k: run.proof(PANEL[i].valid, k)


def audit(stream, reads):
    log = Log(tuple(e for group in stream for e in group))
    engines = [start(m) for m in METHODS]
    truth = []
    for k in range(len(stream) + 1):
        if k:
            for update, _ in engines:
                update(*stream[k - 1])
        truth.append([batch(log, q, k) for q in PANEL])
        if k >= 2:
            for i, prior in reads[k - 2]:
                if not 0 <= prior < k or any(
                    read(i, prior) != truth[prior][i] for _, read in engines
                ):
                    raise AssertionError(("interleaved", k, i, prior))
    for k, row in enumerate(truth):
        for i, p in enumerate(row):
            if any(read(i, k) != p for _, read in engines):
                raise AssertionError(("history", k, i))
    return sha256(repr(truth).encode()).hexdigest()


def trial(method, first, schedule):
    gc.collect()
    cpu, wall = [], []
    begin = thread_time_ns()
    update, read = start(method)
    update(*first)
    init = thread_time_ns() - begin
    for events, requests in schedule:
        then = perf_counter_ns()
        begin = thread_time_ns()
        update(*events)
        for i, k in requests:
            read(i, k)
        cpu.append(thread_time_ns() - begin)
        wall.append(perf_counter_ns() - then)
    return {"init": init, "cpu": cpu, "wall": wall}


def experiment(seed):
    stream, reads = workload(seed)
    proof_hash = audit(stream, reads)
    data = []
    for n in RATIOS:
        schedule = tuple(
            (group, row[:n]) for group, row in zip(stream[1:], reads, strict=True)
        )
        samples = []
        for order in ORDERS:
            samples.append([trial(m, stream[0], schedule) for m in order])
        data.append({"reads": n, "samples": samples})
    return {
        "seed": seed,
        "python": platform.python_version(),
        "sha256": sha256(repr((PANEL, stream, reads)).encode()).hexdigest(),
        "truth": proof_hash,
        "data": data,
    }


if __name__ == "__main__":
    for seed in SEEDS:
        print(json.dumps(experiment(seed), sort_keys=True), flush=True)
