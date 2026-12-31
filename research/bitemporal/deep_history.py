"""Synthetic same-slot revisions and two alternative ways to display the winners."""

from fact_public import obs
from literal_audit import DAY, D, Q, rule

DAYS = 12
STOP = DAY + DAYS * D
KEYS = tuple(f"test-{i}" for i in range(8))
BANDS = ((2, 10), (4, 8), (3, 5), (7, 9), (5, 7), (2, 6), (6, 10))


def stream(shape, depth):
    if shape not in ("whole", "islands"):
        raise ValueError(shape)
    yield (
        rule("shared", 1, "support", 0, DAYS, rank=2),
        rule("left", 1, "support", 0, 6, rank=2),
        rule("right", 1, "support", 6, DAYS, rank=2),
        *(obs(Q, 1, key, 0, DAYS, i < 4, "initial") for i, key in enumerate(KEYS)),
    )
    for i in range(depth):
        k = 2 * i + 2
        a, b = (2, 10) if shape == "whole" else BANDS[i % len(BANDS)]
        if i % 11 == 7:
            yield (rule("veto", k, "withdraw", a, b),)
        else:
            yield (rule("veto", k, "oppose", a, b, KEYS[:4], KEYS[4:]),)
        yield (obs(Q, k + 1, KEYS[0], 0, DAYS, (False, None, True)[i % 3], "update"),)


def prices(view, k):
    return {
        (s.rule.evidence.document_id, s.rule.version): {
            "left": 2,
            "right": 2,
            "shared": 3,
            "veto": 1 + s.rule.recorded % 5,
        }[s.rule.evidence.document_id]
        for cell in view.cells(k)
        for s in cell.steps
    }
