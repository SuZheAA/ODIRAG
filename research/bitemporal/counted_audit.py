"""Full-proof parity, retention costs and two unsafe invalidation controls."""

import gc
import json
import platform
import tracemalloc
from collections import Counter
from dataclasses import replace
from hashlib import sha256

from certificate import verify
from counted_proofs import CountedProofs
from counting import Counting
from mixed import Impact, inputs
from model import Log
from reference import batch
from replay import export
from retention import SOURCE, RetentionTrial
from scaling import measure

METHODS = ("indexed", "splice_sparse", "count_row", "count_slot")


class Comparison(RetentionTrial):
    def __init__(self, method, queries):
        if method in ("count_row", "count_slot"):
            self.method = method
            self.engine = CountedProofs(queries, per_slot=method == "count_slot")
        else:
            super().__init__(method, queries)

    def advance(self, events):
        if self.method in ("count_row", "count_slot"):
            n = self.engine.update(*events)
            self.output = self.engine.proofs
            return n
        return super().advance(events)


def audit(panel, stream):
    counts = Counter()
    frozen = Log(tuple(e for delta in stream for e in delta))
    views = {name: Comparison(name, panel) for name in METHODS}
    projection = Counting(panel)
    impact = Impact()
    before = None
    bodies = []
    for delta in stream:
        k = delta[0].recorded
        expected = tuple(batch(frozen, q, k) for q in panel)
        joins = projection.update(*delta)
        for name, trial in views.items():
            work = trial.advance(delta)
            if trial.output != expected:
                raise AssertionError(("full proof", k, name))
            if before is not None:
                counts[name] += work
            if name.startswith("count_"):
                engine = trial.engine
                if (
                    work != joins
                    or engine._counts != projection._counts
                    or engine._live != projection._live
                    or engine.statuses() != projection.statuses()
                ):
                    raise AssertionError(("projection", k, name))
        report = views["indexed"].info
        impact(delta, expected, report)
        row = views["count_row"].engine
        slot = views["count_slot"].engine
        if not (
            row.touched == slot.touched == set(report.affected)
            and row.crossed == slot.crossed
            and set(report.decisions) <= row.crossed <= row.touched
        ):
            raise AssertionError(("invalidation", k))
        for i, proof in enumerate(expected):
            if not verify(export(proof), frozen, proof.query, k):
                raise AssertionError(("certificate", k, i))
            counts["certificates"] += 1
        if before is not None:
            counts["rebuilds"] += int(report.rebuilt)
            counts["writes"] += joins
            counts["affected"] += len(row.touched)
            counts["crossed"] += len(row.crossed)
            counts["decisions"] += len(report.decisions)
            # A single-step error, not a cascading stale cache. Rebind cutoff.
            for i in row.touched.difference(report.decisions):
                stale = replace(before[i], cutoff=k)
                if verify(export(stale), frozen, panel[i], k):
                    raise AssertionError(("accepted stale body", k, i))
                counts["stale_if_status_only"] += 1
                if i not in row.crossed:
                    counts["stale_if_crossing_only"] += 1
        bodies.append((k, expected))
        before = expected
    for k, expected in bodies:
        for i, proof in enumerate(expected):
            if any(trial.history(i, k) != proof for trial in views.values()):
                raise AssertionError(("history", k, i))
            counts["history"] += 1
    return dict(counts)


def profile(method, panel, stream, *, trial_type=Comparison):
    gc.collect()
    tracemalloc.start()
    try:
        run = trial_type(method, panel)
        for delta in stream:
            run.advance(delta)
        gc.collect()
        live, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {"live_python_bytes": live, "peak_python_bytes": peak}


def experiment(seed, case, fingerprint):
    panel, stream = inputs(seed, case)
    if sha256(repr((panel, stream)).encode()).hexdigest() != fingerprint:
        raise ValueError("input drift")
    evidence = audit(panel, stream)
    samples, summary = measure(
        panel, stream, METHODS, trial_type=Comparison, profile=profile
    )
    return {
        "seed": seed,
        "case": case,
        "input_sha256": fingerprint,
        "audit": evidence,
        "samples": samples,
        "summary": summary,
    }


if __name__ == "__main__":
    with SOURCE.open() as f:
        header = json.loads(next(f))
        header.update(
            python=platform.python_version(),
            machine=platform.machine(),
            methods=METHODS,
        )
        print(json.dumps(header), flush=True)
        for cell, row in zip(header["cells"], map(json.loads, f), strict=True):
            if cell != [row["seed"], row["case"]]:
                raise ValueError("misaligned input")
            print(
                json.dumps(experiment(*cell, row["input_sha256"]), sort_keys=True),
                flush=True,
            )
