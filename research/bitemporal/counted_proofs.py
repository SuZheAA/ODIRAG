"""Full v0 proofs on the finite counting view. No reference or RP-4 imports."""

from bisect import bisect_right
from operator import attrgetter, itemgetter

from counting import Atom, Counting
from model import Event, Proof, Query, Step


class CountedProofs(Counting):
    """Single writer. Keep either changed row bodies or per-slot write trails."""

    def __init__(self, queries: tuple[Query, ...], *, per_slot: bool):
        super().__init__(queries)
        self._per_slot = per_slot
        self._steps = [{} for _ in self._queries]
        self._current = [Proof(q, 0, "unknown", ()) for q in self._queries]
        self._versions = [{} for _ in self._queries] if per_slot else None
        self._history = [[(0, "unknown")] if per_slot else [p] for p in self._current]
        self._head = 0
        self.touched = set()
        self.crossed = set()

    def _record(self, i: int, event: Event) -> Atom | None:
        facts = self._facts[i]
        absent, wrong = [], []
        for keys, truth in ((event.requires, True), (event.unless, False)):
            for key in keys:
                if (key, truth) not in facts:
                    target = wrong if (key, not truth) in facts else absent
                    target.append(key)

        vote = None
        if event.effect == "withdraw":
            label = "withdrawn"
        elif wrong:
            label = "blocked"
        else:
            label = "pending" if absent else "active"
            vote = event.priority, event.effect, bool(absent)
        step = Step(event, label, tuple(sorted(absent)), tuple(sorted(wrong)))
        self._steps[i][event.slot] = step
        if self._per_slot:
            self._versions[i].setdefault(event.slot, []).append(step)
        return vote

    def update(self, *events: Event) -> int:
        # Validate before replacing even the previous update's diagnostic sets.
        touched = set()

        def record(i, event):
            touched.add(i)
            return self._record(i, event)

        joins, crossed = self._advance(events, record)
        k = events[0].recorded
        for i in touched:
            slots = self._steps[i]
            status = self._statuses[i]
            steps = tuple(slots[key] for key in sorted(slots))
            current = Proof(self._queries[i], k, status, steps)
            self._retain(i, current)
            self._current[i] = current
        self._head, self.touched, self.crossed = k, touched, crossed
        return joins

    def _retain(self, i, current):
        if not self._per_slot:
            self._history[i].append(current)
        elif current.status != self._current[i].status:
            self._history[i].append((current.cutoff, current.status))

    @property
    def proofs(self) -> tuple[Proof, ...]:
        k = self._head
        return tuple(
            p if p.cutoff == k else Proof(p.query, k, p.status, p.steps)
            for p in self._current
        )

    def proof(self, i: int, cutoff: int | None = None) -> Proof:
        if type(i) is not int or not 0 <= i < len(self._queries):
            raise IndexError("unknown query")
        k = self._head if cutoff is None else cutoff
        if type(k) is not int or not 0 <= k <= self._head:
            raise ValueError("unpublished knowledge snapshot")
        history = self._history[i]
        if not self._per_slot:
            p = history[bisect_right(history, k, key=attrgetter("cutoff")) - 1]
            return p if p.cutoff == k else Proof(p.query, k, p.status, p.steps)

        _, status = history[bisect_right(history, k, key=itemgetter(0)) - 1]
        steps = []
        trails = self._versions[i]
        recorded = attrgetter("rule.recorded")
        for slot in sorted(trails):
            trail = trails[slot]
            pos = bisect_right(trail, k, key=recorded)
            if pos:
                steps.append(trail[pos - 1])
        return Proof(self._queries[i], k, status, tuple(steps))
