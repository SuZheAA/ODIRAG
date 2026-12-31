"""Paired end-to-end updates, synthetic, fixed 16-way fanout."""

import gc
import json
import platform
import tracemalloc
from functools import partial
from hashlib import sha256
from itertools import product
from time import perf_counter_ns

from benchmark import quantiles
from dated_facts import Ledger
from fact_oracle import point
from fact_patches import Patched
from fact_public import obs
from literal_audit import DAY, STOP, Q, rule
from literal_delta import LiteralPatched

FACTORIES = {
    "dependent": partial(Patched, mode="dependent"),
    "project": Patched,
    "literal": LiteralPatched,
}


def workload(width, dense):
    keys = tuple(f"f{i}" for i in range(width))
    events = tuple(
        rule(
            str(i),
            1,
            "oppose" if i % 3 == 0 else "support",
            0,
            4,
            keys[::2],
            keys[1::2],
        )
        for i in range(16)
    )

    def facts(k, indices, flip):
        return tuple(
            obs(Q, k, keys[i], 0, 4, (i % 2 == 0) != flip, "simulated") for i in indices
        )

    yield events + facts(1, range(width), False)
    for j in range(36):
        yield facts(j + 2, range(width) if dense else ((j // 2) % width,), j % 2 == 0)


def run(stream, name, factories=FACTORIES):
    gc.collect()
    view = factories[name](Q, STOP)
    times = []
    for group in stream:
        t = perf_counter_ns()
        view.update(*group)
        times.append(perf_counter_ns() - t)
    reads = []
    for k in reversed(range(len(stream) + 1)):
        t = perf_counter_ns()
        view.read(DAY, k)
        reads.append(perf_counter_ns() - t)
    return {"update_ns": times, "read_ns": reads}


def peak(stream, name, factories=FACTORIES):
    gc.collect()
    tracemalloc.start()
    try:
        view = factories[name](Q, STOP)
        for group in stream:
            view.update(*group)
        return tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def profile(width, dense):
    stream = tuple(workload(width, dense))
    return {"width": width, "dense": dense, **measure(stream, FACTORIES)}


def measure(stream, factories):
    """Profile one spatially uniform stream on identical inputs for all variants."""
    ledger = Ledger(Q, STOP)
    for row in stream:
        ledger = ledger.append(*row)
    expected = [point(ledger, DAY, k) for k in range(ledger.head + 1)]
    names = tuple(factories)
    for name in names:
        view = factories[name](Q, STOP)
        for row in stream:
            view.update(*row)
        assert [view.read(DAY, k) for k in range(ledger.head + 1)] == expected
    samples = {m: [] for m in names}
    for i in range(len(names)):
        for m in names[i:] + names[:i]:
            samples[m].append(run(stream, m, factories))
    summary = {
        m: dict(
            peak_bytes=peak(stream, m, factories),
            **{
                field: quantiles([n for run_data in rows for n in run_data[field]])
                for field in ("update_ns", "read_ns")
            },
        )
        for m, rows in samples.items()
    }
    return {
        "python": platform.python_version(),
        "input_sha256": sha256(repr(stream).encode()).hexdigest(),
        "samples": samples,
        "summary": summary,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for w, d in product((2, 64, 256), (False, True)):
        print(json.dumps(profile(w, d), sort_keys=True), flush=True)
