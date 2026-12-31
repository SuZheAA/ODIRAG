"""Bounded replay checks. Offline placements are excluded from online timings."""

import json
import platform
from collections import Counter
from functools import partial
from hashlib import sha256

from certificate import verify
from checkpoint_check import check
from checkpoint_plan import optimize
from checkpoints import EMPTY, Checkpoints, Frame, restore
from counted_audit import Comparison, profile
from mixed import inputs
from model import Log
from reference import batch
from replay import export
from retention import SOURCE
from scaling import measure

BUDGETS = (0, 1, 4, 16)
ONLINE = {"bound4": 4, "bound16": 16}
METHODS = ("count_row", "count_slot", *ONLINE)


class Trial(Comparison):
    def __init__(self, method, queries):
        if method in ONLINE:
            self.method = method
            self.engine = Checkpoints(queries, budget=ONLINE[method])
        else:
            super().__init__(method, queries)

    def advance(self, events):
        if self.method in ONLINE:
            work = self.engine.update(*events)
            self.output = self.engine.proofs
            return work
        return super().advance(events)


def encode(proofs, budget):
    # Use adjacent full outputs, not the online engine's dirty flags or payloads.
    entries = []
    previous = {}
    for proof in proofs:
        delta = tuple(s for s in proof.steps if previous.get(s.rule.slot) != s)
        if delta:
            entries.append((proof, delta))
            previous = {s.rule.slot: s for s in proof.steps}
    widths = tuple((len(p.steps), len(d)) for p, d in entries)
    plan = optimize(widths, budget)
    optimum = check(widths, budget, plan)
    if optimum is None:
        raise AssertionError("invalid placement certificate")
    full = set(plan.full)
    row = [EMPTY]
    for j, (proof, delta) in enumerate(entries):
        if j in full:
            base, payload = len(row), proof.steps
        else:
            base, payload = row[-1].base, delta
        row.append(Frame(proof.cutoff, proof.status, base, payload))
    return row, widths, plan, optimum


def stats(row, budget):
    replay = peak = refs = base = 0
    for j, f in enumerate(row):
        if f.base == j:
            replay, base = 0, j
        else:
            replay += len(f.payload)
        if replay > budget or f.base != base:
            raise AssertionError("replay bound")
        peak = max(replay, peak)
        refs += len(f.payload)
    return refs, peak


def audit(panel, stream):
    frozen = Log(tuple(e for delta in stream for e in delta))
    views = {b: Checkpoints(panel, budget=b) for b in BUDGETS}
    controls = [Comparison(m, panel) for m in METHODS[:2]]
    saved = [[] for q in panel]
    for delta in stream:
        k = delta[0].recorded
        target = tuple(batch(frozen, q, k) for q in panel)
        for view in views.values():
            view.update(*delta)
            if view.proofs != target:
                raise AssertionError(("online", k))
        for control in controls:
            control.advance(delta)
            if control.output != target:
                raise AssertionError(("control", k))
        for history, proof in zip(saved, target, strict=True):
            if not verify(export(proof), frozen, proof.query, k):
                raise AssertionError(("certificate", k))
            history.append(proof)
    results = {}
    for b, engine in views.items():
        digest = sha256()
        counts = Counter()
        for i, past in enumerate(saved):
            packed, widths, plan, optimum = encode(past, b)
            digest.update(repr((i, widths, plan)).encode())
            online = engine._history[i]
            cost, peak = stats(online, b)
            offline, other = stats(packed, b)
            if cost < optimum or offline != optimum or len(online) != len(packed):
                raise AssertionError("storage cost")
            if b == 0 and cost != sum(size for size, _ in widths):
                raise AssertionError("zero budget")
            counts["rows"] += 1
            counts["online_refs"] += cost
            counts["optimal_refs"] += optimum
            counts["suboptimal_rows"] += int(cost > optimum)
            counts["online_max"] = max(counts["online_max"], peak)
            counts["offline_max"] = max(counts["offline_max"], other)
            for p in past:
                if (
                    engine.proof(i, p.cutoff) != p
                    or restore(packed, p.query, p.cutoff) != p
                ):
                    raise AssertionError(("history", b, i, p.cutoff))
                if b == 0 and any(c.history(i, p.cutoff) != p for c in controls):
                    raise AssertionError("historical control")
        results[str(b)] = dict(counts, plan_sha256=digest.hexdigest())
    return {"proofs": len(panel) * len(stream), "placements": results}


def experiment(seed, case, fingerprint):
    panel, stream = inputs(seed, case)
    if sha256(repr((panel, stream)).encode()).hexdigest() != fingerprint:
        raise ValueError("input drift")
    evidence = audit(panel, stream)
    samples, summary = measure(
        panel,
        stream,
        METHODS,
        trial_type=Trial,
        profile=partial(profile, trial_type=Trial),
    )
    return {
        "seed": seed,
        "case": case,
        "input_sha256": fingerprint,
        "audit": evidence,
        "samples": samples,
        "summary": summary,
    }


if __name__ == "__main__":
    with SOURCE.open() as f:
        header = json.loads(next(f))
        header.pop("limit")
        header.update(
            python=platform.python_version(),
            machine=platform.machine(),
            methods=METHODS,
            budgets=BUDGETS,
        )
        print(json.dumps(header), flush=True)
        for cell, row in zip(header["cells"], map(json.loads, f), strict=True):
            if cell != [row["seed"], row["case"]]:
                raise ValueError("misaligned input")
            print(
                json.dumps(experiment(*cell, row["input_sha256"]), sort_keys=True),
                flush=True,
            )
