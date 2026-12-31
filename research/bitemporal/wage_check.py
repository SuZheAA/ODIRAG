"""Independent wage prefix reconstruction for the fixed public study only."""

import json
from dataclasses import replace
from hashlib import sha256
from itertools import pairwise

from model import Log, Query
from policy_pilot import SOURCES, STOP, pilot, queries
from source_receipt import Documents, issue


def receipt(
    wire: str, prefix: tuple[str, ...], query: Query, documents: Documents
) -> bytes:
    """The caller supplies the actual trusted admission prefix, never the packet."""
    if type(prefix) is not tuple or any(type(x) is not str for x in prefix):
        raise ValueError("expected immutable admission IDs")
    by_id = {row.instrument: row for row in SOURCES}
    if len(set(prefix)) != len(prefix) or not set(prefix) <= by_id.keys():
        raise ValueError("invalid admission prefix")
    if query != replace(queries()[0], valid=query.valid):
        raise ValueError("unsupported wage question")
    if any(a.start >= b.start or a.new != b.old for a, b in pairwise(SOURCES)):
        raise ValueError("invalid fixed chain")

    # Reconstruct the window at each ORIGINAL insertion by scanning only
    # admissions up to that tick. Never shorten earlier writes in hindsight.
    templates = {
        row.instrument: e for row, e in zip(SOURCES, pilot().events, strict=True)
    }
    events = []
    for i, name in enumerate(prefix):
        later = [
            by_id[x].start for x in prefix[:i] if by_id[x].start > by_id[name].start
        ]
        events.append(
            replace(templates[name], recorded=i + 1, end=min(later, default=STOP))
        )
    bound = issue(wire, Log(tuple(events)), query, len(prefix), documents)
    # Direct manifest selection ignores both compiled intervals and ingest rank.
    eligible = [
        s for s in SOURCES if s.instrument in prefix and s.start <= query.valid < STOP
    ]
    expected = eligible[-1] if eligible else None
    selected = None
    boundary = None
    missing = []
    links = []
    state = "empty"
    if expected is not None:
        (step,) = json.loads(wire)["steps"]
        rule = step["rule"]
        if rule["evidence"]["document_id"] != expected.url:
            raise ValueError("wrong amendment")
        selected = expected.instrument
        for s in SOURCES:
            if s.start <= expected.start:
                if s.instrument not in prefix:
                    missing.append(s.instrument)
                else:
                    links.append(s)
            elif s.start.isoformat() == rule["end"]:
                boundary = s.instrument
                links.append(s)
        state = "gap" if missing else "continuous"
    elif bound is not None:
        raise ValueError("unexpected proof")
    for s in links:
        raw = documents.get(s.url)
        if type(raw) is not bytes:
            raise ValueError("missing chain XML")
        s.check_source(raw)
    return json.dumps(
        {
            "format": "rp5-wage-chain-v1",
            "admitted": prefix,
            "wire_sha256": sha256(wire.encode()).hexdigest(),
            "receipt": json.loads(bound) if bound else None,
            "selected": selected,
            "state": state,
            "missing": missing,
            "end_witness": boundary,
            "xml": [[s.instrument, s.xml_sha256] for s in links],
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()


def verify_chain(
    packet: bytes,
    wire: str,
    prefix: tuple[str, ...],
    query: Query,
    documents: Documents,
) -> bool:
    try:
        return (
            type(packet) is bytes and receipt(wire, prefix, query, documents) == packet
        )
    except ValueError:
        return False
