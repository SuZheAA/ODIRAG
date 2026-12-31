"""RP-4 v0 over one fixed fact template, one half-open window, all knowledge cuts."""

from bisect import bisect_left, bisect_right
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import date
from operator import attrgetter

from incremental import _evaluate
from model import Log, Proof, Query, Step
from naive import _check, _resolve


@dataclass(frozen=True, slots=True)
class Run:
    start: date
    status: str
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Change:
    affected: tuple[tuple[date, date], ...]
    decisions: tuple[tuple[date, date], ...]
    evaluated: int
    rebuilt: bool


def _push(rows, entry):
    if not rows or rows[-1].steps != entry.steps or rows[-1].status != entry.status:
        rows.append(entry)


def _extend(regions, a, b):
    if regions and regions[-1][1] == a:
        regions[-1] = regions[-1][0], b
    else:
        regions.append((a, b))


def _diff(old, new, stop):
    i = j = 0
    affected, decisions = [], []
    while True:
        a = max(old[i].start, new[j].start)
        x = old[i + 1].start if i + 1 < len(old) else stop
        y = new[j + 1].start if j + 1 < len(new) else stop
        b = min(x, y)
        if old[i].steps != new[j].steps:
            _extend(affected, a, b)
        if old[i].status != new[j].status:
            _extend(decisions, a, b)
        if b == stop:
            return tuple(affected), tuple(decisions)
        i += x == b
        j += y == b


class Ranges:
    """The query's effective day is the inclusive start. Single writer, fixed facts."""

    def __init__(self, query: Query, stop: date, *, split_limit=4096):
        if type(stop) is not date or stop <= query.valid:
            raise ValueError("empty date window")
        if type(split_limit) is not int or split_limit < 0:
            raise ValueError("invalid split limit")
        self._query = query
        self._stop = stop
        self._limit = split_limit
        self._facts = dict(query.facts)
        self._log = Log()
        self._head = 0
        self._ticks = [0]
        self._history = [(Run(query.valid, "unknown", ()),)]

    @property
    def log(self):
        return self._log

    @property
    def stop(self):
        return self._stop

    def _match(self, e):
        q = self._query
        return (
            e.region == q.region
            and e.claim == q.claim
            and e.start < self._stop
            and q.valid < e.end
        )

    def _overlay(self, old, writes):
        additions, removals = defaultdict(list), defaultdict(list)
        for e in writes:
            additions[max(e.start, self._query.valid)].append(_evaluate(e, self._facts))
            if e.end < self._stop:
                removals[e.end].append(e.slot)
        points = {r.start: r for r in old}
        active = {}
        rows = []
        for day in sorted(points.keys() | additions.keys() | removals.keys()):
            if day in points:
                prior = points[day]
            for key in removals.get(day, ()):
                del active[key]
            for step in additions.get(day, ()):
                active[step.rule.slot] = step
            if not active:
                # A clipped write can end inside a prior run.
                _push(rows, prior if prior.start == day else replace(prior, start=day))
                continue
            slots = {s.rule.slot: s for s in prior.steps}
            slots.update(active)
            steps = tuple(slots[key] for key in sorted(slots))
            _push(rows, Run(day, _resolve(self._query, steps), steps))
        return tuple(rows), len(writes)

    def _rebuild(self, log):
        # Stream raw cells without consulting any prior body or overlay map.
        q = self._query
        events = [e for e in log.events if self._match(e)]
        starts = {q.valid}
        for e in events:
            starts.update(d for d in (e.start, e.end) if q.valid < d < self._stop)
        rows = []
        work = 0
        for day in sorted(starts):
            slots = {}
            for e in reversed(events):
                if e.start <= day < e.end and e.slot not in slots:
                    slots[e.slot] = _check(e, q)
            steps = tuple(slots[key] for key in sorted(slots))
            work += len(steps)
            _push(rows, Run(day, _resolve(q, steps), steps))
        return tuple(rows), work

    def _patch(self, old, writes):
        rows, work = self._overlay(old, writes)
        return rows, work, *_diff(old, rows, self._stop)

    def update(self, *events):
        log = self._log.append(*events)
        writes = [e for e in events if self._match(e)]
        current = self._history[-1]
        rebuild = bool(writes) and len(current) + 2 * len(writes) > self._limit
        k = events[0].recorded
        if writes:
            if rebuild:
                rows, work = self._rebuild(log)
                affected, decisions = _diff(current, rows, self._stop)
            else:
                rows, work, affected, decisions = self._patch(current, writes)
            self._ticks.append(k)
            self._history.append(rows)
        else:
            affected = decisions = ()
            work = 0
        self._log, self._head = log, k
        return Change(affected, decisions, work, rebuild)

    def runs(self, cutoff=None):
        k = self._head if cutoff is None else cutoff
        if type(k) is not int or not 0 <= k <= self._head:
            raise ValueError("unpublished knowledge snapshot")
        return self._history[bisect_right(self._ticks, k) - 1]

    def proof(self, day, cutoff=None):
        if type(day) is not date or not self._query.valid <= day < self._stop:
            raise ValueError("day outside window")
        return self._read(replace(self._query, valid=day), cutoff)

    def _read(self, query, cutoff):
        # Only validated instances of this fixed template may reach this path.
        k = self._head if cutoff is None else cutoff
        rows = self.runs(k)
        run = rows[bisect_right(rows, query.valid, key=attrgetter("start")) - 1]
        return Proof(query, k, run.status, run.steps)


class LocalRanges(Ranges):
    """Restrict overlay and differencing to the envelope of this batch."""

    def _patch(self, old, writes):
        a = max(min(e.start for e in writes), self._query.valid)
        b = min(max(e.end for e in writes), self._stop)
        key = attrgetter("start")
        lo = bisect_right(old, a, key=key) - 1
        if len(writes) == 1:
            event = writes[0]
            hi = bisect_left(old, b, key=key)
            step = _evaluate(event, self._facts)
            part = [old[lo]] if old[lo].start < a else []
            decisions = []
            for i in range(lo, hi):
                run = old[i]
                start = max(run.start, a)
                pos = bisect_left(run.steps, event.slot, key=attrgetter("rule.slot"))
                taken = pos < len(run.steps) and run.steps[pos].rule.slot == event.slot
                steps = run.steps[:pos] + (step,) + run.steps[pos + int(taken) :]
                status = _resolve(self._query, steps)
                _push(part, Run(start, status, steps))
                if status != run.status:
                    _extend(decisions, start, old[i + 1].start if i + 1 < hi else b)
            if b < self._stop and (hi == len(old) or old[hi].start != b):
                part.append(replace(old[hi - 1], start=b))
            return old[:lo] + tuple(part) + old[hi:], 1, ((a, b),), tuple(decisions)

        # Keep an existing boundary at b inside the slice. Its old state
        # resumes after the final half-open write, including when b is a cut.
        hi = bisect_right(old, b, key=key)
        limit = old[hi].start if hi < len(old) else self._stop
        window = old[lo:hi]
        part, work = self._overlay(window, writes)
        return old[:lo] + part + old[hi:], work, *_diff(window, part, limit)


class RegisteredRanges(LocalRanges):
    """Bind an immutable point panel once, without caching any conclusions."""

    def __init__(self, query, stop, panel, **options):
        super().__init__(query, stop, **options)
        self._panel = tuple(panel)
        for q in self._panel:
            if (
                type(q) is not Query
                or not query.valid <= q.valid < stop
                or q != replace(query, valid=q.valid)
            ):
                raise ValueError("point does not match registered window")

    def point(self, index, cutoff=None):
        if type(index) is not int or not 0 <= index < len(self._panel):
            raise IndexError("unregistered query")
        return self._read(self._panel[index], cutoff)
