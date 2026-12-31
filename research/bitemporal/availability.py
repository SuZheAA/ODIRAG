"""External XML availability for frozen, already verified RP-5 snapshots."""

import json
from collections.abc import Mapping
from dataclasses import dataclass

from model import Log
from source_bundle import Requests, verify_bundle

Registration = tuple[bytes, Log, Requests]


@dataclass(frozen=True)
class Changes:
    touched: frozenset[int]  # missing set changed, even if still blocked
    lost: frozenset[int]  # last update took a complete set to incomplete
    restored: frozenset[int]  # now eligible for rechecking, not authorized
    rebuilt: bool


class Availability:
    """Single writer. Row IDs are registration positions. External store starts empty."""

    def __init__(self, rows: tuple[Registration, ...], *, fanout_limit: int = 4096):
        if type(fanout_limit) is not int or fanout_limit < 0:
            raise ValueError("invalid incidence budget")
        self._limit = fanout_limit
        self._expected: dict[str, bytes] = {}
        self._uses: dict[str, set[int]] = {}
        self._needs: list[frozenset[str]] = []
        for i, (payload, log, requests) in enumerate(rows):
            if not verify_bundle(payload, log, requests):
                raise ValueError(f"unverified registration {i}")
            files = json.loads(payload)["xml"]
            self._needs.append(frozenset(files))
            for url, text in files.items():
                raw = text.encode()
                if self._expected.setdefault(url, raw) != raw:
                    raise ValueError("incompatible pins")
                self._uses.setdefault(url, set()).add(i)
        self._present: set[str] = set()
        self._missing = [set(keys) for keys in self._needs]

    def missing(self, row: int) -> frozenset[str] | None:
        """None means no source obligation. An empty set means all required bytes match."""
        if type(row) is not int or not 0 <= row < len(self._needs):
            raise IndexError(row)
        return frozenset(self._missing[row]) if self._needs[row] else None

    def update(self, changes: Mapping[str, bytes | None]) -> Changes:
        """Supply final bytes or None for each replaced or removed external file."""
        flips = set()
        for url, raw in changes.items():
            if type(url) is not str or url not in self._expected:
                raise ValueError("unknown source")
            if raw is not None and type(raw) is not bytes:
                raise ValueError("expected bytes or deletion")
            if (raw == self._expected[url]) != (url in self._present):
                flips.add(url)

        rebuild = sum(len(self._uses[url]) for url in flips) > self._limit
        self._present.symmetric_difference_update(flips)
        if rebuild:
            fresh = [keys.difference(self._present) for keys in self._needs]
            touched = {i for i, new in enumerate(fresh) if new != self._missing[i]}
            was_ready = {i for i in touched if not self._missing[i]}
            self._missing = [set(keys) for keys in fresh]
        else:
            touched = {i for url in flips for i in self._uses[url]}
            was_ready = {i for i in touched if not self._missing[i]}
            for url in flips:
                for i in self._uses[url]:
                    if url in self._present:
                        self._missing[i].remove(url)
                    else:
                        self._missing[i].add(url)
        # A touched row that was complete must have lost a required file.
        # Report final states only, never intermediate losses within the batch.
        return Changes(
            frozenset(touched),
            frozenset(was_ready),
            frozenset(i for i in touched if not self._missing[i]),
            rebuild,
        )
