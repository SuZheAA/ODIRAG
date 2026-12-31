"""Deterministic RP-4 fragmentation controls. All observations are synthetic."""

from fact_public import obs
from literal_audit import DAY, D, Q, rule

WIDTH = 12
CAPACITY = 2 * WIDTH
CASES = ("first", "last", "local", "alternate")
SIZES = (8, 64, 256)


def schedule(days, case):
    # The two slots alternate between being edited and being left alone.
    # Half the dates have a one-day extra observation. Equal policy inputs
    # on adjacent days still have different complete evidence.
    end = days if case != "local" else 1
    keys = tuple(f"c{i}" for i in range(WIDTH))

    def policy(name, k, a, b):
        return rule(
            name, k, "oppose" if k % 3 else "support", a, b, keys[::2], keys[1::2]
        )

    yield (
        *(policy(s, 1, 0, end) for s in ("a", "b")),
        *(rule(str(i), 1, "support", 0, days) for i in range(6)),
        *(obs(Q, 1, x, 0, days, i % 2 == 0, "initial") for i, x in enumerate(keys)),
        *(obs(Q, 1, f"m{i}", i, i + 1, True, "marker") for i in range(0, days, 2)),
    )
    yield (obs(Q, 2, keys[0], 0, end, False, "index"),)
    for i in range(8):
        k = 3 + 2 * i
        target = "a" if i % 2 == 0 else "b"
        if case == "first":
            a, b = 1, days
        elif case == "last":
            a, b = 0, days - 1
        elif case == "local":
            a, b = 0, 1
        elif case == "alternate":
            # Remove first one side and then the last surviving day.
            a, b = (0, days - 1) if i % 4 < 2 else (days - 1, days)
        else:
            raise ValueError(case)
        yield (policy(target, k, a, b),)
        yield (obs(Q, k + 1, keys[0], a, b, i % 2 == 0, "flip"),)


def engine(cls, days):
    return cls(Q, DAY + days * D, capacity=CAPACITY)
