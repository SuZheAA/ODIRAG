"""Paired size audit on frozen public development workloads."""

import json
from collections import Counter
from hashlib import sha256

from checkpoint_bytes import package
from checkpoint_verify import review
from mixed import inputs
from model import Log
from reference import batch
from retention import SOURCE


def audit(log, panel, budget):
    counts = Counter()
    digest = sha256()
    head = log.head
    for q in panel:
        ticks = sorted(
            {
                e.recorded
                for e in log.events
                if e.region == q.region
                and e.claim == q.claim
                and e.start <= q.valid < e.end
            }
        )
        proofs = tuple(batch(log, q, k) for k in ticks)
        costs = []
        for mode, key in ((False, "refs"), (True, "bytes")):
            packet, plan = package(q, head, proofs, budget, by_bytes=mode)
            if not review(packet, plan, log, q, head, budget, by_bytes=mode):
                raise AssertionError("rejected history")
            digest.update(sha256(packet).digest())
            counts[key + "_length"] += len(packet)
            costs.append(len(packet))
        if costs[1] > costs[0]:
            raise AssertionError("missed byte optimum")
        counts["shorter"] += int(costs[1] < costs[0])
        counts["rows"] += 1
    return dict(counts, sha256=digest.hexdigest())


def records():
    with SOURCE.open() as f:
        header = json.loads(next(f))
        for cell, row in zip(header["cells"], map(json.loads, f), strict=True):
            panel, stream = inputs(*cell)
            fingerprint = sha256(repr((panel, stream)).encode()).hexdigest()
            if fingerprint != row["input_sha256"]:
                raise ValueError("input drift")
            log = Log(tuple(e for delta in stream for e in delta))
            yield {"cell": cell, "input_sha256": fingerprint, **audit(log, panel, 16)}


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True), flush=True)
