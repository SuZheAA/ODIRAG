"""Check cell identities and aggregate paired totals, retaining unlike directions."""

import json
from hashlib import sha256
from pathlib import Path
from statistics import median

from benchmark import quantiles
from range_reads import METHODS, ORDERS, PANEL, RATIOS, SEEDS, audit, workload

FILE = Path(__file__).parent / "results/20261229-range-reads.jsonl"


def load(replay=False):
    result = {}
    for seed, line in zip(SEEDS, FILE.read_text().splitlines(), strict=True):
        obj = json.loads(line)
        stream, reads = workload(seed)
        fingerprint = sha256(repr((PANEL, stream, reads)).encode()).hexdigest()
        if (seed, fingerprint) != (obj["seed"], obj["sha256"]):
            raise ValueError("input drift")
        if replay and audit(stream, reads) != obj["truth"]:
            raise ValueError("proof drift")
        for n, cell in zip(RATIOS, obj["data"], strict=True):
            if n != cell["reads"]:
                raise ValueError("read ratio drift")
            blocks = {name: [] for name in METHODS}
            for order, row in zip(ORDERS, cell["samples"], strict=True):
                for name, sample in zip(order, row, strict=True):
                    if any(len(sample[k]) != len(reads) for k in ("cpu", "wall")):
                        raise ValueError("incomplete block")
                    blocks[name].append(sample)
            for name, parts in blocks.items():
                result[seed, n, name] = (
                    median(p["init"] for p in parts),
                    median(sum(p["cpu"]) for p in parts),
                    quantiles([x for p in parts for x in p["wall"]]),
                )
    return result


def table(data):
    for n in RATIOS:
        for m in METHODS:
            rows = [data[s, n, m] for s in SEEDS]
            ratios = [data[s, n, m][1] / data[s, n, "days"][1] for s in SEEDS]
            wall = " / ".join(
                f"{median(r[2][i] for r in rows)/1000:.1f}" for i in range(3)
            )
            yield (
                f"|{n}|{m}|{median(r[0] for r in rows)/1000:.1f}|"
                f"{median(r[1] for r in rows)/1e6:.3f}|{wall}|"
                f"{median(ratios):.3f} ({min(ratios):.3f}–{max(ratios):.3f})|"
                f"{sum(r<1 for r in ratios)}|"
            )


if __name__ == "__main__":
    print(*table(load(replay=True)), sep="\n")
