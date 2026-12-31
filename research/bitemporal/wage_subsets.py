"""Exhaustive availability controls for the pinned wage-chain receipt."""

import json
from collections import Counter
from itertools import combinations, permutations

from policy_pilot import SOURCES, STOP, queries
from replay import export
from source_audit import archive
from wage_check import receipt, verify_chain
from wage_panel import WagePanel


def obligations(prefix, day):
    """By inspection of admission order and dates, without reading any proof."""
    visible = {r for r in prefix if r.start <= day < STOP}
    if not visible:
        return set(), set()
    winner = max(visible, key=lambda r: r.start)
    # All visible amendments belong to the chain. The first higher amendment
    # already present when the winner arrived also justifies its write limit.
    older_batch = prefix[: prefix.index(winner)]
    candidates = [s for s in older_batch if s.start > winner.start]
    if candidates:
        visible.add(min(candidates, key=lambda r: r.start))
    return {winner}, visible


def audit(order, archive_bytes):
    panel = queries()
    engine = WagePanel(panel)
    stats = Counter()
    docs = {}
    for k in range(len(order) + 1):
        if k:
            row = order[k - 1]
            docs[row.url] = archive_bytes[row.url]
            engine.admit(row.instrument, docs[row.url])
        prefix = order[:k]
        names = tuple(s.instrument for s in prefix)
        for i, q in enumerate(panel):
            wire = export(engine.proof(i))
            packet = receipt(wire, names, q, docs)
            selected, required = obligations(prefix, q.valid)
            stats["snapshots"] += 1
            if required != selected:
                stats["extra_sources_needed"] += 1
            costs = []
            for size in range(k + 1):
                for subset in combinations(prefix, size):
                    supplied = {s.url: docs[s.url] for s in subset}
                    accepted = verify_chain(packet, wire, names, q, supplied)
                    if accepted != required.issubset(subset):
                        raise AssertionError((names, q.valid, size, accepted))
                    stats["subsets"] += 1
                    if accepted:
                        stats["accepted"] += 1
                        costs.append((sum(map(len, supplied.values())), set(subset)))
                    elif selected.issubset(subset):
                        stats["selected_present_but_insufficient"] += 1
            # This is a single-query cost over raw XML bytes, excluding
            # proof, trusted manifest, prefix and any cross-query sharing.
            minimum = min(cost for cost, _ in costs)
            if [group for cost, group in costs if cost == minimum] != [required]:
                raise AssertionError("unexpected minimum")
            stats["minimum_xml_bytes_sum"] += minimum
            stats["selected_xml_bytes_sum"] += sum(len(docs[s.url]) for s in selected)
    return {"order": [s.instrument for s in order], "counts": dict(stats)}


def records():
    docs = archive()
    for order in permutations(SOURCES):
        yield audit(order, docs)


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True))
