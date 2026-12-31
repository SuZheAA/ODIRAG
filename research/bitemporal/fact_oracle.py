"""Independent daily join over the frozen RP-2 reference. No maintenance imports."""

from dataclasses import replace

from reference import batch


def point(ledger, day, k):
    if (
        type(k) is not int
        or not 0 <= k <= ledger.head
        or not ledger.query.valid <= day < ledger.stop
    ):
        raise ValueError("outside published calendar")
    history = {}
    for item in ledger.facts:
        if item.recorded <= k and item.start <= day < item.end:
            history.setdefault(item.key, []).append(item)
    selected = tuple(
        max(history[key], key=lambda f: f.recorded) for key in sorted(history)
    )
    facts = tuple((f.key, f.value) for f in selected if f.value is not None)
    query = replace(ledger.query, valid=day, facts=facts)
    cut = max({0} | {e.recorded for e in ledger.log.events if e.recorded <= k})
    return selected, batch(ledger.log, query, cut)
