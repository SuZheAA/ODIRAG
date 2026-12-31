"""Stress the previous-frame dictionary on larger, synthetic fact histories."""

import json
import zlib
from hashlib import sha256

from fact_archive import choose, open_verified, options
from fact_archive_audit import brute
from fact_receipt import packet
from patch_audit import CASES, prepare, stream


def records():
    for case in CASES:
        prefix, steps = stream(case, 9411)
        view = prepare("groups", prefix)
        for row in steps[:6]:
            view.update(*row)
        cuts = tuple(range(33, 40))
        truth = tuple(packet(view, k) for k in cuts)
        pairs = {
            m: options(truth, True, codec=m) for m in ("rows", "dictionary", "best")
        }
        placements = []
        for budget in (0, 1, 2, 4, 6):
            entry = {"budget": budget}
            for m, p in pairs.items():
                store = choose(p, budget)
                read = open_verified(
                    store, view.ledger, cuts, budget, compressed=True, codec=m
                )
                if any(read(k) != raw for k, raw in zip(cuts, truth, strict=True)):
                    raise AssertionError(("restore", case, budget, m))
                entry[m] = sum(map(len, store.frames))
                if entry[m] != brute(p, budget):
                    raise AssertionError(("price", case, budget, m))
            if entry["best"] > min(entry["dictionary"], entry["rows"]):
                raise AssertionError("incorrect codec union")
            placements.append(entry)
        yield {
            "case": case,
            "seed": 9411,
            "sha256": sha256(b"".join(sha256(t).digest() for t in truth)).hexdigest(),
            "raw": list(map(len, truth)),
            "costs": {m: [[len(f), len(d)] for f, d in p] for m, p in pairs.items()},
            "placement": placements,
            "zlib": zlib.ZLIB_RUNTIME_VERSION,
        }


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True), flush=True)
