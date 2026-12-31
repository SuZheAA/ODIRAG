"""Bounded per-row audit of transient zero crossings within atomic batches."""

import json
from collections import Counter
from fractions import Fraction
from functools import cache
from hashlib import sha256
from math import factorial

from counted_proofs import CountedProofs
from mixed import inputs
from retention import SOURCE


def votes(proof):
    return {
        step.rule.slot: (step.rule.priority, step.rule.effect, step.state)
        for step in proof.steps
        if step.state in ("active", "pending")
    }


def quiet_fraction(old, new):
    """Uniform permutation of distinct slot writes. No intermediate zero crossing."""
    start = Counter(old.values())
    if start.keys() != set(new.values()):
        return Fraction(0)
    moves = [
        (old.get(slot), new.get(slot))
        for slot in sorted(old.keys() | new.keys())
        if old.get(slot) != new.get(slot)
    ]
    n = len(moves)
    if n > 11:
        raise ValueError("bounded audit only")
    # The count vector depends only on the subset already moved. None is no vote.
    # Keys untouched by any removal cannot cross zero given equal endpoint sets.
    risks = {a for a, _ in moves if a is not None}
    masks = [
        (
            start[key],
            sum(1 << j for j, (a, _) in enumerate(moves) if a == key),
            sum(1 << j for j, (_, b) in enumerate(moves) if b == key),
        )
        for key in risks
    ]

    @cache
    def paths(done):
        if done == 0:
            return 1
        for count, minus, plus in masks:
            if count + (done & plus).bit_count() == (done & minus).bit_count():
                return 0
        return sum(paths(done ^ (1 << j)) for j in range(n) if done & (1 << j))

    total = paths((1 << n) - 1)
    paths.cache_clear()
    return Fraction(total, factorial(n))


def analyze(panel, stream):
    forward = CountedProofs(panel, per_slot=False)
    backward = CountedProofs(panel, per_slot=True)
    stats = Counter()
    expected = Fraction()
    for tick, delta in enumerate(stream):
        before = forward.proofs
        forward.update(*delta)
        backward.update(*reversed(delta))
        after = forward.proofs
        if after != backward.proofs or forward.touched != backward.touched:
            raise AssertionError("order changed full proofs")
        if not tick:
            continue
        for i in forward.touched:
            a, b = votes(before[i]), votes(after[i])
            quiet = quiet_fraction(a, b)
            left, right = i not in forward.crossed, i not in backward.crossed
            if quiet in (0, 1) and (left != quiet or right != quiet):
                raise AssertionError("impossible crossing")
            if set(a.values()) != set(b.values()):
                stats["endpoint_change"] += 1
            elif not quiet:
                stats["forced_transient"] += 1
            elif quiet == 1:
                stats["always_quiet"] += 1
            else:
                stats["depends_on_order"] += 1
            expected += quiet
            stats["forward_quiet"] += left
            stats["reverse_quiet"] += right
            stats["flipped"] += left != right
            stats["touched"] += 1
    return {"counts": dict(stats), "expected_quiet": str(expected)}


def records():
    with SOURCE.open() as f:
        header = json.loads(next(f))
        for cell, row in zip(header["cells"], map(json.loads, f), strict=True):
            panel, stream = inputs(*cell)
            fingerprint = sha256(repr((panel, stream)).encode()).hexdigest()
            if fingerprint != row["input_sha256"]:
                raise ValueError("input drift")
            yield {"cell": cell, "input_sha256": fingerprint, **analyze(panel, stream)}


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True))
