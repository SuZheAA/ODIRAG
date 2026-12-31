"""Exhaustive pricing controls. The direct oracle only sees the fixture semantics."""

import json
from itertools import combinations, product

from fact_public import obs
from fact_receipt import packet
from joint_display import decide, extend, propose
from literal_audit import DAY, D, Q, rule
from suffix_retirement import Suffix

A = ("shared", "1")
B = ("left", "1")
C = ("right", "2")
W = ("left", "2")
V = ("veto", "4")
P = {A: 3, B: 2, C: 2, W: 1}
GRANTS = ((1, 4),)


def history(source="second"):
    v = Suffix(Q, DAY + D, capacity=8)
    v.update(
        rule("shared", 1, "support", 0, 1, rank=2),
        rule("left", 1, "support", 0, 1, rank=2),
        obs(Q, 1, "x", 0, 1, True, "first"),
    )
    v.update(
        rule("left", 2, "withdraw", 0, 1), rule("right", 2, "support", 0, 1, rank=2)
    )
    v.update(obs(Q, 3, "x", 0, 1, True, source))
    v.update(rule("veto", 4, "oppose", 0, 1))
    return v


def brute(costs, groups, required):
    # Enumerate all subsets directly. Do not import any optimizer constraints.
    keys = sorted(costs)
    return min(
        (sum(costs[s] for s in items), len(items), items)
        for n in range(len(keys) + 1)
        for items in combinations(keys, n)
        if required.issubset(items) and all(g.intersection(items) for g in groups)
    )


def cases():
    v = history()
    wires = tuple(packet(v, k) for k in range(1, 5))
    for a, b, c in product(range(4), repeat=3):
        p = {A: a, B: b, C: c, W: 1}
        early = brute({A: a, B: b}, ({A, B},), set())
        late = brute({A: a, C: c, W: 1}, ({A, C},), {W})
        target = brute(p, ({A, B}, {A, C}), {W})
        union = sum(p[s] for s in set(early[2] + late[2]))
        assert target[0] <= union <= early[0] + late[0]
        args = (wires[:2], v.ledger, GRANTS, (1, 2), p)
        rough = propose(*args, max_nodes=0)
        uncertain = decide(*args, rough, cap=target[0])
        assert uncertain.status in ("fits", "unresolved")
        assert uncertain.bounds.lower <= target[0] <= uncertain.bounds.upper
        w = propose(*args, max_nodes=64, audit_nodes=64)
        assert w.rank and w.candidate == target[2]
        assert decide(*args, w, cap=target[0] - 1).status == "over"
        assert decide(*args, w, cap=target[0]).display == target[2]
        again = (wires[:3], v.ledger, GRANTS, (1, 2, 3), p)
        updated = extend(*again, p, w)
        assert updated is not None and updated.context != w.context
        assert decide(*again, updated, cap=target[0]).display == target[2]
        full = (wires, v.ledger, GRANTS, (1, 2, 3, 4), {**p, V: 7})
        assert extend(*full, p, updated) is None
        final = propose(*full, max_nodes=64, audit_nodes=64)
        exact = brute(full[-1], ({A, B}, {A, C}, {A, C}, {A, C}), {W, V})
        assert final.candidate == exact[2] and exact[0] == target[0] + 7
        assert decide(*full, final, cap=target[0]).status == "over"
        assert decide(*full, final, cap=exact[0]).display == exact[2]
        yield {
            "prices": [a, b, c],
            "separate": early[0] + late[0],
            "union": union,
            "joint": target[0],
            "selected": w.candidate,
            "zero": uncertain.status,
            "reissued": updated.context,
            "counter": exact[0],
            "final": final.candidate,
        }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for record in cases():
        print(json.dumps(record, sort_keys=True, separators=(",", ":")), flush=True)
