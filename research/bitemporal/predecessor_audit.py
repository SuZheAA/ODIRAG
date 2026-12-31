"""Contiguous historical development fixtures, separate from disjoint grants."""

import argparse
import gzip
import json
from hashlib import sha256
from itertools import product
from pathlib import Path

from checkpoint_bytes import _dump
from fact_patches import Patched
from fact_receipt import expected
from grant_audit import prices
from granted_receipts import pack_grants
from predecessor_check import verify
from predecessor_plan import solve
from sparse_audit import workloads
from zstd_history import _restore, candidates


def restore(raw, solution):
    """Re-encode and replay the selected frames, never a caller-supplied byte stream."""
    explicit = tuple(
        t for t, op in zip(raw, solution.actions, strict=True) if op != "R"
    )
    pairs = iter(candidates(explicit)["whole"])
    previous = None
    amount = 0
    for j, (target, op) in enumerate(zip(raw, solution.actions, strict=True)):
        if op == "R":
            data = json.loads(previous)
            data[2] = j
            result = _dump(data)
        else:
            frame = next(pairs)[int(op == "W")]
            amount += len(frame)
            previous = _restore(frame, previous)
            result = previous
        if result != target:
            raise AssertionError(("wrong restored receipt", j))
    if amount != solution.price:
        raise AssertionError("frame price drift")


def records(labels):
    baseline = Path(__file__).parent / "results/20261230-sparse.jsonl"
    for old, (name, q, stop, stream, docs) in zip(
        map(json.loads, baseline.read_text().splitlines()), workloads(), strict=True
    ):
        view = Patched(q, stop)
        for group in stream:
            view.update(*group)
        end = view.ledger.head
        raw = tuple(expected(view.ledger, k, documents=docs) for k in range(end + 1))
        hashes = [sha256(t).hexdigest() for t in raw]
        if old["case"] != name or old["sha256"] != hashes:
            raise AssertionError("historical workload drift")
        table = prices(raw)
        m = max(map(len, raw))
        grid = []
        for depth, limit in product((0, 1, 2, 4), (m, 2 * m - 1, 2 * m, 3 * m, 5 * m)):
            (fixed,) = pack_grants(
                view, ((0, end),), depth, limit, max_frames=len(raw), documents=docs
            )
            cost = sum(map(len, fixed.frames))
            opt = solve(raw, table, depth, limit)
            if not verify(raw, table, depth, limit, opt) or opt.price > cost:
                raise AssertionError((name, depth, limit))
            restore(raw, opt)
            labels.write(_dump([name, depth, limit, opt.labels]) + b"\n")
            grid.append(
                {
                    "depth": depth,
                    "limit": limit,
                    "fixed": cost,
                    "restarts": fixed.plan.full,
                    "weights": fixed.plan.dual,
                    "optimal": opt.price,
                    "actions": opt.actions,
                    "states": sum(map(len, opt.labels)),
                    "proof_sha256": sha256(_dump(opt.labels)).hexdigest(),
                }
            )
        yield {
            "case": name,
            "targets": len(raw),
            "largest": m,
            "prices_sha256": sha256(
                _dump([table[1], sorted(table[2].items())])
            ).hexdigest(),
            "grid": grid,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--labels", required=True, type=Path)
    args = parser.parse_args()
    with args.labels.open("xb") as stream, gzip.GzipFile(
        filename="", fileobj=stream, mode="wb", mtime=0
    ) as labels:
        for row in records(labels):
            print(json.dumps(row, sort_keys=True), flush=True)
