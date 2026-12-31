"""Minimum canonical source-bundle bytes for a fixed ordered authorized stream."""

import json
from bisect import bisect_left
from dataclasses import dataclass

from source_bundle import FORMAT, _encode, pack, verify_bundle

# Each entry carries a leading comma, except the first one in a nonempty pack.
HEADER = len(_encode({"format": FORMAT, "entries": [], "xml": {}})) - 1


@dataclass(frozen=True)
class Item:
    entry: int
    files: tuple[tuple[str, int], ...]


def measure(single, log, request):
    """Use only verified registration data with the current frozen XML pins."""
    if not verify_bundle(single, log, (request,)):
        raise ValueError("invalid source registration")
    data = json.loads(single)
    return Item(
        len(_encode(data["entries"][0])) + 1,
        tuple(
            (url, len(_encode({url: text})) - 1) for url, text in data["xml"].items()
        ),
    )


class Limited:
    """Trusted items from one registration scope. Only drafts may be repacked."""

    def __init__(self, cap, *, fee=0):
        if type(cap) is not int or cap < 0:
            raise ValueError("invalid byte cap")
        if type(fee) is not int or fee < 0:
            raise ValueError("invalid packet fee")
        self._cap = cap
        self._fee = fee
        self._entries = [0]
        self._last = {}
        self._parent = []
        self._prices = [0]
        self.candidates = 0

    def append(self, item):
        """Return the new optimal prefix cost. An oversize request is atomic."""
        size = HEADER + item.entry + sum(w for _, w in item.files) - bool(item.files)
        if size > self._cap:
            raise ValueError("single verified request exceeds cap")
        end = len(self._entries)
        total = self._entries[-1] + item.entry
        for url, weight in item.files:
            self._last[url] = end, weight

        # For cut j in [lo, hi), the XML union, hence its entire overhead, is fixed.
        order = sorted(self._last.values())
        xml = sum(w for _, w in order)
        best = None
        lo = 0
        for hi, weight in [*order, (end, 0)]:
            if lo < hi:
                fixed = HEADER + total + xml - int(xml != 0)
                j = bisect_left(self._entries, fixed - self._cap, lo, hi)
                if j < hi:
                    self.candidates += 1
                    price = self._prices[j] + fixed - self._entries[j] + self._fee
                    if best is None or price < best[0]:
                        best = price, j
            xml -= weight
            lo = hi
        price, split = best
        self._entries.append(total)
        self._prices.append(price)
        self._parent.append(split)
        return price

    def plan(self):
        ends = []
        pos = len(self._parent)
        while pos:
            ends.append(pos)
            pos = self._parent[pos - 1]
        return tuple(reversed(ends)), tuple(self._prices)


def arrange(log, requests, wires, documents, cap, *, fee=0):
    """One already authorized scope. No partial output on infeasibility."""
    if (
        not requests
        or len(requests) != len(wires)
        or len({q.scope for q, _ in requests}) != 1
    ):
        raise ValueError("expected one scope and one proof per request")
    stream = Limited(cap, fee=fee)
    for request, wire in zip(requests, wires, strict=True):
        singleton = pack(log, (request,), (wire,), documents)
        stream.append(measure(singleton, log, request))
    ends, prices = stream.plan()
    packets = []
    start = 0
    for stop in ends:
        raw = pack(log, requests[start:stop], wires[start:stop], documents)
        if len(raw) > cap or len(raw) + fee != prices[stop] - prices[start]:
            raise ValueError("bundle price drift")
        packets.append(raw)
        start = stop
    return ends, prices, tuple(packets)
