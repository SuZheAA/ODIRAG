"""Verify archived sample summaries and recompute paired placement statistics."""

import json
from pathlib import Path

from checkpoint_audit import BUDGETS, METHODS
from counted_report import read, table

ROOT = Path(__file__).parent / "results"


def report():
    rows = read(ROOT / "20261228-checkpoints.jsonl", METHODS)
    with (ROOT / "20261228-transport.jsonl").open() as f:
        for row, entry in zip(rows, map(json.loads, f), strict=True):
            if entry["input_sha256"] != row["input_sha256"] or entry["cell"] != [
                row["seed"],
                row["case"],
            ]:
                raise ValueError("misaligned transport comparison")
            row["transport"] = entry
    yield from table(rows, METHODS)
    for name in ("growth", "mixed", "long"):
        group = [r for r in rows if r["case"] == name]
        live = sum(
            r["summary"]["bound16"]["live_python_bytes"]
            < r["summary"]["count_row"]["live_python_bytes"]
            for r in group
        )
        faster = sum(
            r["summary"]["bound16"]["history_ns"][0]
            < r["summary"]["count_slot"]["history_ns"][0]
            for r in group
        )
        yield f"{name} · B=16 · 在用更少 {live}/3 · 历史读取 p50 更低 {faster}/3"
        for b in BUDGETS:
            data = [r["audit"]["placements"][str(b)] for r in group]
            fields = [
                sum(x[key] for x in data)
                for key in ("online_refs", "optimal_refs", "suboptimal_rows")
            ]
            peaks = [max(x[key] for x in data) for key in ("online_max", "offline_max")]
            if max(peaks) > b or fields[0] < fields[1]:
                raise ValueError("invalid bounds")
            yield "|" + "|".join(map(str, (name, b, *fields, *peaks))) + "|"
        transport = [
            sum(r["transport"][key] for r in group)
            for key in ("refs_length", "bytes_length", "shorter")
        ]
        yield "|" + "|".join(map(str, (name, *transport))) + "|"


if __name__ == "__main__":
    print(*report(), sep="\n")
