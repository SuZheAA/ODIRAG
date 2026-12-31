"""Post-hoc static control, explicitly accounting for candidate scoring passes."""

import json
from itertools import chain

import delta_probe
import probe_audit
from rank_probe import probe


def records():
    shifts = (
        (f"many-{int(many)}-{i}", current, True)
        for many, i, _, current in delta_probe.cases()
    )
    for name, snapshot, improvable in chain(probe_audit.inputs(), shifts):
        runs = []
        for budget in (1, 2, 16):
            result = probe(snapshot, priority="joint", budget=budget)
            found = result.packet is not None
            if found and not improvable:
                raise AssertionError((name, budget))
            runs.append(
                [
                    budget,
                    result.attempts,
                    result.deletion_checks,
                    found,
                    result.joint_candidates,
                    result.joint_group_visits,
                ]
            )
        yield {"case": name, "improvable": improvable, "joint": runs}


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, separators=(",", ":")))
