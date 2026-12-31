"""Capped RP-5 dispatch of complete date windows under one external authorization."""

import json
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
from itertools import pairwise

from bundle_limit_check import check
from bundle_limits import arrange
from range_certificate import representatives
from replay import export
from source_bundle import FORMAT, _encode, verify_bundle

TAG = sha256().digest_size


@dataclass(frozen=True)
class Dispatch:
    ends: tuple[int, ...]
    prices: tuple[int, ...]
    packets: tuple[bytes, ...]


def _scope(query, stop, cuts, head, cap):
    if (
        type(stop) is not date
        or stop <= query.valid
        or type(cuts) is not tuple
        or not cuts
        or any(type(k) is not int or not 0 <= k <= head for k in cuts)
        or any(a >= b for a, b in pairwise(cuts))
        or type(cap) is not int
        or cap < TAG
    ):
        raise ValueError("invalid date window, knowledge sequence or budget")
    q = asdict(query)
    q["valid"] = query.valid.isoformat()
    return sha256(_encode(["rp5-window-v1", q, stop.isoformat(), cuts])).digest()


def _tag(scope, a, b, raw):
    # A consistency check only. No authentication or secrecy claim.
    return sha256(scope + _encode([a, b]) + raw).digest()


def dispatch(view, cuts, documents, cap):
    """Send one left-edge proof per maximal body, with actual XML in each packet."""
    slots, wires = [], []
    query = view.proof(view.runs(0)[0].start, 0).query
    scope = _scope(query, view.stop, cuts, view.log.head, cap)
    for k in cuts:
        for run in view.runs(k):
            p = view.proof(run.start, k)
            slots.append((p.query, k))
            wires.append(export(p))
    ends, prices, payloads = arrange(
        view.log, tuple(slots), tuple(wires), documents, cap - TAG, fee=TAG
    )
    packets = tuple(
        _tag(scope, a, b, raw) + raw
        for a, b, raw in zip((0,) + ends[:-1], ends, payloads, strict=True)
    )
    return Dispatch(ends, prices, packets)


def _sizes(entries, xml):
    """Independent all-cut price table from verified entries, not sender prices."""
    weights = {url: len(_encode({url: text})) - 2 for url, text in xml.items()}
    overhead = TAG + len(_encode({"format": FORMAT, "entries": [], "xml": {}}))
    sizes = {}
    for i, entry in enumerate(entries):
        receipt = entry[1]
        files = set()
        if receipt is not None:
            for source in json.loads(receipt)["sources"]:
                files.add(source["xml"])
                files.update(link["target_xml"] for link in source["links"])
        sizes[i] = len(_encode(entry)), files
    price = {}
    for a in range(len(entries)):
        total, seen = overhead, set()
        for b in range(a, len(entries)):
            weight, files = sizes[b]
            total += weight + int(b != a)
            for file in files - seen:
                total += weights[file] + int(bool(seen))
                seen.add(file)
            price[a, b + 1] = total
    return price


def verify(plan, log, query, stop, cuts, cap):
    """Offline check against trusted query/period/log. No sender files needed outside packets."""
    if (
        type(plan) is not Dispatch
        or type(plan.ends) is not tuple
        or type(plan.packets) is not tuple
        or len(plan.ends) != len(plan.packets)
    ):
        return False
    try:
        scope = _scope(query, stop, cuts, log.head, cap)
        requests = tuple(
            (q, k) for k in cuts for q, _ in representatives(log, query, stop, k)
        )
        entries, xml = [], {}
        a = 0
        for b, blob in zip(plan.ends, plan.packets, strict=True):
            if (
                type(b) is not int
                or not a < b <= len(requests)
                or type(blob) is not bytes
                or not TAG < len(blob) <= cap
            ):
                return False
            raw = blob[TAG:]
            if blob[:TAG] != _tag(scope, a, b, raw) or not verify_bundle(
                raw, log, requests[a:b]
            ):
                return False
            data = json.loads(raw)
            entries.extend(data["entries"])
            for key, text in data["xml"].items():
                if xml.setdefault(key, text) != text:
                    return False
            a = b
        if a != len(requests):
            return False
        costs = _sizes(entries, xml)
        a = 0
        for b, blob in zip(plan.ends, plan.packets, strict=True):
            if costs[a, b] != len(blob):
                return False
            a = b
        return check(costs, len(requests), cap, plan.ends, plan.prices)
    except (ValueError, RecursionError):
        return False
