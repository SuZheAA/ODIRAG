"""Stronger dictionary control for the same complete fact receipts and replay depth."""

import json
import zlib
from pathlib import Path

from fact_archive import choose, open_verified, options
from fact_archive_audit import brute, examples
from fact_receipt import packet

ROOT = Path(__file__).parent / "results"


def records():
    prior = {
        x["case"]: x
        for x in map(
            json.loads, (ROOT / "20261229-fact-archive.jsonl").read_text().splitlines()
        )
        if x["zlib"]
    }
    for name, view, docs in examples():
        cuts = tuple(range(view.ledger.head + 1))
        truth = tuple(packet(view, k, documents=docs) for k in cuts)
        pairs = {
            m: options(truth, True, codec=m) for m in ("rows", "dictionary", "best")
        }
        if any(len({p[i][0] for p in pairs.values()}) != 1 for i in cuts):
            raise AssertionError("different full frames")
        costs = {m: [[len(f), len(d)] for f, d in p] for m, p in pairs.items()}
        if prior[name]["costs"] != costs["rows"]:
            raise ValueError("row compression drift")
        placements = []
        for old in {r["budget"]: r for r in prior[name]["placement"]}.values():
            budget = old["budget"]
            entry = {"budget": budget}
            for m, p in pairs.items():
                store = choose(p, budget)
                checked = open_verified(
                    store,
                    view.ledger,
                    cuts,
                    budget,
                    documents=docs,
                    compressed=True,
                    codec=m,
                )
                total = sum(map(len, store.frames))
                if total != brute(p, budget) or any(
                    checked(k) != truth[k] for k in reversed(cuts)
                ):
                    raise AssertionError((name, budget, m))
                entry[m] = total
            if entry["rows"] != old["bytes"] or entry["best"] > min(
                entry["dictionary"], entry["rows"]
            ):
                raise AssertionError("unexpected cost")
            placements.append(entry)
        yield {
            "case": name,
            "costs": costs,
            "placement": placements,
            "zlib": zlib.ZLIB_RUNTIME_VERSION,
        }


def table(rows):
    for r in rows:
        for p in {row["budget"]: row for row in r["placement"]}.values():
            yield f'|{r["case"]}|{p["budget"]}|{p["rows"]}|{p["dictionary"]}|{p["best"]}|'


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True), flush=True)
