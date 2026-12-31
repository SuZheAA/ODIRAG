"""Exact visibility from policy coverage, independent of fact fragmentation."""

from literal_delta import Retiring


def _covered(start, stop, intervals):
    """Do later writes cover the entire half-open target?"""
    if start >= stop:
        return True
    cursor = start
    for left, right in sorted(intervals):
        if left > cursor:
            return False
        cursor = max(cursor, right)
        if cursor >= stop:
            return True
    return False


def displaced(ledger, candidates, budget=None):
    """Return fully hidden version keys, or None to request a cell scan.

    Reserve one unit per history probe and n*bit_length(n) per sort.
    No partial decision escapes a failed reservation.
    """
    events = ledger.log.events
    if budget is not None:
        budget -= len(events) * len(candidates)
        if budget < 0:
            return None
    hidden = set()
    for slot, tick in candidates:
        intervals = []
        target = None
        # Use the recorded time, even if a trusted history was re-ordered.
        # Include withdrawals and even blocked or superseded rules.
        for e in events:
            if e.slot != slot:
                continue
            if e.recorded == tick:
                target = e
            elif e.recorded > tick:
                intervals.append((e.start, e.end))
        if target is None:
            return None
        if budget is not None:
            n = len(intervals)
            budget -= n * n.bit_length()
            if budget < 0:
                return None
        start = max(ledger.query.valid, target.start)
        stop = min(ledger.stop, target.end)
        if _covered(start, stop, intervals):
            hidden.add((slot, tick))
    return hidden


class Coverage(Retiring):
    """Unbudgeted history ablation."""

    def _exclude_live(self, candidates, cells):
        hidden = displaced(self.ledger, candidates)
        if hidden is None:
            return super()._exclude_live(candidates, cells)
        candidates.intersection_update(hidden)


class Hybrid(Retiring):
    """Try a cheap witness, then reserve work from the number of cells."""

    _check = staticmethod(displaced)

    def _exclude_live(self, candidates, cells):
        rows = iter(cells)
        super()._exclude_live(candidates, (next(rows),))
        if not candidates:
            return
        hidden = self._check(self.ledger, candidates, len(cells) - 1)
        if hidden is None:
            return super()._exclude_live(candidates, rows)
        candidates.intersection_update(hidden)
