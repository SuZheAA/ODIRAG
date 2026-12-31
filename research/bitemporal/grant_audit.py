"""Small independent F/W/reissue enumeration for disjoint point-read grants."""

import json
from collections import Counter
from hashlib import sha256
from itertools import product

from checkpoint_bytes import _dump
from dated_facts import Observation
from fact_archive import choose
from fact_calendar import Calendar
from fact_patches import Patched
from fact_public import D, Q
from fact_receipt import expected
from granted_receipts import open_grants, pack_grants
from sparse_audit import workloads
from zstd_history import candidates


def prices(raw):
    """No calls to the planner. Price every possible forward predecessor."""
    if not 1 <= len(raw) <= 32:
        raise ValueError("price table limited to 32 targets")
    body = []
    for frame in raw:
        parsed = json.loads(frame)
        parsed[2] = 0
        body.append(_dump(parsed))
    full = [len(f) for f, _ in candidates(raw)["whole"]]
    delta = {
        (i, j): len(candidates((raw[i], raw[j]))["whole"][1][1])
        for j in range(len(raw))
        for i in range(j)
    }
    return body, full, delta


def oracle(raw, table, depth, limit):
    """R leaves the predecessor unchanged. Only the current output is charged."""
    if not 1 <= len(raw) <= 6:
        raise ValueError("enumeration limited to six consecutive targets")
    body, full, delta = table
    best = None
    for tail in product("FWR", repeat=len(raw) - 1):
        cost = work = emitted = prev = 0
        for i, tag in enumerate(("F",) + tail):
            if tag == "R":
                if body[i] != body[prev] or emitted + len(raw[i]) > limit:
                    break
                continue
            if tag == "F":
                cost += full[i]
                emitted = len(raw[i])
                work = 0
            else:
                cost += delta[prev, i]
                emitted += len(raw[i])
                work += 1
            if emitted > limit or work > depth:
                break
            prev = i
        else:
            candidate = (cost, "F" + "".join(tail))
            best = candidate if best is None else min(candidate, best)
    return best


def inputs():
    windows = ((0, 5), (8, 13), (16, 21), (26, 31))
    for name, q, stop, stream, docs in workloads():
        # Materialize no point receipt outside the test grants.
        view = Patched(q, stop)
        for batch in stream:
            view.update(*batch)
        grants = windows if view.ledger.head == 31 else ((0, 2), (4, 7))
        yield name, view, docs, grants
    # Same-value observations; only the second stream overlaps the valid window.
    for overlap in (False, True):
        view = Calendar(Q, Q.valid + 3 * D)
        for k in range(1, 32):
            a = 0 if overlap else 3
            view.update(
                Observation(
                    Q.scope,
                    "unused",
                    k,
                    Q.valid + a * D,
                    Q.valid + (a + 1) * D,
                    False,
                    f"source-{k}",
                )
            )
        yield "inside" if overlap else "outside", view, None, windows


def run(name, view, docs, grants):
    truth = {
        k: expected(view.ledger, k, documents=docs)
        for lo, hi in grants
        for k in range(lo, hi + 1)
    }
    groups = [tuple(truth[k] for k in range(lo, hi + 1)) for lo, hi in grants]
    tables = [prices(raw) for raw in groups]
    cap = len(truth)
    largest = max(map(len, truth.values()))
    plans = []
    for depth, multiplier in product((0, 2), (1, 2, 3)):
        limit = multiplier * largest
        opts = {"max_frames": cap, "documents": docs}
        parts = pack_grants(view, grants, depth, limit, **opts)
        read = open_grants(parts, view.ledger, grants, depth, limit, **opts)
        counts = Counter()
        for k in reversed(range(view.ledger.head + 1)):
            if k in truth:
                if read(k) != truth[k]:
                    raise AssertionError(("wrong proof", name, k))
                counts["restored"] += 1
            else:
                try:
                    read(k)
                except ValueError:
                    counts["denied"] += 1
                else:
                    raise AssertionError(("gap exposed", name, k))
        segments = []
        for raw, tab, part in zip(groups, tables, parts, strict=True):
            direct = choose(
                candidates(raw)["whole"],
                depth,
                sizes=tuple(map(len, raw)),
                byte_limit=limit,
            )
            best, choices = oracle(raw, tab, depth, limit)
            dense = sum(map(len, direct.frames))
            stored = sum(map(len, part.frames))
            if best > min(dense, stored) or not part.frames[0].startswith(b"F"):
                raise AssertionError("incorrect control")
            segments.append(
                {
                    "dense": dense,
                    "stored": stored,
                    "best": best,
                    "choices": choices,
                    "frames": "".join(chr(f[0]) for f in part.frames),
                }
            )
        plans.append(
            {
                "depth": depth,
                "limit": limit,
                "scale": multiplier,
                "counts": dict(counts),
                "segments": segments,
            }
        )
    return {
        "case": name,
        "grants": grants,
        "hashes": {str(k): sha256(v).hexdigest() for k, v in truth.items()},
        "plans": plans,
    }


if __name__ == "__main__":
    for args in inputs():
        print(json.dumps(run(*args), sort_keys=True), flush=True)
