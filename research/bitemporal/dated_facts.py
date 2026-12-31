"""Immutable inputs for one subject and one authorized fact history."""

from dataclasses import dataclass, field
from datetime import date

from model import Event, Log, Query, names


@dataclass(frozen=True, slots=True)
class Observation:
    scope: str
    key: str
    recorded: int
    start: date
    end: date
    value: bool | None
    source: str

    def __post_init__(self):
        names((self.scope, self.key, self.source))
        if (
            type(self.recorded) is not int
            or self.recorded < 1
            or type(self.start) is not date
            or type(self.end) is not date
            or self.start >= self.end
            or (self.value is not None and type(self.value) is not bool)
        ):
            raise ValueError("invalid dated fact")


@dataclass(frozen=True, slots=True)
class Ledger:
    query: Query
    stop: date
    log: Log = field(default_factory=Log)
    facts: tuple[Observation, ...] = ()

    def __post_init__(self):
        if (
            type(self.query) is not Query
            or self.query.facts
            or type(self.stop) is not date
            or self.stop <= self.query.valid
        ):
            raise ValueError("expected a fact-free template and a nonempty window")
        if type(self.log) is not Log or type(self.facts) is not tuple:
            raise ValueError("immutable inputs required")
        seen = set()
        for f in self.facts:
            if (
                type(f) is not Observation
                or f.scope != self.query.scope
                or (f.key, f.recorded) in seen
            ):
                raise ValueError("duplicate or out-of-scope observation")
            seen.add((f.key, f.recorded))

    @property
    def head(self):
        return max(self.log.head, max((f.recorded for f in self.facts), default=0))

    def append(self, *entries):
        if (
            not entries
            or any(type(e) not in (Observation, Event) for e in entries)
            or len({e.recorded for e in entries}) != 1
            or entries[0].recorded <= self.head
        ):
            raise ValueError("expected one new joint batch")
        rules = tuple(e for e in entries if type(e) is Event)
        facts = tuple(e for e in entries if type(e) is Observation)
        return Ledger(
            self.query,
            self.stop,
            self.log.append(*rules) if rules else self.log,
            self.facts + facts,
        )
