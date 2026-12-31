"""Offline point-read grants. No frame or dictionary may cross a grant boundary."""

import json
from bisect import bisect_right

from checkpoint_bytes import _dump
from fact_receipt import expected, packet
from grant_scope import validate
from sparse_receipts import _open, _pack


def _validate(ledger, grants, limit, max_frames):
    if (
        type(grants) is not tuple
        or not grants
        or type(limit) is not int
        or limit < 1
        or type(max_frames) is not int
        or max_frames < len(grants)
    ):
        raise ValueError("invalid grants or budget")
    validate(ledger, grants)


def _runs(ledger, grants, *, prune):
    # Even an unrelated policy changes the global inner proof cutoff.
    ticks = {e.recorded for e in ledger.log.events}
    ticks.update(
        f.recorded
        for f in ledger.facts
        if not prune or (f.start < ledger.stop and ledger.query.valid < f.end)
    )
    times = sorted(ticks)
    for lo, hi in grants:
        yield (lo, *times[bisect_right(times, lo) : bisect_right(times, hi)])


def _anchors(starts, hi, render, limit, remaining):
    """Add only the suffix where even a full restart cannot afford reissuance."""
    cuts, frames = [], []
    for k, end in zip(starts, starts[1:] + (hi + 1,), strict=True):
        if len(cuts) >= remaining:
            raise ValueError("frame cap exceeded")
        raw = render(k)
        size = len(raw)
        if size > limit:
            raise ValueError("receipt exceeds limit")
        cuts.append(k)
        frames.append(raw)
        # k itself never needs reissuance. Cap the exponent by the input width.
        digits = len(str(k)) + limit - 2 * size
        if end == k + 1 or digits >= len(str(end - 1)):
            continue
        first = max(k + 1, 10 ** max(0, digits))
        if end - first > remaining - len(cuts):
            raise ValueError("frame cap exceeded")
        for j in range(first, end):
            cuts.append(j)
            frames.append(render(j))
    return tuple(cuts), tuple(frames)


def pack_grants(view, grants, depth, limit, *, max_frames, documents=None):
    _validate(view.ledger, grants, limit, max_frames)
    parts = []
    for starts, (_, hi) in zip(
        _runs(view.ledger, grants, prune=True), grants, strict=True
    ):
        cuts, frames = _anchors(
            starts,
            hi,
            lambda k: packet(view, k, documents=documents),
            limit,
            max_frames,
        )
        max_frames -= len(cuts)
        parts.append(_pack(cuts, frames, hi, depth, limit))
    return tuple(parts)


def _verified_frames(ledger, ticks, hi, documents, limit, remaining):
    """Verifier scans all observed ticks in this grant and checks content changes."""
    starts = []
    cache = {}
    prior = None
    for k in ticks:
        raw = expected(ledger, k, documents=documents)
        obj = json.loads(raw)
        obj[2] = 0
        body = _dump(obj)
        if body != prior:
            if len(starts) >= remaining:
                raise ValueError("frame cap exceeded")
            starts.append(k)
            cache[k] = raw
        prior = body
    # Independently find the first unservable target by binary search.
    cuts = []
    for k, end in zip(starts, starts[1:] + [hi + 1], strict=True):
        n = len(cache[k])
        left, right = k + 1, end
        while left < right:
            mid = (left + right) // 2
            if n + len(expected(ledger, mid, documents=documents)) <= limit:
                left = mid + 1
            else:
                right = mid
        if len(cuts) + 1 + end - left > remaining:
            raise ValueError("frame cap exceeded")
        cuts.append(k)
        cuts.extend(range(left, end))
    frames = tuple(
        cache[j] if j in cache else expected(ledger, j, documents=documents)
        for j in cuts
    )
    return tuple(cuts), frames


def open_grants(parts, ledger, grants, depth, limit, *, max_frames, documents=None):
    """The caller supplies trusted grants separately. Never infer them from frames."""
    _validate(ledger, grants, limit, max_frames)
    if type(parts) is not tuple or len(parts) != len(grants):
        raise ValueError("expected one archive per grant")
    readers = []
    for store, ticks, (_, hi) in zip(
        parts, _runs(ledger, grants, prune=False), grants, strict=True
    ):
        cuts, frames = _verified_frames(ledger, ticks, hi, documents, limit, max_frames)
        max_frames -= len(cuts)
        readers.append(_open(store, ledger, cuts, frames, hi, depth, limit))
    starts = tuple(lo for lo, _ in grants)

    def at(k):
        if type(k) is not int:
            raise ValueError("invalid cutoff")
        i = bisect_right(starts, k) - 1
        if i < 0 or k > grants[i][1]:
            raise ValueError("outside grants")
        return readers[i](k)

    return at
