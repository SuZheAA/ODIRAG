"""Small exact reference for bounded proof history. No production inputs."""

import json
import zlib
from hashlib import sha256
from itertools import product

from apprentice_text import documents
from fact_archive import choose, open_verified, options
from fact_patches import Patched
from fact_public import D, Q, apprentice, obs, sick
from fact_receipt import packet
from source_audit import archive


def examples():
    for order in ((0, 1), (1, 0)):
        view = Patched(Q, Q.valid + 9 * D)
        for row in apprentice(order):
            view.update(*row)
        yield f"apprentice-{order[0]}", view, documents()
    q, rows = sick()
    view = Patched(q, q.valid + 16 * D)
    for row in rows:
        view.update(*row)
    yield "two-spells", view, archive()
    # Fact-only edits with a final global overwrite that erases old interior cuts.
    view = Patched(Q, Q.valid + 9 * D)
    for row in apprentice((0, 1))[:2]:
        view.update(*row)
    for k in range(3, 9):
        view.update(obs(Q, k, "extra", k - 2, k - 1, True, f"source-{k}"))
    view.update(obs(Q, 9, "extra", 0, 9, None, "retracted"))
    yield "synthetic", view, documents()


def brute(pairs, budget):
    # Do not clip prices or use planner recurrence here.
    best = None
    for tail in product((0, 1), repeat=len(pairs) - 1):
        depth = total = 0
        for (full, delta), flag in zip(pairs, (0,) + tail, strict=True):
            depth = depth + 1 if flag else 0
            if depth > budget:
                break
            total += len(delta if flag else full)
        else:
            best = total if best is None else min(best, total)
    return best


def records():
    for name, v, docs in examples():
        cuts = tuple(range(v.ledger.head + 1))
        truths = tuple(packet(v, k, documents=docs) for k in cuts)
        for compressed in (False, True):
            pairs = options(truths, compressed)
            costs = [[len(a), len(b)] for a, b in pairs]
            results = []
            for budget in dict.fromkeys((0, 1, 2, 4, len(cuts) - 1)):
                store = choose(pairs, budget)
                read = open_verified(
                    store, v.ledger, cuts, budget, documents=docs, compressed=compressed
                )
                if tuple(read(k) for k in cuts) != truths:
                    raise AssertionError("restore")
                size = sum(map(len, store.frames))
                if size != brute(pairs, budget):
                    raise AssertionError("placement")
                results.append(
                    {"budget": budget, "bytes": size, "full": list(store.plan.full)}
                )
            yield {
                "case": name,
                "zlib": zlib.ZLIB_RUNTIME_VERSION if compressed else None,
                "costs": costs,
                "placement": results,
                "sha256": sha256(
                    b"".join(sha256(t).digest() for t in truths)
                ).hexdigest(),
            }


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True), flush=True)
