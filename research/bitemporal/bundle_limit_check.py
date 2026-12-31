"""Quadratic independent price and proof controls on bounded public panels."""

from hashlib import sha256

from source_bundle import pack, verify_bundle


def catalog(log, requests, wires, documents):
    """Trusted local calibration only. Never accept a price matrix from a sender."""
    if not requests or len(requests) != len(wires):
        raise ValueError("expected one certificate per request")
    if len({q.scope for q, _ in requests}) != 1:
        raise ValueError("different evidence scopes")
    sizes, digests = {}, {}
    for stop in range(1, len(requests) + 1):
        for start in range(stop):
            group = requests[start:stop]
            raw = pack(log, group, wires[start:stop], documents)
            if not verify_bundle(raw, log, group):
                raise ValueError("invalid contiguous bundle")
            sizes[start, stop] = len(raw)
            digests[start, stop] = sha256(raw).hexdigest()
    return sizes, digests


def check(sizes, n, cap, ends, prices, *, fee=0):
    """For a trusted catalog, check primal cuts and lower bounds at every prefix."""
    if type(cap) is not int or cap < 0 or type(fee) is not int or fee < 0:
        return False
    if type(ends) is not tuple or type(prices) is not tuple or len(prices) != n + 1:
        return False
    if any(type(x) is not int or x < 0 for x in prices) or prices[0]:
        return False
    for stop in range(1, n + 1):
        tight = False
        for start in range(stop):
            length = sizes[start, stop]
            if length <= cap:
                slack = prices[start] + length + fee - prices[stop]
                if slack < 0:
                    return False
                tight |= slack == 0
        if not tight:
            return False
    start = total = 0
    for stop in ends:
        if type(stop) is not int or not start < stop <= n:
            return False
        length = sizes[start, stop]
        if length > cap:
            return False
        total += length + fee
        start = stop
    return start == n and total == prices[-1]


def verify_dispatch(
    log, requests, wires, documents, cap, ends, prices, packets, *, fee=0
):
    """Bind each transmitted bundle to its assigned slice and to external bytes."""
    if (
        type(packets) is not tuple
        or type(ends) is not tuple
        or len(packets) != len(ends)
    ):
        return False
    try:
        sizes, digests = catalog(log, requests, wires, documents)
    except ValueError:
        return False
    if not check(sizes, len(requests), cap, ends, prices, fee=fee):
        return False
    start = 0
    for stop, raw in zip(ends, packets, strict=True):
        if (
            type(raw) is not bytes
            or len(raw) != sizes[start, stop]
            or sha256(raw).hexdigest() != digests[start, stop]
            or not verify_bundle(raw, log, requests[start:stop])
        ):
            return False
        start = stop
    return True
