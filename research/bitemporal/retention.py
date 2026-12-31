"""Cross row retention policies with both evaluators, on pinned mixed inputs."""

import gc
import json
import platform
import tracemalloc
from bisect import bisect_right
from hashlib import sha256
from operator import attrgetter
from pathlib import Path

from benchmark import Trial
from mixed import Impact, inputs
from model import Proof
from scaling import audit, measure

METHODS = ("splice_dense", "splice_sparse", "indexed_dense", "indexed")
SOURCE = Path(__file__).parent / "results" / "20261226-mixed.jsonl"


class RetentionTrial(Trial):
    """Reuse existing kernels. The dense index adds only the untouched rows."""

    def __init__(self, method, queries):
        self.variant = method
        if method in ("splice_dense", "splice_sparse"):
            super().__init__("splice", queries)
            self.rows = [[p] for p in self.engine.proofs]
            self.output = self.engine.proofs
        elif method in ("indexed_dense", "indexed"):
            super().__init__("indexed", queries)
            # Alias, never copy. update() uses the last proof of each row.
            self.rows = self.engine._history
        elif method == "batch":
            super().__init__(method, queries)
        else:
            raise ValueError(method)

    def advance(self, events):
        if self.method == "splice":
            self.engine, steps = self.engine.update(*events)
            self.output = self.engine.proofs
            for row, proof in zip(self.rows, self.output, strict=True):
                # Splice shares the tuple precisely when there was no write.
                if self.variant == "splice_dense" or row[-1].steps is not proof.steps:
                    row.append(proof)
            return steps
        steps = super().advance(events)
        if self.variant == "indexed_dense":
            for row, proof in zip(self.rows, self.output, strict=True):
                if row[-1].cutoff != proof.cutoff:
                    row.append(proof)
        return steps

    def history(self, i, k):
        if self.method != "splice":
            return super().history(i, k)
        if type(i) is not int or not 0 <= i < len(self.rows):
            raise IndexError("unknown query")
        if type(k) is not int or not 0 <= k <= self.output[0].cutoff:
            raise ValueError("unpublished knowledge snapshot")
        row = self.rows[i]
        pos = bisect_right(row, k, key=attrgetter("cutoff"))
        old = row[pos - 1]
        if old.cutoff == k:
            return old
        return Proof(old.query, k, old.status, old.steps)


def profile(method, panel, stream):
    gc.collect()
    tracemalloc.start()
    try:
        run = RetentionTrial(method, panel)
        for delta in stream:
            run.advance(delta)
        gc.collect()
        live, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {
        "live_python_bytes": live,
        "peak_python_bytes": peak,
        "row_records": sum(map(len, run.rows)),
    }


def experiment(seed, case, fingerprint):
    panel, stream = inputs(seed, case)
    if sha256(repr((panel, stream)).encode()).hexdigest() != fingerprint:
        raise ValueError("input drift")
    counts = audit(
        panel, stream, METHODS, inspect_update=Impact(), trial_type=RetentionTrial
    )
    samples, summary = measure(
        panel, stream, METHODS, trial_type=RetentionTrial, profile=profile
    )
    for name in METHODS:
        # All panels start with an empty proof and then a fully visible first batch.
        expected = (
            (len(stream) + 1) * len(panel)
            if name.endswith("_dense")
            else 2 * len(panel) + counts["affected"]
        )
        if summary[name]["row_records"] != expected:
            raise AssertionError((name, "retention count", expected))
    return {
        "case": case,
        "seed": seed,
        "input_sha256": fingerprint,
        "audit": counts,
        "summary": summary,
        "samples": samples,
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
