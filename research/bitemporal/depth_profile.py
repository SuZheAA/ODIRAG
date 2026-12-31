"""Matched point reads with forced checkpoints, outside archive optimization."""

import json
import multiprocessing
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns

from zstd_history import _restore

ARMS = [("full", 0)] + [
    (mode, depth) for depth in (1, 2) for mode in ("rows", "tail", "whole")
]


def chains(pairs, depth):
    """Use exactly the same targets i >= 2 for each forced depth."""
    if type(depth) is not int or not 0 <= depth <= 2:
        raise ValueError("invalid depth")
    for i in range(2, len(pairs)):
        start = i - depth
        yield (pairs[start][0],) + tuple(d for _, d in pairs[start + 1 : i + 1])


def _memory():
    fields = {}
    for line in Path("/proc/self/status").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("VmHWM", "VmRSS"):
            fields[key] = int(value.split()[0])
    return fields["VmRSS"], fields["VmHWM"]


def _worker(conn, tasks):
    # Only parent-generated, trusted local frames. No archive import endpoint.
    before = _memory()
    samples = []
    for run in range(4):
        for chain, digest in tasks:
            raw = None
            start = perf_counter_ns()
            for frame in chain:
                raw = _restore(frame, raw)
            elapsed = perf_counter_ns() - start
            if sha256(raw).digest() != digest:
                raise AssertionError("restored bytes differ")
            if run:
                samples.append(elapsed)
    conn.send((before, _memory(), samples))
    conn.close()


def measure(tasks):
    ctx = multiprocessing.get_context("spawn")
    reader, writer = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_worker, args=(writer, tasks))
    child.start()
    writer.close()
    try:
        return reader.recv()
    finally:
        reader.close()
        child.join()
        if child.exitcode:
            raise RuntimeError("failed point-read worker")


def profile(groups):
    for group, histories in groups.items():
        targets = [
            [name, i] for name, _, truth in histories for i in range(2, len(truth))
        ]
        for repeat in range(3):
            order = ARMS[2 * repeat :] + ARMS[: 2 * repeat]
            for mode, depth in order:
                tasks = []
                for _, variants, truth in histories:
                    pairs = variants["whole" if depth == 0 else mode]
                    for i, chain in enumerate(chains(pairs, depth), 2):
                        tasks.append((chain, sha256(truth[i]).digest()))
                before, after, times = measure(tasks)
                yield {
                    "group": group,
                    "targets": targets,
                    "mode": mode,
                    "depth": depth,
                    "repeat": repeat,
                    "before_kib": before,
                    "after_kib": after,
                    "ns": times,
                }


if __name__ == "__main__":
    from fact_receipt import expected
    from zstd_audit import cases
    from zstd_history import candidates
    from zstd_report import load

    frozen = load("history")
    groups = {"2": [], "32": [], "prior": []}
    for old, (name, view, docs, cuts) in zip(frozen, cases(), strict=True):
        truth = tuple(expected(view.ledger, k, documents=docs) for k in cuts)
        if (
            old["case"] != name
            or list(cuts) != old["cuts"]
            or old["hashes"] != [sha256(t).hexdigest() for t in truth]
        ):
            raise ValueError("changed workload")
        key = name.split("-")[-1] if name.startswith("95") else "prior"
        groups[key].append((name, candidates(truth), truth))
    for result in profile(groups):
        print(json.dumps(result, sort_keys=True), flush=True)
