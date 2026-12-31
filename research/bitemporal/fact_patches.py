"""Localize the existing single-writer joint overlay without changing its semantics."""

from bisect import bisect_right
from operator import attrgetter

from fact_calendar import Calendar, Impact, _changes
from proof_ranges import _extend


def spans(old, writes, *, separate):
    # Half-open index slices include the old body resuming *at* the right cut.
    # Disjoint writes can still modify one old cell, so group on indices.
    key = attrgetter("start")

    def left(day):
        return max(0, bisect_right(old, day, key=key) - 1)

    if not separate:
        yield left(min(e.start for e in writes)), bisect_right(
            old, max(e.end for e in writes), key=key
        ), writes
        return
    lo = hi = 0
    group = []
    for e in sorted(writes, key=attrgetter("start")):
        a = left(e.start)
        b = bisect_right(old, e.end, key=key)
        if group and a > hi:
            yield lo, hi, group
            group = []
        if not group:
            lo, hi = a, b
        group.append(e)
        hi = max(hi, b)
    if group:
        yield lo, hi, group


class Patched(Calendar):
    """Group overlapping resume slices or use their single envelope."""

    def __init__(self, *args, separate=True, **kwargs):
        super().__init__(*args, **kwargs)
        self._separate = separate

    def _patch(self, old, writes):
        cache = {}
        output = []
        changes = ([], [], [])
        work = cursor = 0
        for a, b, group in spans(old, writes, separate=self._separate):
            output.extend(old[cursor:a])
            before = old[a:b]
            after, count = self._overlay(before, group, cache)
            work += count
            stop = old[b].start if b < len(old) else self.ledger.stop
            for dest, regions in zip(
                changes, _changes(before, after, stop), strict=True
            ):
                for begin, end in regions:
                    _extend(dest, begin, end)
            output.extend(after)
            cursor = b
        output.extend(old[cursor:])
        return tuple(output), Impact(*map(tuple, changes), work, False)
