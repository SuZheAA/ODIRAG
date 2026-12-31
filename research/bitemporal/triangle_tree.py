"""Closed-form flat witnesses for the disjoint triangle control only."""

import json
from hashlib import sha256

from component_audit import triangles
from rank_check import binding, check_rank, encode


def construct(k):
    if type(k) is not int or not 1 <= k <= 12:
        raise ValueError("outside frozen controls")
    args = triangles(k)
    _, _, wires, prices, selected = args
    # Unit prices. Keys start with sorted groups (a,b,c), then counter.
    d = 3 * k + 1

    def weight(index):
        return ((d + 2) << d) - (1 << (d - index - 1))

    tokens = []

    def visit(i, dual):
        if i == k:
            tokens.append(dual)
            return
        a = i * 3
        b_cost, c_cost = weight(a + 1), weight(a + 2)
        tokens.append(a)
        visit(i + 1, dual + [0, b_cost, 0])
        visit(i + 1, dual + [b_cost, 0, c_cost])

    visit(0, [])
    return args, [binding(wires, prices, selected), "optimal", tokens]


def verify_size(k):
    args, packet = construct(k)
    payload = encode(packet)
    if len(packet[2]) != 2 ** (k + 1) - 1 or check_rank(payload, *args) != "optimal":
        raise AssertionError(("invalid construction", k))
    packet[2].pop()
    if check_rank(encode(packet), *args) is not None:
        raise AssertionError(("truncation accepted", k))
    return {
        "k": k,
        "nodes": len(packet[2]) + 1,
        "bytes": len(payload),
        "sha256": sha256(payload).hexdigest(),
    }


if __name__ == "__main__":
    for size in range(1, 13):
        print(json.dumps(verify_size(size), sort_keys=True))
