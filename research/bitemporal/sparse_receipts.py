"""Exact point receipts over a trusted, contiguous, closed knowledge interval."""

import json
from bisect import bisect_right

from fact_archive import choose
from fact_receipt import _encode, expected, packet
from zstd_history import admit, candidates


def boundaries(ledger, lo, hi):
    if type(lo) is not int or type(hi) is not int or not 0 <= lo <= hi <= ledger.head:
        raise ValueError("outside published history")
    # Include every observed policy tick, even one with an unrelated claim.
    ticks = {lo}
    for stream in (ledger.log.events, ledger.facts):
        ticks.update(e.recorded for e in stream if lo < e.recorded <= hi)
    return tuple(sorted(ticks))


def _terminal(cuts, frames, hi):
    # Canonical nonnegative integer cutoffs grow monotonically in decimal width.
    return tuple(
        0 if end == start + 1 else len(raw) + len(str(end - 1)) - len(str(start))
        for start, end, raw in zip(cuts, cuts[1:] + (hi + 1,), frames, strict=True)
    )


def pack(view, lo, hi, depth, limit, *, documents=None):
    """Use only observed batch boundaries and the requested left endpoint."""
    cuts = boundaries(view.ledger, lo, hi)
    frames = tuple(packet(view, k, documents=documents) for k in cuts)
    return _pack(cuts, frames, hi, depth, limit)


def _pack(cuts, frames, hi, depth, limit):
    return choose(
        candidates(frames)["whole"],
        depth,
        sizes=tuple(map(len, frames)),
        byte_limit=limit,
        terminal=_terminal(cuts, frames, hi),
    )


def open_span(store, ledger, lo, hi, depth, limit, *, documents=None):
    """The verifier supplies scope, endpoints, ledger, limits and source bytes."""
    cuts = boundaries(ledger, lo, hi)
    frames = tuple(expected(ledger, k, documents=documents) for k in cuts)
    return _open(store, ledger, cuts, frames, hi, depth, limit)


def _open(store, ledger, cuts, frames, hi, depth, limit):
    lo = cuts[0]
    read = admit(
        store,
        depth,
        candidates(frames)["whole"],
        frames,
        byte_limit=limit,
        terminal=_terminal(cuts, frames, hi),
    )

    def at(k):
        if type(k) is not int or not lo <= k <= hi:
            raise ValueError("unauthorized cutoff")
        i = bisect_right(cuts, k) - 1
        raw = read(i)
        if k == cuts[i]:
            return raw
        # Only decode admitted data. Preserve every inner proof and XML binding.
        _, _, _, xml, entries = json.loads(raw)
        return _encode(ledger, k, entries, xml)

    return at
