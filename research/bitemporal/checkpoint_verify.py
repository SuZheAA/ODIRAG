"""Validate exact historical frame bytes and optimality from external v0 inputs."""

import json

from certificate import _expected
from checkpoint_check import check


def review(packet, plan, log, query, head, budget, *, by_bytes):
    """No imports of placement, history or batch engines. No parsing packet bytes."""
    if type(packet) is not bytes or type(head) is not int or not 0 <= head <= log.head:
        return False
    if type(budget) is not int or budget < 0 or type(by_bytes) is not bool:
        return False
    ticks = {}
    for e in log.events:
        if (
            e.recorded <= head
            and e.region == query.region
            and e.claim == query.claim
            and e.start <= query.valid < e.end
        ):
            ticks.setdefault(e.recorded, set()).add(e.slot)

    def line(values):
        return (
            json.dumps(
                values,
                sort_keys=True,
                ensure_ascii=False,
                default=str,
                separators=(",", ":"),
            ).encode()
            + b"\n"
        )

    header = line(["rp5-row-v1", _expected(log, query, 0)["query"], head, budget])
    if not packet.startswith(header):
        return False
    widths, prices, frames = [], [], []
    for tick in sorted(ticks):
        body = _expected(log, query, tick)
        steps = body["steps"]
        delta = [s for s in steps if s["rule"]["slot"] in ticks[tick]]
        full = line([tick, body["status"], 1, steps])
        partial = line([tick, body["status"], 0, delta])
        widths.append((len(steps), len(ticks[tick])))
        prices.append((len(full), len(partial)))
        frames.append((full, partial))

    cost = check(widths, budget, plan, costs=prices if by_bytes else None)
    if cost is None or (by_bytes and len(packet) != len(header) + cost):
        return False
    selected = set(plan.full)
    offset = len(header)
    for i, (full, partial) in enumerate(frames):
        expected = full if i in selected else partial
        if not packet.startswith(expected, offset):
            return False
        offset += len(expected)
    return offset == len(packet)
