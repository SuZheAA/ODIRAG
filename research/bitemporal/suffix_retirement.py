"""Share one ordered event suffix across candidates, without a persistent index."""

from bisect import bisect_left
from operator import attrgetter

from fragment_retirement import Hybrid, _covered


def _suffix(ledger, candidates, budget):
    """Internal to the append-only calendar. Never pass a raw unordered Log."""
    if not candidates:
        return set()
    events = ledger.log.events
    # Calendar starts empty and appends strictly increasing joint batches.
    # Include the entire oldest batch even if its writes arrive in reverse.
    budget -= len(candidates) + len(events).bit_length()
    if budget < 0:
        return None
    first = min(k for _, k in candidates)
    begin = bisect_left(events, first, key=attrgetter("recorded"))
    budget -= len(events) - begin
    if budget < 0:
        return None

    # At each candidate, later contains precisely the more recent overlapping
    # writes of that slot (including withdrawals and failed conditions).
    later = {slot: [] for slot, _ in candidates}
    hidden = set()
    found = 0
    for i in range(len(events) - 1, begin - 1, -1):
        e = events[i]
        intervals = later.get(e.slot)
        if intervals is None:
            continue
        left = max(e.start, ledger.query.valid)
        right = min(e.end, ledger.stop)
        version = (e.slot, e.recorded)
        if version in candidates:
            found += 1
            n = len(intervals)
            budget -= n * n.bit_length()
            if budget < 0:
                return None
            if _covered(left, right, intervals):
                hidden.add(version)
        # Even a candidate that is still live may hide an earlier candidate.
        if left < right:
            intervals.append((left, right))
    return hidden if found == len(candidates) else None


class Suffix(Hybrid):
    """Same first-cell witness and complete fallback as Hybrid."""

    _check = staticmethod(_suffix)
