"""Read a paired run archive and summarize complete vs censored checks."""

import json
from pathlib import Path

SOURCE = Path(__file__).parent / "results" / "20261228-transfer-cost.jsonl"
COLUMNS = ("cold", "rebind", "transfer", "setup", "prepared", "one_use")


def summarize(row, clock=0):
    rounds = row["rounds"]
    samples = {m: [r[m][clock] for r in rounds] for m in COLUMNS[:-1]}
    samples["one_use"] = [
        a + b for a, b in zip(samples["setup"], samples["prepared"], strict=True)
    ]
    outcomes = row["results"]
    paired = all(outcomes[m]["status"] == row["expected"] for m in ("cold", "prepared"))
    wins = (
        sum(a < b for a, b in zip(samples["one_use"], samples["cold"], strict=True))
        if paired
        else None
    )
    p50 = {m: sorted(times)[(len(times) - 1) // 2] for m, times in samples.items()}
    return {
        "name": row["name"],
        "status": {m: x["status"] for m, x in outcomes.items()},
        "p50_ns": p50,
        "paired_wins": wins,
    }


def read(source=SOURCE):
    with source.open() as f:
        header = json.loads(next(f))
        for row in map(json.loads, f):
            if len(row["rounds"]) != header["rounds"]:
                raise ValueError("truncated run")
            yield row


if __name__ == "__main__":
    for item in read():
        print(json.dumps(summarize(item)))
