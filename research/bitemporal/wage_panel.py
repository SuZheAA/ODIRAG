"""Incremental adapter restricted to the three pinned regulation 4 amendments."""

from bisect import bisect_left
from dataclasses import dataclass, replace

from incremental import Indexed, Update
from model import Query
from policy_pilot import SOURCES, STOP, pilot, queries


@dataclass(frozen=True)
class Admission:
    proof: Update
    gap_only: tuple[int, ...]


class WagePanel:
    """Fixed query positions. Single writer, one admission per tick."""

    def __init__(self, panel: tuple[Query, ...], *, fanout_limit=4096):
        template = queries()[0]
        if any(q != replace(template, valid=q.valid) for q in panel):
            raise ValueError("unsupported wage question")
        self._engine = Indexed(panel, fanout_limit=fanout_limit)
        self._rules = pilot().events
        self._positions = {s.instrument: i for i, s in enumerate(SOURCES)}
        self._known = []
        self._waiting = [set() for _ in SOURCES]
        self._missing = [set() for _ in panel]

    @property
    def log(self):
        return self._engine.log

    def proof(self, i, cutoff=None):
        return self._engine.proof(i, cutoff)

    def missing(self, i):
        """Current gaps only. None means no visible instruction."""
        if not self.proof(i).steps:
            return None
        return tuple(SOURCES[j].instrument for j in sorted(self._missing[i]))

    def admit(self, instrument: str, raw: bytes) -> Admission:
        if type(instrument) is not str or instrument not in self._positions:
            raise ValueError("unknown amendment")
        j = self._positions[instrument]
        pos = bisect_left(self._known, j)
        if pos < len(self._known) and self._known[pos] == j:
            raise ValueError("duplicate amendment")
        if type(raw) is not bytes:
            raise ValueError("missing XML")
        SOURCES[j].check_source(raw)
        stop = SOURCES[self._known[pos]].start if pos < len(self._known) else STOP
        event = replace(self._rules[j], recorded=len(self._known) + 1, end=stop)
        report = self._engine.update(event)
        self._known.insert(pos, j)

        # A waiting row already selects a strictly later amendment and cannot
        # fall inside the new interval. Its old proof must stay intact.
        gap_only = tuple(sorted(self._waiting[j]))
        for i in gap_only:
            self._missing[i].remove(j)
        self._waiting[j].clear()
        gaps = set(range(j)).difference(self._known)
        for i in report.affected:
            # The selected ordinal can only advance. Outstanding predecessors
            # are still required; only newly missing links need reverse edges.
            for predecessor in gaps - self._missing[i]:
                self._waiting[predecessor].add(i)
            self._missing[i] = gaps.copy()
        return Admission(report, gap_only)
