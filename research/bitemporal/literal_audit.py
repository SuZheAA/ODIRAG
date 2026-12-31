"""Three-way edits, full dated proofs and decision-only invalidation traps."""

import json
from collections import Counter
from dataclasses import replace
from itertools import product

from app.policy_intelligence.models import Evidence

from dated_facts import Ledger
from fact_audit import DAY, D, Q
from fact_oracle import point
from fact_public import obs
from fact_receipt import packet, verify
from literal_delta import LiteralPatched
from model import Event
from replay import export

DAYS = tuple(DAY + i * D for i in range(4))
STOP = DAY + 4 * D
VALUES = (True, False, None)


def rule(name, k, sign, a, b, requires=(), unless=(), rank=0):
    text = f"synthetic {name} {k} {sign}"
    return Event(
        ("p", name, "clause"),
        Q.region,
        Q.claim,
        k,
        DAY + a * D,
        DAY + b * D,
        sign,
        rank,
        str(k),
        text,
        Evidence(name, 0, len(text), text),
        requires,
        unless,
    )


def scenario(kind, x, y, u, v):
    base = (
        rule("main", 1, "support", 0, 4, ("x",), ("y",)),
        rule("alternative", 1, "support", 2, 4),
        obs(Q, 1, "x", 0, 4, x, "applicant"),
        obs(Q, 1, "y", 0, 4, y, "registry"),
    )
    if kind == "withdraw":
        base += (rule("veto", 1, "oppose", 0, 4, ("y",), ("x",)),)
        edit = rule("veto", 5, "withdraw", 1, 3)
    elif kind == "reverse":
        edit = rule("main", 5, "oppose", 1, 3, ("y",), ("x",), 1)
    elif kind == "insert":
        edit = rule("veto", 5, "oppose", 1, 3, ("y",), ("x",))
    else:
        raise ValueError(kind)
    return base, (
        obs(Q, 5, "x", -1, 3, u, "correction"),
        obs(Q, 5, "y", 1, 5, v, "exception"),
        edit,
    )


def replay(base, edits, mask, *, limit=4096):
    group = tuple(e for bit, e in enumerate(edits) if mask & (1 << bit))
    ledger = Ledger(Q, STOP).append(*base).append(*group)
    view = LiteralPatched(Q, STOP, limit=limit)
    view.update(*base)
    before = packet(view, 1)
    report = view.update(*reversed(group))
    assert packet(view, 1) == before and verify(before, ledger, 1)
    assert verify(packet(view, 5), ledger, 5)
    old = tuple(point(ledger, d, 1) for d in DAYS)
    new = tuple(point(ledger, d, 5) for d in DAYS)
    assert tuple(view.read(d, 4) for d in DAYS) == old
    assert tuple(view.read(d, 5) for d in DAYS) == new
    for regions, field in (
        (report.observations, lambda p: p[0]),
        (report.steps, lambda p: p[1].steps),
        (report.decisions, lambda p: p[1].status),
    ):
        assert [d for a, b in regions for d in DAYS if a <= d < b] == [
            d for d, x, y in zip(DAYS, old, new, strict=True) if field(x) != field(y)
        ]
    attacks = tuple(reject_stale(view, ledger, old, new)) if mask == 7 else ()
    return old, new, attacks


def reject_stale(view, ledger, old, new):
    # Replace just one representative's steps. Keep current observations,
    # query, knowledge cutoff, and decision, and use the canonical wire format.
    raw = json.loads(packet(view, 5))
    for j, cell in enumerate(view.cells(5)):
        i = DAYS.index(cell.start)
        p, q = old[i][1], new[i][1]
        if p.status == q.status and p.steps != q.steps:
            entry = raw[-1][j]
            original = entry[1]
            entry[1] = export(replace(q, steps=p.steps))
            forged = json.dumps(
                raw, ensure_ascii=False, sort_keys=True, separators=(",", ":")
            ).encode()
            assert not verify(forged, ledger, 5)
            entry[1] = original
            yield cell.start


def audit(kind):
    counts = Counter()
    for args in product(VALUES, repeat=4):
        base, edits = scenario(kind, *args)
        outcomes = {}
        for mask in range(1, 8):
            old, new, attacks = replay(base, edits, mask)
            outcomes[mask] = tuple(p.status for _, p in new)
            counts["streams"] += 1
        counts["rejected_stale_cells"] += len(attacks)
        # Only mask 7 contributes to these counts, once per world and day.
        for i, ((obs0, p), (obs1, q)) in enumerate(zip(old, new, strict=True)):
            counts["days"] += 1
            changed = p.status != q.status
            singles = any(outcomes[m][i] != p.status for m in (1, 2, 4))
            counts["miss_by_single_union"] += int(changed and not singles)
            counts["extra_by_single_union"] += int(not changed and singles)
            counts["triple_only"] += int(
                changed and all(outcomes[m][i] == p.status for m in range(1, 7))
            )
            if changed:
                counts["decision"] += 1
            elif p.steps != q.steps:
                counts["steps_only"] += 1
            elif obs0 != obs1:
                counts["observations_only"] += 1
    return dict(kind=kind, **counts)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions required")
    for kind in ("insert", "reverse", "withdraw"):
        print(json.dumps(audit(kind), sort_keys=True))
