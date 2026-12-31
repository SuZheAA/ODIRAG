"""Bounded per-row proof reconstruction on the existing full counting view."""

from bisect import bisect_right
from dataclasses import dataclass
from operator import attrgetter

from counted_proofs import CountedProofs
from model import Proof, Step


@dataclass(frozen=True, slots=True)
class Frame:
    cutoff: int
    status: str
    base: int  # position of the most recent complete frame in this row
    payload: tuple[Step, ...]


EMPTY = Frame(0, "unknown", 0, ())


def changes(proof):
    return tuple(s for s in proof.steps if s.rule.recorded == proof.cutoff)


def restore(row, query, cutoff):
    """The caller supplies the row's immutable query and a published cutoff."""
    pos = bisect_right(row, cutoff, key=attrgetter("cutoff")) - 1
    target = row[pos]
    steps = row[target.base].payload
    if target.base != pos:
        visible = {s.rule.slot: s for s in steps}
        for j in range(target.base + 1, pos + 1):
            for step in row[j].payload:
                visible[step.rule.slot] = step
        steps = tuple(visible[key] for key in sorted(visible))
    return Proof(query, cutoff, target.status, steps)


class Checkpoints(CountedProofs):
    """Single-writer online placement. A large batch becomes a full frame."""

    def __init__(self, queries, *, budget):
        if type(budget) is not int or budget < 0:
            raise ValueError("invalid replay budget")
        super().__init__(queries, per_slot=False)
        self._budget = budget
        self._spent = [0] * len(self._queries)
        self._history = [[EMPTY] for _ in self._queries]

    def _retain(self, i, current):
        row = self._history[i]
        payload = changes(current)
        used = self._spent[i] + len(payload)
        if used > self._budget or len(payload) == len(current.steps):
            base = len(row)
            payload = current.steps
            used = 0
        else:
            base = row[-1].base
        row.append(Frame(current.cutoff, current.status, base, payload))
        self._spent[i] = used

    def proof(self, i, cutoff=None):
        if type(i) is not int or not 0 <= i < len(self._queries):
            raise IndexError("unknown query")
        k = self._head if cutoff is None else cutoff
        if type(k) is not int or not 0 <= k <= self._head:
            raise ValueError("unpublished knowledge snapshot")
        return restore(self._history[i], self._queries[i], k)
