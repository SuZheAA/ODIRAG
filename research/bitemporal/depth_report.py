"""Offline validation of recorded budget witnesses and matched process groups."""

import json
from itertools import product
from math import ceil
from pathlib import Path
from statistics import median

from checkpoint_check import Plan, check
from zstd_report import load

ROOT = Path(__file__).parent / "results"


def read(name):
    return list(
        map(json.loads, (ROOT / f"20261230-{name}.jsonl").read_text().splitlines())
    )


def conservative(row, plan):
    """Optimal price for a uniform worst-frame depth cap by subset enumeration."""
    costs = row["costs"]
    depth = min(plan["budget"], plan["limit"] // max(row["sizes"]) - 1)
    best = sum(f for f, _ in costs)
    for tail in product((0, 1), repeat=len(costs) - 1):
        chain = total = 0
        for i, delta in enumerate((0,) + tail):
            chain = chain + 1 if delta else 0
            if chain > depth:
                break
            total += costs[i][delta]
        else:
            best = min(best, total)
    if best < plan["bytes"]:
        raise ValueError("feasible baseline beats claimed minimum")
    return best


def validate_limits(frozen, limits):
    if len(frozen) != 22 or len({x["case"] for x in frozen}) != len(frozen):
        raise ValueError("incomplete inputs")
    for old, r in zip(frozen, limits, strict=True):
        if old["case"] != r["case"] or old["raw"] != r["sizes"]:
            raise ValueError("unpaired history")
        sizes = r["sizes"]
        top = max(sizes)
        costs = [(f, min(f, d)) for f, d in r["costs"]]
        grid = [
            (b, m) for b in (1, 2, 4) for m in (top, 3 * top // 2, 2 * top, 3 * top)
        ]
        for (b, m), p in zip(grid, r["plans"], strict=True):
            baseline = next(x for x in old["placements"] if x["budget"] == b)
            tags = baseline["tags"]["whole"]
            amount = sum(
                pair[int(tag == "W")]
                for pair, tag in zip(r["costs"], tags, strict=True)
            )
            if amount != baseline["bytes"]["whole"]:
                raise ValueError("inconsistent reference price")
            work = high = achieved = 0
            plan = Plan(tuple(p["full"]), tuple(map(tuple, p["dual"])))
            price = check(
                ((1, 1),) * len(sizes), b, plan, costs=costs, sizes=sizes, byte_limit=m
            )
            restart = 0
            for i, size in enumerate(sizes):
                work = size if tags[i] == "F" else work + size
                high = max(high, work)
                if i in plan.full:
                    restart = i
                achieved = max(achieved, sum(sizes[restart : i + 1]))
            if (
                p["budget"] != b
                or p["limit"] != m
                or p["unbounded_peak"] != high
                or p["peak"] != achieved
                or p["base"] != baseline["bytes"]["whole"]
                or price is None
                or price != p["bytes"]
                or price < p["base"]
                or (high <= m and price != p["base"])
            ):
                raise ValueError("invalid recorded budget proof")


def validate_times(frozen, samples):
    targets = {"2": [], "32": [], "prior": []}
    for r in frozen:
        name = r["case"]
        group = name.split("-")[-1] if name.startswith("95") else "prior"
        targets[group].extend([name, i] for i in range(2, len(r["cuts"])))
    arms = [("full", 0)] + [
        (mode, d) for d in (1, 2) for mode in ("rows", "tail", "whole")
    ]
    grid = {(g, m, d, r) for g in targets for m, d in arms for r in range(3)}
    for row in samples:
        g = row["group"]
        key = (g, row["mode"], row["depth"], row["repeat"])
        if (
            key not in grid
            or row["targets"] != targets[g]
            or len(row["ns"]) != 3 * len(targets[g])
            or any(type(v) is not int or v <= 0 for v in row["ns"])
            or row["before_kib"][1] > row["after_kib"][1]
        ):
            raise ValueError("invalid fixed-depth record")
        grid.remove(key)
    if grid:
        raise ValueError("missing worker")
    return targets, arms


def report():
    frozen, limits, samples = load("history"), read("limits"), read("depth")
    validate_limits(frozen, limits)
    targets, arms = validate_times(frozen, samples)
    for i, p in enumerate(limits[0]["plans"]):
        rows = [r["plans"][i] for r in limits]
        control = [conservative(r, r["plans"][i]) for r in limits]
        print(
            p["budget"],
            ("1", "1.5", "2", "3")[i % 4],
            sum(x["unbounded_peak"] > x["limit"] for x in rows),
            sum(x["bytes"] > x["base"] for x in rows),
            sum(x["base"] for x in rows),
            sum(x["bytes"] for x in rows),
            sum(control),
            sum(v > x["bytes"] for v, x in zip(control, rows, strict=True)),
        )
    for group in targets:
        for mode, depth in arms:
            rows = [
                r
                for r in samples
                if (r["group"], r["mode"], r["depth"]) == (group, mode, depth)
            ]
            values = sorted(v for r in rows for v in r["ns"])
            hwm = [r["after_kib"][1] for r in rows]
            increase = [r["after_kib"][1] - r["before_kib"][1] for r in rows]
            print(
                group,
                mode,
                depth,
                len(values),
                [
                    round(values[ceil(len(values) * p / 100) - 1] / 1000, 1)
                    for p in (50, 95, 99)
                ],
                median(hwm),
                median(increase),
                min(increase),
                max(increase),
            )


if __name__ == "__main__":
    report()
