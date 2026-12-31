"""Incremental RP-4 overlay of policy and observation intervals, single writer."""

from bisect import bisect_right
from dataclasses import dataclass, replace
from datetime import date
from operator import attrgetter

from dated_facts import Ledger, Observation
from incremental import _evaluate
from model import Event, Proof, Step
from naive import _resolve
from proof_ranges import _extend


@dataclass(frozen=True, slots=True)
class Cell:
    start: date
    observations: tuple[Observation, ...]
    steps: tuple[Step, ...]
    status: str


@dataclass(frozen=True, slots=True)
class Impact:
    observations: tuple
    steps: tuple
    decisions: tuple
    evaluated: int
    rebuilt: bool


def _values(observations):
    return {f.key: f.value for f in observations if f.value is not None}


def _at(rows, day):
    return rows[bisect_right(rows, day, key=attrgetter("start")) - 1]


def _put(rows, cell):
    if not rows or (rows[-1].observations, rows[-1].steps) != (
        cell.observations,
        cell.steps,
    ):
        rows.append(cell)


def _changes(old, new, stop):
    regions = ([], [], [])
    i = j = 0
    while True:
        a, b = old[i], new[j]
        x = old[i + 1].start if i + 1 < len(old) else stop
        y = new[j + 1].start if j + 1 < len(new) else stop
        left, right = max(a.start, b.start), min(x, y)
        for dest, changed in zip(
            regions,
            (
                a.observations != b.observations,
                a.steps != b.steps,
                a.status != b.status,
            ),
            strict=True,
        ):
            if changed:
                _extend(dest, left, right)
        if right == stop:
            return tuple(map(tuple, regions))
        i += int(x == right)
        j += int(y == right)


class Calendar:
    """No fact writes in the template. Unknown values retain their source."""

    def __init__(self, query, stop, *, mode="project", limit=4096):
        self._ledger = Ledger(query, stop)
        if (
            mode not in ("recheck", "dependent", "project")
            or type(limit) is not int
            or limit < 0
        ):
            raise ValueError("invalid evaluation mode or limit")
        self._mode = mode
        self._limit = limit
        self._ticks = [0]
        self._history = [(0, (Cell(query.valid, (), (), "unknown"),))]

    @property
    def ledger(self):
        return self._ledger

    def _snapshot(self, k):
        if type(k) is not int or not 0 <= k <= self._ticks[-1]:
            raise ValueError("unpublished knowledge time")
        return self._history[bisect_right(self._ticks, k) - 1]

    def cells(self, k):
        return self._snapshot(k)[1]

    def read(self, day, k):
        if (
            type(day) is not date
            or not self._ledger.query.valid <= day < self._ledger.stop
        ):
            raise ValueError("outside calendar")
        policy, rows = self._snapshot(k)
        row = _at(rows, day)
        q = replace(
            self._ledger.query,
            valid=day,
            facts=tuple(_values(row.observations).items()),
        )
        return row.observations, Proof(q, policy, row.status, row.steps)

    def _rebuild(self, ledger):
        q = ledger.query
        rules = sorted(
            (
                e
                for e in ledger.log.events
                if (e.region, e.claim) == (q.region, q.claim)
            ),
            key=attrgetter("recorded"),
        )
        facts = sorted(ledger.facts, key=attrgetter("recorded"))
        points = {q.valid}
        for e in (*rules, *facts):
            points.update(d for d in (e.start, e.end) if q.valid < d < ledger.stop)
        rows = []
        work = 0
        for day in sorted(points):
            live = {e.slot: e for e in rules if e.start <= day < e.end}
            obs = {f.key: f for f in facts if f.start <= day < f.end}
            selected = tuple(obs[key] for key in sorted(obs))
            values = _values(selected)
            steps = tuple(_evaluate(live[key], values) for key in sorted(live))
            work += len(steps)
            _put(rows, Cell(day, selected, steps, _resolve(q, steps)))
        return tuple(rows), work

    def _overlay(self, old, writes, cache):
        q = self._ledger.query
        stop = self._ledger.stop
        starts = {r.start: r for r in old}
        enter, leave = {}, {}
        for e in writes:
            enter.setdefault(max(q.valid, e.start), []).append(e)
            if e.end < stop:
                leave.setdefault(e.end, []).append(e)
        rows = []
        work = 0
        rules, facts = {}, {}
        for day in sorted(starts.keys() | enter.keys() | leave.keys()):
            if day in starts:
                prior = starts[day]
            for e in leave.get(day, ()):
                if type(e) is Event:
                    del rules[e.slot]
                else:
                    del facts[e.key]
            for e in enter.get(day, ()):
                if type(e) is Event:
                    rules[e.slot] = e
                else:
                    facts[e.key] = e
            if not rules and not facts:
                _put(rows, prior if prior.start == day else replace(prior, start=day))
                continue
            obs = {f.key: f for f in prior.observations}
            changed = {
                key
                for key, f in facts.items()
                if (obs[key].value if key in obs else None) is not f.value
            }
            obs.update(facts)
            selected = tuple(obs[key] for key in sorted(obs))
            values = _values(selected)
            steps, count = self._refresh(prior.steps, rules, changed, values, cache)
            work += count
            status = prior.status if steps is prior.steps else _resolve(q, steps)
            _put(rows, Cell(day, selected, steps, status))
        return tuple(rows), work

    def _refresh(self, previous, rules, changed, values, cache):
        work = 0
        slots = {s.rule.slot: s for s in previous}
        dirty = dict(rules)
        for key, s in slots.items():
            r = s.rule
            if self._mode == "recheck" or not (
                changed.isdisjoint(r.requires) and changed.isdisjoint(r.unless)
            ):
                # A simultaneous rule replacement wins over an old dependency.
                dirty.setdefault(key, r)
        for key, r in dirty.items():
            if self._mode == "project":
                projection = (
                    key,
                    r.recorded,
                    tuple(values.get(f) for f in r.requires + r.unless),
                )
                if projection in cache:
                    slots[key] = cache[projection]
                    continue
            slots[key] = _evaluate(r, values)
            work += 1
            if self._mode == "project":
                cache[projection] = slots[key]
        steps = tuple(slots[key] for key in sorted(slots)) if dirty else previous
        return steps, work

    def _patch(self, old, writes):
        rows, work = self._overlay(old, writes, {})
        return rows, Impact(*_changes(old, rows, self._ledger.stop), work, False)

    def update(self, *entries):
        ledger = self._ledger.append(*entries)
        q = ledger.query
        writes = [
            e
            for e in entries
            if e.start < ledger.stop
            and q.valid < e.end
            and (type(e) is Observation or (e.region, e.claim) == (q.region, q.claim))
        ]
        old = self._history[-1][1]
        rebuild = bool(writes) and len(old) + 2 * len(writes) > self._limit
        if rebuild:
            rows, work = self._rebuild(ledger)
            report = Impact(*_changes(old, rows, ledger.stop), work, True)
        elif writes:
            rows, report = self._patch(old, writes)
        else:
            rows, report = old, Impact((), (), (), 0, False)
        self._history.append((ledger.log.head, rows))
        self._ticks.append(entries[0].recorded)
        self._ledger = ledger
        return report
