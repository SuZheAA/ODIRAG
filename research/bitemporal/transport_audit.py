"""Public XML development replay. Reads archived sources only."""

import json
import zlib
from datetime import timedelta
from hashlib import sha256
from pathlib import Path

from bundle_limit_check import check
from bundle_limits import arrange
from proof_ranges import LocalRanges
from range_transport import TAG, _sizes, dispatch, verify
from reference import batch
from replay import export
from sick_versions import EXTENDED, QUERY, documents
from source_bundle import verify_bundle

STOP = EXTENDED[-1].stop
CUTS = (0, 1, 2, 3, 4)
CAPS = (50000, 100000, 180000, 500000)
ORDERS = ((0, 1, 2, 3), (3, 2, 1, 0), (0, 3, 1, 2))


def build(order):
    docs = documents(EXTENDED)
    view = LocalRanges(QUERY, STOP)
    for i, j in enumerate(order, 1):
        pin = EXTENDED[j]
        view.update(pin.rule(i, docs[pin.url]))
    return view, docs


def daily(view):
    requests = []
    wires = []
    for k in CUTS:
        day = QUERY.valid
        while day < STOP:
            p = view.proof(day, k)
            if p != batch(view.log, p.query, k):
                raise AssertionError(("point", day, k))
            requests.append((p.query, k))
            wires.append(export(p))
            day += timedelta(days=1)
    return tuple(requests), tuple(wires)


def compressed(packets):
    total = 0
    for raw in packets:
        blob = zlib.compress(raw, level=6)
        if zlib.decompress(blob) != raw:
            raise AssertionError("changed payload")
        total += TAG + len(blob)
    return total


def points(view, docs, requests, wires, cap):
    # Charge the same fixed framing fee per independent daily bundle.
    ends, prices, packets = arrange(view.log, requests, wires, docs, cap - TAG, fee=TAG)
    a = 0
    entries, xml = [], {}
    for b, raw in zip(ends, packets, strict=True):
        if len(raw) + TAG > cap or not verify_bundle(raw, view.log, requests[a:b]):
            raise AssertionError("daily bundle")
        data = json.loads(raw)
        entries.extend(data["entries"])
        xml.update(data["xml"])
        a = b
    if not check(_sizes(entries, xml), len(requests), cap, ends, prices):
        raise AssertionError("daily price")
    return {
        "packets": len(ends),
        "bytes": prices[-1],
        "entries": len(entries),
        "compressed": compressed(packets),
    }


def records():
    for order in ORDERS:
        view, docs = build(order)
        requests, wires = daily(view)
        for cap in CAPS:
            plan = dispatch(view, CUTS, docs, cap)
            if not verify(plan, view.log, QUERY, STOP, CUTS, cap):
                raise AssertionError("window")
            yield {
                "order": list(order),
                "cap": cap,
                "days": points(view, docs, requests, wires, cap),
                "window": {
                    "packets": len(plan.packets),
                    "compressed": compressed(p[TAG:] for p in plan.packets),
                    "bytes": plan.prices[-1],
                    "entries": plan.ends[-1],
                    "lengths": list(map(len, plan.packets)),
                    "digests": [sha256(p).hexdigest() for p in plan.packets],
                },
            }


def controls():
    source = Path(__file__).parent / "results/20261229-transport.jsonl"
    for original, r in zip(source.read_text().splitlines(), records(), strict=True):
        costs = {name: r[name].pop("compressed") for name in ("days", "window")}
        if json.loads(original) != r:
            raise ValueError("packet drift")
        yield {
            "order": r["order"],
            "cap": r["cap"],
            "zlib": zlib.ZLIB_RUNTIME_VERSION,
            **costs,
        }


if __name__ == "__main__":
    for record in controls():
        print(json.dumps(record, sort_keys=True), flush=True)
