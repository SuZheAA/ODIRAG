"""Reconstruct observation and policy boundaries from trusted ledgers."""

import json
from dataclasses import asdict, replace

from range_certificate import representatives
from replay import export
from source_receipt import issue


def _encode(ledger, k, entries, xml):
    return json.dumps(
        ["rp5-fact-window-v1", ledger.stop, k, xml, entries],
        ensure_ascii=False,
        default=str,
        sort_keys=True,
        separators=(",", ":"),
    ).encode()


def _row(log, observations, q, tick, wire, documents):
    binding = None if documents is None else issue(wire, log, q, tick, documents)
    return [list(map(asdict, observations)), wire, binding]


def packet(engine, k, *, documents=None):
    out = []
    for cell in engine.cells(k):
        facts, p = engine.read(cell.start, k)
        out.append(
            _row(engine.ledger.log, facts, p.query, p.cutoff, export(p), documents)
        )
    return _encode(engine.ledger, k, out, documents is not None)


def expected(ledger, k, *, documents=None):
    """Do not parse submitted JSON or trust a sender-provided set of dates."""
    if type(k) is not int or not 0 <= k <= ledger.head:
        raise ValueError("unpublished knowledge time")
    tick = max((r.recorded for r in ledger.log.events if r.recorded <= k), default=0)
    start = ledger.query.valid
    facts = sorted(
        (f for f in ledger.facts if f.recorded <= k), key=lambda f: -f.recorded
    )
    points = {start}
    for f in facts:
        points.update(d for d in (f.start, f.end) if start < d < ledger.stop)
    parts = []
    for day in sorted(points):
        visible = {}
        for f in facts:
            if f.start <= day < f.end:
                visible.setdefault(f.key, f)
        obs = tuple(visible[key] for key in sorted(visible))
        if not parts or obs != parts[-1][1]:
            parts.append((day, obs))
    out = []
    for i, (day, obs) in enumerate(parts):
        stop = parts[i + 1][0] if i + 1 < len(parts) else ledger.stop
        q = replace(
            ledger.query,
            valid=day,
            facts=tuple((f.key, f.value) for f in obs if f.value is not None),
        )
        for point, wire in representatives(ledger.log, q, stop, tick):
            out.append(_row(ledger.log, obs, point, tick, wire, documents))
    return _encode(ledger, k, out, documents is not None)


def verify(raw, ledger, k, *, documents=None):
    try:
        return type(raw) is bytes and expected(ledger, k, documents=documents) == raw
    except ValueError:
        return False
