"""Read paired samples and check original cell identity and quantiles."""

import json
from hashlib import sha256
from pathlib import Path
from statistics import median

from range_audit import CASES, METHODS, PANEL, SEEDS, inputs, summarize

ROOT = Path(__file__).parent / "results"


def read():
    original, extended = [
        list(
            map(json.loads, (ROOT / f"20261229-{name}.jsonl").read_text().splitlines())
        )
        for name in ("ranges", "local-ranges")
    ]
    for (case, seed), a, b in zip(
        ((c, s) for c in CASES for s in SEEDS), original, extended, strict=True
    ):
        target = sha256(repr((PANEL, inputs(case, seed))).encode()).hexdigest()
        if any(
            (r["case"], r["seed"], r["input_sha256"]) != (case, seed, target)
            for r in (a, b)
        ):
            raise ValueError("different replay")
        if a["audit"] != {k: v for k, v in b["audit"].items() if k != "local"}:
            raise ValueError("audit changed")
        for r, methods in ((a, METHODS), (b, (*METHODS, "local"))):
            for m in methods:
                samples = r["samples"][m]
                if len(samples) != len(methods) or any(
                    r["summary"][m][key] != v for key, v in summarize(samples).items()
                ):
                    raise ValueError("summary mismatch")
    return extended


def table(rows):
    for case in CASES:
        for method in (*METHODS, "local"):
            samples = [r["summary"][method] for r in rows if r["case"] == case]
            cells = [case, method]
            for key in ("live", "peak"):
                cells.append(f"{median(r[key] for r in samples)/1024:.1f}")
            for key in ("init", "update", "history"):
                values = [median(r[key][i] for r in samples) / 1000 for i in range(3)]
                cells.append(" / ".join(f"{v:.2f}" for v in values))
            yield "|" + "|".join(cells) + "|"


if __name__ == "__main__":
    print(*table(read()), sep="\n")
