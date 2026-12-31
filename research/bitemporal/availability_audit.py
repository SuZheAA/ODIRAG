"""Exhaust frozen public archive states, then walk every directed pair once."""

import json
from collections import Counter
from hashlib import sha256

from availability import Availability, Changes
from incremental import Indexed
from reference import batch
from replay import export
from source_audit import archive, cases
from source_bundle import pack
from source_receipt import issue


def _register(docs):
    rows, groups, probes, direct = [], [], [], []
    for name, log, panel in cases():
        index = Indexed.replay(panel, log)
        requests, wires, members = [], [], []
        for k in range(log.head + 1):
            for i, q in enumerate(panel):
                wire = export(batch(log, q, k))
                if wire != export(index.proof(i, k)):
                    raise AssertionError((name, k, i))
                req = (q, k)
                receipt = issue(wire, log, q, k, docs)
                members.append(len(probes))
                probes.append((wire, log, q, k, receipt))
                requests.append(req)
                wires.append(wire)
                rows.append((pack(log, (req,), (wire,), docs), log, (req,)))
                groups.append((members[-1],))
                direct.append(
                    {s["xml"] for s in json.loads(receipt)["sources"]}
                    if receipt is not None
                    else set()
                )
        bundle = pack(log, tuple(requests), tuple(wires), docs)
        rows.append((bundle, log, tuple(requests)))
        groups.append(tuple(members))
        direct.append(set().union(*direct[-len(members) :]))
    return tuple(rows), groups, probes, direct


def _replay(probe, available):
    wire, log, q, k, expected = probe
    try:
        actual = issue(wire, log, q, k, available)
    except ValueError as exc:
        if not str(exc).startswith("missing source bytes: "):
            raise
        return False
    if actual != expected:
        raise AssertionError(("receipt drift", q, k))
    return True


def _oracle(urls, docs, groups, probes, direct):
    # Replay each complete request once per subset. No index, read-set or
    # receipt dependency list is consulted to decide whether replay succeeds.
    accepted, subsets = [], []
    for mask in range(1 << len(urls)):
        subset = {u: docs[u] for j, u in enumerate(urls) if mask & (1 << j)}
        ok = [_replay(probe, subset) for probe in probes]
        accepted.append(
            {i for i, group in enumerate(groups) if all(ok[p] for p in group)}
        )
        subsets.append(set(subset))
    full = len(accepted) - 1
    needs = [
        {url for j, url in enumerate(urls) if i not in accepted[full ^ (1 << j)]}
        for i in range(len(groups))
    ]
    expected = []
    counts = {
        key: Counter(direct_false_ready=0, direct_false_blocked=0)
        for key in ("single", "panel")
    }
    for mask, available in enumerate(subsets):
        missing = tuple(
            frozenset(files - available) if files else None for files in needs
        )
        expected.append(missing)
        for i, group in enumerate(groups):
            passed = i in accepted[mask]
            if passed != (not missing[i]):
                raise AssertionError(("non-conjunctive dependency", mask, i))
            c = counts["single" if len(group) == 1 else "panel"]
            if not needs[i]:
                c["empty"] += 1
                continue
            c["ready" if passed else "blocked"] += 1
            if direct[i] <= available and not passed:
                c["direct_false_ready"] += 1
            if not direct[i] <= available and passed:
                c["direct_false_blocked"] += 1
    return expected, counts


def walk(size):
    """Order-two de Bruijn cycle, including self-loops and a closing zero."""
    for i in range(size):
        yield i
        for j in range(i + 1, size):
            yield i
            yield j
    yield 0


def audit():
    docs = archive()
    urls = sorted(docs)
    rows, groups, probes, direct = _register(docs)
    expected, states = _oracle(urls, docs, groups, probes, direct)
    size = len(expected)
    local = Availability(rows)
    full = Availability(rows, fanout_limit=0)
    counts = Counter()
    by_width = {w: Counter() for w in range(len(urls) + 1)}
    path = walk(size)
    seen = bytearray(size * size)
    prev = next(path)
    for curr in path:
        edge = prev * size + curr
        if seen[edge]:
            raise AssertionError(("duplicate edge", prev, curr))
        seen[edge] = 1
        delta = {
            url: docs[url] if curr & (1 << j) else None
            for j, url in enumerate(urls)
            if (curr ^ prev) & (1 << j)
        }
        before, after = expected[prev], expected[curr]
        changed = frozenset(
            i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b
        )
        lost = frozenset(i for i in changed if not before[i])
        restored = frozenset(i for i in changed if not after[i])
        for panel, rebuilt in ((local, False), (full, bool(delta))):
            result = panel.update(delta)
            if result != Changes(changed, lost, restored, rebuilt):
                raise AssertionError(("delta", prev, curr, result))
            if tuple(panel.missing(i) for i in range(len(rows))) != after:
                raise AssertionError(("missing set", prev, curr))
        metrics = {
            "edges": 1,
            "changed": len(changed),
            "lost": len(lost),
            "restored": len(restored),
            "still_blocked": len(changed - lost - restored),
        }
        counts.update(metrics)
        by_width[len(delta)].update(metrics)
        prev = curr
    if not all(seen):
        raise AssertionError("incomplete transition coverage")
    return {
        "files": urls,
        "rows": len(rows),
        "single_replays": len(probes) * size,
        "states": states,
        "totals": counts,
        "by_files_flipped": by_width,
        "oracle_sha256": sha256(
            json.dumps(
                [
                    [sorted(m) if m is not None else None for m in state]
                    for state in expected
                ],
                separators=(",", ":"),
            ).encode()
        ).hexdigest(),
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
