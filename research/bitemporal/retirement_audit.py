"""Stress irreversible rule replacement and stale index occupancy."""

import json
from dataclasses import replace
from functools import partial

from literal_audit import STOP, Q, rule
from literal_delta import Retiring
from literal_guard_audit import CAPACITY, METHODS, WIDTH, stream
from literal_profile import measure

VARIANTS = {name: METHODS[name] for name in ("dependent", "literal", "bounded")}
VARIANTS["retiring"] = partial(Retiring, capacity=CAPACITY)


def revisions(replaced):
    initial, *changes = stream(4, 0, 1)
    yield initial
    k = 1
    for i, group in enumerate(changes):
        if i and i % 6 == 0:
            k += 1
            # Keep four policy writes even for the unaffected control.
            batch = []
            for j in range(4):
                slot = j if j < replaced else j + 4
                prior = initial[slot]
                sign = "oppose" if (j + i // 6) % 2 else "support"
                batch.append(
                    rule(str(slot), k, sign, 0, 4, prior.requires, prior.unless)
                )
            yield tuple(batch)
        k += 1
        yield tuple(replace(f, recorded=k) for f in group)


def audit(replaced):
    rows = tuple(revisions(replaced))
    traces = {}
    for name in ("bounded", "retiring"):
        view = VARIANTS[name](Q, STOP)
        trace = []
        for group in rows:
            view.update(*group)
            # This workload is uniform over valid time. Count only current hot rules.
            keys = {
                (s.rule.slot, s.rule.recorded)
                for s in view.cells(group[0].recorded)[0].steps
                if s.rule.slot[1] in ("0", "1", "2", "3")
            }
            used = CAPACITY - view.remaining
            live = len(keys.intersection(view._polarity)) * WIDTH
            assert 0 <= live <= used <= CAPACITY
            if name == "retiring":
                assert used == live
            trace.append([used, live])
        traces[name] = trace
    return {"replaced": replaced, "occupancy": traces, **measure(rows, VARIANTS)}


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for n in (0, 1, 4):
        print(json.dumps(audit(n), sort_keys=True, separators=(",", ":")), flush=True)
