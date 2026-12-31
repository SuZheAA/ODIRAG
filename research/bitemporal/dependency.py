"""Current condition lookups after full-panel updates. CPU-only dev controls."""

import gc
import json
import platform
import tracemalloc
from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
from time import perf_counter_ns as clock

from benchmark import LIMIT, SIZE, quantiles
from certificate import verify
from incremental import Indexed, _edge, _Row
from model import Log
from reference import batch
from replay import export
from retention import RetentionTrial
from scaling import SEEDS, paired

METHODS = ("splice", "cached", "scan", "indexed", "direct")
BUDGETS = (0, 8, 48)
SOURCE = Path(__file__).parent / "results" / "20261226-scaling.jsonl"


class _RankRow(_Row):
    """Ablate condition edges only. Keep the active and pending priority bands."""

    def _link(self, step, insert):
        rule = step.rule
        if step.state in ("pending", "active"):
            _edge(self.ranks[step.state, rule.effect], rule.priority, rule.slot, insert)


def _scan(steps, fact, exception):
    return frozenset(
        s.rule.slot
        for s in steps
        if fact in (s.rule.unless if exception else s.rule.requires)
    )


def _check_index(i, size):
    if type(i) is not int or not 0 <= i < size:
        raise IndexError("unknown query")


class Scan(Indexed):
    _row_type = _RankRow

    def dependents(self, i, fact, *, exception=False):
        _check_index(i, len(self._rows))
        return _scan(self._history[i][-1].steps, fact, exception)


class Direct(Indexed):
    def dependents(self, i, fact, *, exception=False):
        _check_index(i, len(self._rows))
        kind = "unless" if exception else "requires"
        return frozenset(self._rows[i].conditions.get((kind, fact), ()))


class Lookup(RetentionTrial):
    def __init__(self, method, queries):
        if method in ("splice", "cached"):
            super().__init__("splice_sparse", queries)
        elif method == "indexed":
            super().__init__(method, queries)
        elif method in ("direct", "scan"):
            cls = Direct if method == "direct" else Scan
            self.method = self.variant = "indexed"
            self.queries = queries
            self.engine = cls(queries, fanout_limit=LIMIT)
            self.rows = self.engine._history
        else:
            raise ValueError(method)
        self.cache = [{} for _ in queries] if method == "cached" else None

    def advance(self, delta):
        before = self.output if self.cache is not None else None
        count = super().advance(delta)
        if self.cache is not None:
            for i, p in enumerate(self.output):
                if before[i].steps is not p.steps:
                    self.cache[i].clear()
        return count

    def dependents(self, i, fact, exception):
        if self.method == "indexed":
            return self.engine.dependents(i, fact, exception=exception)
        _check_index(i, len(self.output))
        if self.cache is None:
            return _scan(self.output[i].steps, fact, exception)
        key = (fact, exception)
        row = self.cache[i]
        if key not in row:
            row[key] = _scan(self.output[i].steps, fact, exception)
        return row[key]


def schedules(seed, ticks):
    requests = [
        (i, key, neg)
        for i in range(SIZE)
        for key, neg in (("eligible", False), ("waiver", True))
    ]
    rng = Random(seed)
    return tuple(tuple(rng.sample(requests, len(requests))) for _ in range(ticks))


def truth(proofs):
    """Transpose the batch result without consulting an incremental index."""
    relation = {}
    for i, proof in enumerate(proofs):
        for step in proof.steps:
            for neg, keys in enumerate((step.rule.requires, step.rule.unless)):
                for key in keys:
                    relation.setdefault((i, key, bool(neg)), set()).add(step.rule.slot)
    return relation


def audit(panel, stream, requests):
    frozen = Log(tuple(e for delta in stream for e in delta))
    runs = {m: Lookup(m, panel) for m in METHODS}
    # Keep separate prefix-only cache states. The exhaustive pass warms all keys.
    caches = {n: Lookup("cached", panel) for n in BUDGETS}
    counts = Counter()
    for k, delta in enumerate(stream, 1):
        expected = tuple(batch(frozen, q, k) for q in panel)
        relation = truth(expected)
        for proof in expected:
            if not verify(export(proof), frozen, proof.query, k):
                raise AssertionError(("certificate", k))
            counts["proofs"] += 1
        for m, run in runs.items():
            run.advance(delta)
            if run.output != expected:
                raise AssertionError(("proof", k, m))
            for i in range(len(panel)):
                for key in ("eligible", "waiver"):
                    for neg in (True, False):
                        q = (i, key, neg)
                        result = run.dependents(*q)
                        if type(result) is not frozenset or result != relation.get(
                            q, set()
                        ):
                            raise AssertionError(("dependency", k, m, q))
                        counts["lookups"] += 1
        if not (runs["direct"].info == runs["indexed"].info == runs["scan"].info):
            raise AssertionError(("impact", k))
        for n, run in caches.items():
            run.advance(delta)
            if k > 1:
                for q in requests[k - 2][:n]:
                    if run.dependents(*q) != relation.get(q, set()):
                        raise AssertionError(("cache", k, n, q))
                    counts["scheduled_cache"] += 1
    for k in range(1, len(stream) + 1):
        for i, q in enumerate(panel):
            expected = batch(frozen, q, k)
            if any(r.history(i, k) != expected for r in runs.values()):
                raise AssertionError(("history", k, i))
            counts["history"] += 1
    return dict(counts)


def sample(method, panel, stream, work, memory=False):
    gc.collect()
    if memory:
        tracemalloc.start()
    try:
        start = clock()
        run = Lookup(method, panel)
        run.advance(stream[0])
        init = clock() - start
        times = []
        for delta, requests in zip(stream[1:], work, strict=True):
            start = clock()
            run.advance(delta)
            for q in requests:
                run.dependents(*q)
            if not memory:
                times.append(clock() - start)
        if memory:
            gc.collect()
            live, peak = tracemalloc.get_traced_memory()
            return {"live_bytes": live, "peak_bytes": peak}
        return {"init_ns": init, "combined_ns": times}
    finally:
        if memory:
            tracemalloc.stop()


def experiment(row):
    seed, slots = row["seed"], row["slots"]
    panel, stream = paired(seed, slots, 6)
    digest = sha256(repr((panel, stream)).encode()).hexdigest()
    if digest != row["input_sha256"]:
        raise ValueError("paired input changed")
    requests = schedules(seed, len(stream) - 1)
    counts = audit(panel, stream, requests)
    results = []
    for n in BUDGETS:
        work = tuple(queries[:n] for queries in requests)
        runs = {m: [] for m in METHODS}
        for i in range(len(METHODS)):
            for m in METHODS[i:] + METHODS[:i]:
                runs[m].append(sample(m, panel, stream, work))
        summary = {
            m: {
                "combined_ns": quantiles(
                    [v for run in runs[m] for v in run["combined_ns"]]
                ),
                "init_ns": quantiles([run["init_ns"] for run in runs[m]]),
                **sample(m, panel, stream, work, memory=True),
            }
            for m in METHODS
        }
        results.append({"budget": n, "samples": runs, "summary": summary})
    return {
        "seed": seed,
        "slots": slots,
        "input_sha256": digest,
        "schedule_sha256": sha256(repr(requests).encode()).hexdigest(),
        "audit": counts,
        "results": results,
    }


if __name__ == "__main__":
    with SOURCE.open() as f:
        next(f)
        rows = [
            row
            for row in map(json.loads, f)
            if row["slots"] in (12, 48) and row["fanout"] == 6 and row["seed"] in SEEDS
        ]
    print(
        json.dumps(
            {
                "methods": METHODS,
                "budgets": BUDGETS,
                "python": platform.python_version(),
                "machine": platform.machine(),
                "limit": LIMIT,
                "fanout": 6,
            }
        ),
        flush=True,
    )
    for row in rows:
        print(json.dumps(experiment(row), sort_keys=True), flush=True)
