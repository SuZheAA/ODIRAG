"""Reproduce bounded local improvement and label-order controls."""

import json
from dataclasses import replace
from pathlib import Path

from model import Log
from rank_probe import probe
from smt_control import fixtures
from test_cost_search import panel
from transfer_audit import stream
from transfer_bench import trials


def rotate(snapshot, shift):
    log, req, _, prices, selected = snapshot

    def rename(name):
        if name == "counter":
            return name
        return f"{(int(name[:2])+shift)%12:02}{name[2:]}"

    events = tuple(
        replace(
            e, evidence=replace(e.evidence, document_id=rename(e.evidence.document_id))
        )
        for e in log.events
    )
    new_prices = {(rename(s), v): p for (s, v), p in prices.items()}
    new_keys = tuple(sorted((rename(s), v) for s, v in selected))
    return *panel(Log(events), req), new_prices, new_keys


def inputs():
    for t in trials():
        yield t.name, t.current, t.expected == "better"
    source = Path(__file__).parent / "results" / "20261226-smt.jsonl"
    with source.open() as f:
        next(f)
        for row in map(json.loads, f):
            data = fixtures(row["groups"], row["case"][2])
            prices = {(s, "1"): p for s, p in row["prices"].items()}
            for run in row["budgets"]:
                keys = tuple((s, "1") for s in run["selected"])
                yield [*row["case"], run["limit"]], (*data, prices, keys), run[
                    "selected"
                ] != row["optimum"][1]
    changed = stream(12, 4096)[2]
    for shift in range(12):
        yield f"rotation-{shift}", rotate(changed, shift), True


def records():
    for name, snapshot, improvable in inputs():
        row = {"case": name, "improvable": improvable}
        for order in ("key", "exclusive"):
            results = []
            for budget in (1, 2, 16):
                result = probe(snapshot, budget=budget, priority=order)
                found = result.packet is not None
                if found and not improvable:
                    raise AssertionError((name, order, budget))
                results.append([budget, result.attempts, result.deletion_checks, found])
            row[order] = results
        yield row


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, separators=(",", ":")))
