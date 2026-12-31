"""Summarize original samples. Fail if archived timing summaries drift."""

import json
from collections import Counter
from pathlib import Path
from statistics import median

from benchmark import quantiles
from counted_audit import METHODS

ARCHIVE = Path(__file__).parent / "results" / "20261228-counted.jsonl"


def read(path=ARCHIVE, methods=METHODS):
    with path.open() as f:
        header = json.loads(next(f))
        rows = list(map(json.loads, f))
    if header["methods"] != list(methods) or header["cells"] != [
        [r["seed"], r["case"]] for r in rows
    ]:
        raise ValueError("unexpected methods or input order")
    for row in rows:
        for name in methods:
            samples = row["samples"][name]
            if len(samples) != len(methods):
                raise ValueError("missing rotation")
            for key in ("init_ns", "update_ns", "history_ns"):
                times = [
                    t
                    for run in samples
                    for t in ([run[key]] if key == "init_ns" else run[key])
                ]
                if quantiles(times) != row["summary"][name][key]:
                    raise ValueError((name, key, "timing summary drift"))
    return rows


def table(rows, methods=METHODS):
    for case in ("growth", "mixed", "long"):
        inputs = [r for r in rows if r["case"] == case]
        if sorted(r["seed"] for r in inputs) != [7, 9803, 20261226]:
            raise ValueError("seed mismatch")
        for name in methods:
            data = [r["summary"][name] for r in inputs]
            cells = [case, name]
            for key in ("live_python_bytes", "peak_python_bytes"):
                cells.append(f"{median(r[key] for r in data)/1024:.2f}")
            for key in ("init_ns", "update_ns", "history_ns"):
                cells.append(
                    " / ".join(
                        f"{median(r[key][i] for r in data)/1000:.2f}" for i in range(3)
                    )
                )
            yield "|" + "|".join(cells) + "|"


if __name__ == "__main__":
    rows = read()
    print(sum((Counter(row["audit"]) for row in rows), Counter()))
    print(*table(rows), sep="\n")
