"""Synthetic ablation on partial sharing, mixed evidence gaps and dense edits."""

import json
from functools import partial
from itertools import product

from fact_public import obs
from literal_audit import STOP, Q, rule
from literal_delta import Guarded
from literal_profile import FACTORIES, measure

WIDTH = 80
SLOTS = 8
BLOCK = WIDTH // 2
CAPACITY = WIDTH * 4
METHODS = {
    "dependent": FACTORIES["dependent"],
    "literal": FACTORIES["literal"],
    "guard": partial(Guarded, capacity=WIDTH * SLOTS),
    "bounded": partial(Guarded, capacity=CAPACITY),
}


def stream(fanout, gaps, edits):
    """Each rule sees half shared and half private conditions. Edit only hot keys."""
    groups = ("hot", "cold", *map(str, range(SLOTS)))
    blocks = {g: tuple(f"{g}-{i}" for i in range(BLOCK)) for g in groups}
    rules = []
    for i in range(SLOTS):
        keys = blocks["hot" if i < fanout else "cold"] + blocks[str(i)]
        rules.append(
            rule(
                str(i),
                1,
                "oppose" if i % 3 == 0 else "support",
                0,
                4,
                keys[::2],
                keys[1::2],
            )
        )

    def value(i):
        return None if i >= BLOCK - gaps else i % 2 == 0

    # Unknown values are explicit. Keep the ledger size fixed across cells.
    initial = tuple(
        obs(Q, 1, name, 0, 4, value(i), "initial")
        for names in blocks.values()
        for i, name in enumerate(names)
    )
    yield tuple(rules) + initial
    for j in range(24):
        # Change a known value on narrow edits. Dense edits also fill old gaps.
        begin = (j // 2) % (BLOCK - gaps) if edits == 1 else 0
        yield tuple(
            obs(
                Q,
                j + 2,
                blocks["hot"][i],
                0,
                4,
                value(i) if j % 2 else i % 2 != 0,
                "simulated",
            )
            for i in range(begin, begin + edits)
        )


def audit(fanout, gaps, edits):
    rows = tuple(stream(fanout, gaps, edits))
    usage = {}
    for name, capacity in (("guard", WIDTH * SLOTS), ("bounded", CAPACITY)):
        view = METHODS[name](Q, STOP)
        for i, row in enumerate(rows):
            report = view.update(*row)
            assert not report.rebuilt
            assert report.evaluated == (fanout if i else SLOTS)
        usage[name] = capacity - view.remaining
    return {
        "fanout": fanout,
        "gaps_per_rule": 2 * gaps,
        "edits": edits,
        "positions": usage,
        **measure(rows, METHODS),
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for case in product((1, 4, 8), (0, 10, 30), (1, BLOCK)):
        print(
            json.dumps(audit(*case), sort_keys=True, separators=(",", ":")), flush=True
        )
