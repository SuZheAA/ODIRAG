"""Check inputs and summarize paired calendar ablations."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path
from statistics import median

from fact_audit import CASES, METHODS, SEEDS, audit, inputs, summarize

ROOT = Path(__file__).parent / "results"


def read(replay=True):
    rows = []
    for (case, seed), line in zip(
        ((c, s) for c in CASES for s in SEEDS),
        (ROOT / "20261229-fact-calendar.jsonl").read_text().splitlines(),
        strict=True,
    ):
        r = json.loads(line)
        stream = inputs(case, seed)
        if (r["case"], r["seed"], r["input_sha256"]) != (
            case,
            seed,
            sha256(repr(stream).encode()).hexdigest(),
        ):
            raise ValueError("input drift")
        if replay and r["audit"] != audit(stream):
            raise ValueError("replay disagreement")
        for method in METHODS:
            samples = r["samples"][method]
            if len(samples) != 4 or any(
                len(p["update"]) != 24 or len(p["reads"]) != 25 for p in samples
            ):
                raise ValueError("timing gap")
        rows.append(r)
    return rows


def table(rows):
    for c in CASES:
        subset = [r for r in rows if r["case"] == c]
        for m in METHODS:
            samples = [r["samples"][m] for r in subset]
            cpu = [median(p["cpu"] for p in s) for s in samples]
            base = [median(p["cpu"] for p in r["samples"]["dependent"]) for r in subset]
            peak = median(r["memory"][m][1] for r in subset) / 1024
            cells = [
                c,
                m,
                str(sum(r["audit"][m] for r in subset)),
                f"{median(cpu)/1e6:.3f}",
                str(sum(x < y for x, y in zip(cpu, base, strict=True))),
            ]
            for key in ("update", "reads"):
                values = [summarize(s, key) for s in samples]
                cells.append(
                    " / ".join(
                        f"{median(x[i] for x in values)/1000:.1f}" for i in range(3)
                    )
                )
            yield "|" + "|".join(cells) + f"|{peak:.1f}|"


def counts(rows):
    return sum(
        (
            Counter({k: v for k, v in r["audit"].items() if type(v) is int})
            for r in rows
        ),
        Counter(),
    )


if __name__ == "__main__":
    rows = read()
    print(counts(rows))
    print(*table(rows), sep="\n")
