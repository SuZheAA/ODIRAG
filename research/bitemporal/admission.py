"""RP-4 side index for the RP-5 legacy-order admission gate only."""

from dataclasses import dataclass

from incremental import Indexed, Update
from lineage import NEW, OLD
from model import Event, Query


@dataclass(frozen=True)
class AdmissionUpdate:
    proof: Update
    # Retry the admission check even though the proof steps have not changed.
    source_only: tuple[int, ...]


class AdmissionPanel:
    """Fixed queries, append-only log, one pinned footnote target. Never authorizes XML."""

    def __init__(self, queries: tuple[Query, ...], *, fanout_limit=4096):
        self._index = Indexed(queries, fanout_limit=fanout_limit)
        self._waiting = set()
        self._admitted = False

    @property
    def log(self):
        return self._index.log

    def proof(self, i, cutoff=None):
        return self._index.proof(i, cutoff)

    @property
    def waiting(self):
        return frozenset(self._waiting)

    def update(self, *events: Event, rebuild=False) -> AdmissionUpdate:
        # Reject invalid batches before changing the admission state.
        report = self._index.update(*events, rebuild=rebuild)
        if self._admitted:
            return AdmissionUpdate(report, ())
        if any(
            e.evidence.document_id == OLD.url
            and e.version == "made"
            and e.text == OLD.text
            for e in events
        ):
            retry = tuple(sorted(self._waiting.difference(report.affected)))
            self._waiting.clear()
            self._admitted = True
            return AdmissionUpdate(report, retry)

        for i in report.affected:
            # Include blocked, pending and defeated steps. Multiple rules may
            # share the same XML, so losing one is insufficient to clear a row.
            if any(
                s.rule.evidence.document_id == NEW.url
                and s.rule.version == "made/articles-1-3-4-5"
                for s in self.proof(i).steps
            ):
                self._waiting.add(i)
            else:
                self._waiting.discard(i)
        return AdmissionUpdate(report, ())
