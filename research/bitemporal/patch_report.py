"""Verify patch inputs, witness hashes and paired timing aggregates."""

import json
from hashlib import sha256
from itertools import product
from pathlib import Path
from statistics import median

from fact_audit import summarize
from patch_audit import CASES, METHODS, SEEDS, audit, stream

FILE = Path(__file__).parent / "results/20261229-patches.jsonl"


def read(*, replay=False):
    rows = []
    for (case, seed), line in zip(
        product(CASES, SEEDS), FILE.read_text().splitlines(), strict=True
    ):
        r = json.loads(line)
        data = stream(case, seed)
        if (case, seed, sha256(repr(data).encode()).hexdigest()) != (
            r["case"],
            r["seed"],
            r["input"],
        ):
            raise ValueError("input drift")
        for m in METHODS:
            samples = r["samples"][m]
            if len(samples) != 6 or any(
                len(s[k]) != 18 for s in samples for k in ("update", "reads")
            ):
                raise ValueError("sample count")
        if replay and audit(*data) != r["audit"]:
            raise ValueError("audit drift")
        rows.append(r)
    return rows


def table(rows):
    for case in CASES:
        subset = [r for r in rows if r["case"] == case]
        for m in METHODS:
            samples = [r["samples"][m] for r in subset]
            times = [median(s["cpu"] for s in run) for run in samples]
            refs = [median(s["cpu"] for s in r["samples"]["envelope"]) for r in subset]
            visits = sum(r["audit"][m] for r in subset)
            ratios = [a / b for a, b in zip(times, refs, strict=True)]
            peak = median(r["peak"][m] for r in subset) / 1024
            cells = [
                case,
                m,
                str(visits),
                f"{median(times)/1e6:.3f}",
                " / ".join(f"{r:.3f}" for r in ratios),
            ]
            for key in ("update", "reads"):
                q = [summarize(s, key) for s in samples]
                cells.append(
                    " / ".join(f"{median(x[i] for x in q)/1000:.1f}" for i in range(3))
                )
            yield "|" + "|".join(cells) + f"|{peak:.1f}|"


if __name__ == "__main__":
    print(*table(read(replay=True)), sep="\n")
