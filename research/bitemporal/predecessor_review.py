"""Check local development artifacts from trusted fixtures, without running solve."""

import gzip
import json
from hashlib import sha256
from itertools import pairwise, product
from pathlib import Path

from checkpoint_bytes import _dump
from checkpoint_check import Plan, check
from dated_facts import Ledger
from fact_receipt import expected
from grant_audit import prices
from predecessor_check import Certificate, verify
from sparse_audit import workloads

ROOT = Path(__file__).parent / "results"


def fixed_price(raw, table, depth, limit, record):
    """Derive mandatory points from *all* authorized outputs, not the event filter."""
    body, full, delta = table
    cuts = [0]
    terminal = [0]
    for j in range(1, len(raw)):
        i = cuts[-1]
        if body[i] != body[j] or len(raw[i]) + len(raw[j]) > limit:
            cuts.append(j)
            terminal.append(0)
        else:
            terminal[-1] = max(terminal[-1], len(raw[j]))
    costs = [(full[0], full[0])]
    for i, j in pairwise(cuts):
        costs.append((full[j], min(full[j], delta[i, j])))
    plan = Plan(tuple(record["restarts"]), tuple(map(tuple, record["weights"])))
    return check(
        ((1, 1),) * len(cuts),
        depth,
        plan,
        costs=costs,
        sizes=tuple(len(raw[i]) for i in cuts),
        byte_limit=limit,
        terminal=terminal,
    )


def review(summaries, labels):
    totals = {"plans": 0, "states": 0, "targets": 0, "cheaper": 0}
    frozen = ROOT / "20261230-sparse.jsonl"
    for old, summary, args in zip(
        map(json.loads, frozen.read_text().splitlines()),
        summaries,
        workloads(),
        strict=True,
    ):
        name, q, stop, stream, docs = args
        ledger = Ledger(q, stop)
        for group in stream:
            ledger = ledger.append(*group)
        raw = tuple(expected(ledger, k, documents=docs) for k in range(ledger.head + 1))
        m = max(map(len, raw))
        table = prices(raw)
        if (
            name != summary["case"]
            or name != old["case"]
            or m != summary["largest"]
            or len(raw) != summary["targets"]
            or [sha256(t).hexdigest() for t in raw] != old["sha256"]
            or sha256(_dump([table[1], sorted(table[2].items())])).hexdigest()
            != summary["prices_sha256"]
        ):
            raise ValueError("price or fixture mismatch")
        grid = product((0, 1, 2, 4), (m, 2 * m - 1, 2 * m, 3 * m, 5 * m))
        for (depth, limit), record in zip(grid, summary["grid"], strict=True):
            key, b, r, layers = next(labels)
            proof = Certificate(
                record["actions"],
                record["optimal"],
                tuple(tuple(map(tuple, row)) for row in layers),
            )
            if (
                (key, b, r) != (name, depth, limit)
                or (record["depth"], record["limit"]) != (depth, limit)
                or sha256(_dump(layers)).hexdigest() != record["proof_sha256"]
                or sum(map(len, layers)) != record["states"]
                or type(record["fixed"]) is not int
                or fixed_price(raw, table, depth, limit, record) != record["fixed"]
                or not verify(raw, table, depth, limit, proof)
                or proof.price > record["fixed"]
            ):
                raise ValueError(("invalid lower bound or path", name, depth, limit))
            totals["plans"] += 1
            totals["targets"] += len(raw)
            totals["states"] += record["states"]
            totals["cheaper"] += int(proof.price < record["fixed"])
    if any(True for _ in labels):
        raise ValueError("unexpected trailing proof")
    return totals


if __name__ == "__main__":
    with (ROOT / "20261230-predecessors.jsonl").open() as summaries, gzip.open(
        ROOT / "20261230-labels.jsonl.gz", "rt"
    ) as labels:
        print(review(map(json.loads, summaries), map(json.loads, labels)))
