"""Replay paired synthetic edits and the existing public-source development cases."""

import json
import platform
import sys
import tracemalloc
from hashlib import sha256
from time import perf_counter_ns

import zstandard as zstd

from fact_archive import choose
from fact_archive_audit import brute, examples
from fact_oracle import point
from fact_receipt import expected, packet
from patch_audit import CASES, D, prepare, stream
from zstd_history import LEVEL, admit, candidates


def cases():
    for seed in (9531, 9532, 9533):
        for case in CASES:
            prefix, steps = stream(case, seed)
            for count in (2, 32):
                # Preserve the policy, cutoffs, and all six measured edits.
                view = prepare("groups", prefix[:1] + prefix[-count:])
                cuts = tuple(range(33, 40))
                before = packet(view, cuts[0])
                for row in steps[:6]:
                    view.update(*row)
                if before != packet(view, cuts[0]):
                    raise AssertionError("historical mutation")
                yield f"{seed}-{case}-{count}", view, None, cuts
    for name, view, docs in examples():
        yield name, view, docs, tuple(range(view.ledger.head + 1))


def profile(readers, truth):
    # Interleave by position and rotate the first codec. Exclude comparisons.
    samples = {m: [] for m in readers}
    modes = list(readers)
    for r in range(5):
        modes = modes[1:] + modes[:1]
        for i in reversed(range(len(truth))):
            for m in modes:
                read = readers[m]
                start = perf_counter_ns()
                value = read(i)
                samples[m].append(perf_counter_ns() - start)
                if value != truth[i]:
                    raise AssertionError("timed read")
    peaks = {}
    for m, read in readers.items():
        tracemalloc.start()
        try:
            for i in reversed(range(len(truth))):
                read(i)
            peaks[m] = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
    return {"read_ns": samples, "python_peak_bytes": peaks}


def records(timed=False):
    for case, view, docs, cuts in cases():
        truth = tuple(expected(view.ledger, k, documents=docs) for k in cuts)
        sent = tuple(packet(view, k, documents=docs) for k in cuts)
        if sent != truth:
            raise AssertionError(("full proof", case))
        ledger = view.ledger
        days = (ledger.stop - ledger.query.valid).days
        for k in cuts:
            for i in range(days):
                day = ledger.query.valid + i * D
                if view.read(day, k) != point(ledger, day, k):
                    raise AssertionError(("daily replay", case, day, k))
        writer, trusted = candidates(sent), candidates(truth)
        data = {
            "case": case,
            "days_checked": days * len(cuts),
            "cuts": cuts,
            "raw": list(map(len, truth)),
            "hashes": [sha256(t).hexdigest() for t in truth],
            "python": platform.python_version(),
            "zstd": [zstd.__version__, zstd.ZSTD_VERSION, zstd.backend, LEVEL],
            "placements": [],
        }
        budgets = (2,) if timed else (0, 1, 2, 4, len(cuts) - 1)
        for b in dict.fromkeys(budgets):
            readers = {}
            result = {"budget": b, "bytes": {}, "tags": {}}
            for mode, pairs in writer.items():
                store = choose(pairs, b)
                readers[mode] = admit(store, b, trusted[mode], truth)
                cost = sum(map(len, store.frames))
                if cost != brute(pairs, b):
                    raise AssertionError(("price", case, b, mode))
                for i in reversed(range(len(cuts))):
                    if readers[mode](i) != truth[i]:
                        raise AssertionError(("read", case, b, mode))
                result["bytes"][mode] = cost
                result["tags"][mode] = "".join(chr(f[0]) for f in store.frames)
            sizes = result["bytes"]
            if sizes["joint"] > min(sizes.values()) or sizes["dicts"] > min(
                sizes["whole"], sizes["tail"]
            ):
                raise AssertionError("dominated union")
            if timed:
                result.update(profile(readers, truth))
            data["placements"].append(result)
        yield data


if __name__ == "__main__":
    if sys.argv[1:] not in ([], ["--profile"]):
        raise SystemExit("usage: zstd_audit.py [--profile]")
    for row in records(timed="--profile" in sys.argv):
        print(json.dumps(row, sort_keys=True), flush=True)
