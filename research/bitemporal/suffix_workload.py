"""Nonuniform evidence cells, overlapping old versions and sparse knowledge time."""

from fact_public import obs
from literal_audit import DAY, D, Q, rule

DAYS = 192
WIDTH = 8
CAPACITY = 8 * WIDTH
DEPTH = 512
POSITIONS = ("short", "prefix", "tail")


def engine(cls, n=DAYS):
    return cls(Q, DAY + n * D, capacity=CAPACITY)


def schedule(position, slots, gap):
    # Every world has the same ticks, global rule cutoffs and observation times.
    if position not in POSITIONS:
        raise ValueError(position)
    keys = tuple(f"k{i}" for i in range(WIDTH))

    def padding(k, where):
        n = DEPTH if position == where else 0
        return tuple(rule(f"outside-{j}", k, "support", -3, -1) for j in range(n))

    def versions(k, a, b, sign):
        return tuple(
            rule(f"slot-{j}", k, sign, a, b, keys[::2], keys[1::2])
            for j in range(slots)
        )

    yield (
        rule("backup", 1, "support", 0, DAYS),
        *padding(1, "prefix"),
        *(obs(Q, 1, name, 0, DAYS, i % 2 == 0, "base") for i, name in enumerate(keys)),
        *(
            obs(Q, 1, f"marker{i}", i, i + 1, True, "simulated")
            for i in range(DAYS)
            if i % 9 in (0, 2, 5)
        ),
    )
    yield versions(3, 20, 28, "support")
    yield versions(6, 24, 28, "oppose")
    yield (obs(Q, 8, keys[0], 20, 28, False, "correction"),)
    yield (rule("outside-anchor", 11, "support", -2, -1), *padding(11, "tail"))
    # Same-tick fact reactivates a surviving counterexample on the final day.
    yield (
        *(rule(f"slot-{j}", 15, "withdraw", 20, 28 - int(gap)) for j in range(slots)),
        obs(Q, 15, keys[0], 20, 28, True, "restored"),
    )
