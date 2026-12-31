"""RP-4 opt-in delta for conjunctions on the dated-fact calendar."""

from fact_patches import Patched
from incremental import _evaluate
from model import Event, Step


def _revise(step, polarity, changed, values):
    # Probe the smaller side. A False polarity denotes unless, not absence.
    touched = (
        changed.intersection(polarity.keys())
        if len(changed) >= len(polarity)
        else {name for name in changed if name in polarity}
    )
    if not touched:
        return step
    missing = set(step.missing) - touched
    failed = set(step.failed) - touched
    for name in touched:
        if name not in values:
            missing.add(name)
        elif values[name] is not polarity[name]:
            failed.add(name)
    state = "blocked" if failed else "pending" if missing else "active"
    return Step(step.rule, state, tuple(sorted(missing)), tuple(sorted(failed)))


class LiteralPatched(Patched):
    """One ledger per instance. Only index already published versions."""

    def __init__(self, query, stop, *, limit=4096):
        super().__init__(query, stop, mode="dependent", limit=limit)
        self._polarity = {}

    def _refresh(self, previous, rules, changed, values, cache):
        if not changed and not rules:
            return previous, 0
        # All writes for this cell have already been applied to values.
        slots = {key: _evaluate(r, values) for key, r in rules.items()}
        work = len(slots)
        for step in previous:
            r = step.rule
            if r.slot in rules:
                continue
            new = step
            if changed and (r.requires or r.unless):
                new = self._reuse(step, changed, values)
                work += int(new is not step)
            slots[r.slot] = new
        return (tuple(slots[key] for key in sorted(slots)) if work else previous), work

    def _reuse(self, step, changed, values):
        r = step.rule
        version = (r.slot, r.recorded)
        if version not in self._polarity:
            self._polarity[version] = dict.fromkeys(r.requires, True) | dict.fromkeys(
                r.unless, False
            )
        return _revise(step, self._polarity[version], changed, values)


class Guarded(LiteralPatched):
    """Bound indexed conditions, not bytes. A miss never drops a dependency."""

    def __init__(self, query, stop, *, capacity, limit=4096):
        super().__init__(query, stop, limit=limit)
        if type(capacity) is not int or capacity < 0:
            raise ValueError("expected a nonnegative condition capacity")
        self._remaining = capacity

    @property
    def remaining(self):
        return self._remaining

    def _reuse(self, step, changed, values):
        r = step.rule
        width = len(r.requires) + len(r.unless)
        # Estimate set construction plus copying the old proof obligations.
        # This only selects an evaluation path, never the scope of invalidation.
        sparse = 2 * (1 + len(changed) + len(step.missing) + len(step.failed)) < width
        if sparse and (r.slot, r.recorded) in self._polarity:
            return super()._reuse(step, changed, values)
        if changed.isdisjoint(r.requires) and changed.isdisjoint(r.unless):
            return step
        if not sparse or width > self._remaining:
            return _evaluate(r, values)
        result = super()._reuse(step, changed, values)
        self._remaining -= width
        return result


class Retiring(Guarded):
    """Free positions after the last visible interval of a version disappears."""

    def update(self, *entries):
        report = super().update(*entries)
        if not self._polarity or not report.steps:
            return report
        # Only a rule write can displace an indexed version. Check visibility
        # across the whole window, including untouched cells and blocked steps.
        slots = {e.slot for e in entries if type(e) is Event}
        candidates = (
            {key for key in self._polarity if key[0] in slots} if slots else set()
        )
        if candidates:
            self._exclude_live(candidates, self.cells(entries[0].recorded))
            for key in candidates:
                self._remaining += len(self._polarity.pop(key))
        return report

    def _exclude_live(self, candidates, cells):
        for cell in cells:
            for step in cell.steps:
                candidates.discard((step.rule.slot, step.rule.recorded))
            if not candidates:
                break
