"""Full proof maintenance under insertions, withdrawals and threshold crossings."""

import json
import platform
from hashlib import sha256
from itertools import product
from random import Random

from benchmark import LIMIT, SIZE, SLOTS, synthetic_rule, workload
from scaling import SEEDS, audit, measure

METHODS = ("batch", "naive", "splice", "indexed", "ordered")
ROUNDS = {"growth": 48, "mixed": 48, "long": 256}


def inputs(seed, case):
    queries, _ = workload("sparse", 0)
    rng = Random(seed)
    stream = [tuple(synthetic_rule(rng, s, 1, 0, SIZE) for s in range(SLOTS))]
    for i in range(1, ROUNDS[case] + 1):
        tick = i + 1
        if case == "long":
            span = 1 if i % 2 else 6
            batch = [
                synthetic_rule(
                    rng,
                    rng.randrange(SLOTS),
                    tick,
                    rng.randrange(SIZE + 1 - span),
                    span,
                )
            ]
        elif case == "mixed" and i % 6 == 0:
            # Ten complete intervals and one partial, changing the route by one pair.
            span = 16 if i % 12 else 17
            batch = [
                synthetic_rule(rng, s, tick, 0, SIZE if s < 10 else span)
                for s in range(11)
            ]
        else:
            first, second = rng.sample(range(SLOTS), 2)
            start, span = (0, SIZE) if case == "growth" else (rng.randrange(14), 8)
            offset = 0 if case == "growth" else 2
            batch = [
                revision(rng, first, tick, start, span, False),
                revision(rng, second, tick, start + offset, span, True),
            ]
            if case == "growth" or i % 4 == 0:
                batch.append(revision(rng, SLOTS + i, tick, start, span, False))
        rng.shuffle(batch)
        stream.append(tuple(batch))
    return queries, tuple(stream)


def revision(rng, slot, tick, start, span, withdraw):
    # Condition the existing synthetic generator on the requested event kind.
    while True:
        rule = synthetic_rule(rng, slot, tick, start, span)
        if (rule.effect == "withdraw") == withdraw:
            return rule


class Impact:
    """Derive counters from adjacent batch outputs and a direct interval cross join."""

    def __init__(self):
        self.previous = None
        self.pairs = []
        self.rebuilds = []
        self.overwrites = []

    def __call__(self, events, proofs, report):
        k = events[0].recorded
        pairs = sum(
            e.start <= p.query.valid < e.end
            and (e.claim, e.region) == (p.query.claim, p.query.region)
            for p in proofs
            for e in events
        )
        if self.previous is None:
            affected = tuple(i for i, p in enumerate(proofs) if p.steps)
            decisions = tuple(i for i, p in enumerate(proofs) if p.status != "unknown")
            prior_size = 0
        else:
            before = self.previous
            affected = tuple(
                i for i, p in enumerate(proofs) if p.steps != before[i].steps
            )
            decisions = tuple(
                i for i, p in enumerate(proofs) if p.status != before[i].status
            )
            prior_size = sum(len(p.steps) for p in before)
        current_size = sum(len(p.steps) for p in proofs)
        overwritten = pairs - (current_size - prior_size)
        rebuilt = pairs > LIMIT
        if (
            report.cutoff != k
            or report.affected != affected
            or report.decisions != decisions
            or report.overwritten != overwritten
            or report.evaluated != (current_size if rebuilt else pairs)
            or report.rebuilt != rebuilt
        ):
            raise AssertionError(("impact vs batch", k, report))
        self.pairs.append(pairs)
        self.overwrites.append(overwritten)
        if rebuilt:
            self.rebuilds.append(k)
        self.previous = proofs


def experiment(seed, case):
    queries, stream = inputs(seed, case)
    impact = Impact()
    counts = audit(queries, stream, METHODS[1:], inspect_update=impact)
    samples, summary = measure(queries, stream, METHODS)
    return {
        "seed": seed,
        "case": case,
        "input_sha256": sha256(repr((queries, stream)).encode()).hexdigest(),
        "audit": counts,
        "pairs": impact.pairs,
        "overwrites": impact.overwrites,
        "rebuild_cutoffs": impact.rebuilds,
        "samples": samples,
        "summary": summary,
    }


if __name__ == "__main__":
    cells = list(product(SEEDS, ROUNDS))
    Random(20261226).shuffle(cells)
    header = {
        "python": platform.python_version(),
        "machine": platform.machine(),
        "cells": cells,
        "methods": METHODS,
        "queries": SIZE,
        "limit": LIMIT,
    }
    print(json.dumps(header), flush=True)
    for cell in cells:
        print(json.dumps(experiment(*cell), sort_keys=True), flush=True)
