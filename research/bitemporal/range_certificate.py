"""Detached interval check. The verifier never reads a run list from the engine."""

import json
from dataclasses import replace
from datetime import date

from certificate import _expected
from replay import export
from source_receipt import issue


def _encode(stop, rows, xml):
    return json.dumps(
        ["rp5-range-v1", stop, xml, rows],
        default=str,
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode()


def packet(engine, cutoff, *, documents=None):
    """One full wire at each maximal run's left edge. No access to future logs."""
    entries = []
    for run in engine.runs(cutoff):
        proof = engine.proof(run.start, cutoff)
        wire = export(proof)
        binding = (
            None
            if documents is None
            else issue(wire, engine.log, proof.query, cutoff, documents)
        )
        entries.append((wire, binding))
    return _encode(engine.stop, entries, documents is not None)


def representatives(log, query, stop, cutoff):
    """Reconstruct trusted atomic cells including changes invisible at both ends."""
    if (
        type(stop) is not date
        or stop <= query.valid
        or type(cutoff) is not int
        or not 0 <= cutoff <= log.head
    ):
        raise ValueError("invalid window")
    starts = {query.valid}
    for e in log.events:
        if e.recorded <= cutoff and (e.region, e.claim) == (query.region, query.claim):
            for day in (e.start, e.end):
                if query.valid < day < stop:
                    starts.add(day)
    prior = None
    for day in sorted(starts):
        q = replace(query, valid=day)
        data = _expected(log, q, cutoff)
        body = data["steps"], data["status"]
        if body == prior:
            continue
        prior = body
        wire = json.dumps(data, default=str, ensure_ascii=False, sort_keys=True)
        yield q, wire


def verify_range(raw, log, query, stop, cutoff, *, documents=None):
    if type(raw) is not bytes:
        return False
    entries = []
    try:
        for q, wire in representatives(log, query, stop, cutoff):
            binding = (
                None if documents is None else issue(wire, log, q, cutoff, documents)
            )
            entries.append((wire, binding))
    except ValueError:
        return False
    return _encode(stop, entries, documents is not None) == raw
