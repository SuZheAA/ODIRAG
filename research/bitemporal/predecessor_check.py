"""Certify a feasible path and a price lower bound without running the planner."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Certificate:
    actions: str
    price: int
    # Layer entries: predecessor, delta count, emitted bytes, prefix cost.
    labels: tuple[tuple[tuple[int, int, int, int], ...], ...]


def verify(raw, table, depth, limit, proof, *, max_states=100000):
    """The caller rebuilds raw receipts and the price table from trusted inputs."""
    if (
        type(proof) is not Certificate
        or type(proof.actions) is not str
        or type(proof.labels) is not tuple
        or type(proof.price) is not int
        or not raw
        or len(raw) != len(proof.actions)
        or len(raw) != len(proof.labels)
        or not proof.actions.startswith("F")
        or any(type(x) is not int or x < 0 for x in (depth, limit, max_states))
    ):
        return False
    body, full, delta = table
    # Primal. Recompute cumulative read cost only for stored steps after a restart.
    charge = 0
    stored = []
    for j, tag in enumerate(proof.actions):
        if tag == "F":
            charge += full[j]
            stored = [j]
        elif tag == "W":
            charge += delta[stored[-1], j]
            stored.append(j)
        elif tag != "R" or body[stored[-1]] != body[j]:
            return False
        output = sum(len(raw[p]) for p in stored)
        if (
            len(stored) > depth + 1
            or output + (len(raw[j]) if tag == "R" else 0) > limit
        ):
            return False
    if charge != proof.price:
        return False

    # Dual. Every legal edge must terminate in a labeled state. A label may
    # increase by at most the edge cost, including on an entirely unused path.
    prior = {}
    for j, rows in enumerate(proof.labels):
        if type(rows) is not tuple or len(rows) > max_states:
            return False
        max_states -= len(rows)
        current = {}
        for row in rows:
            if (
                type(row) is not tuple
                or len(row) != 4
                or any(type(x) is not int or x < 0 for x in row)
            ):
                return False
            key = row[:3]
            if key in current:
                return False
            current[key] = row[3]
        n = len(raw[j])
        restart = (j, 0, n)
        if (
            restart not in current
            or current[restart] > min(prior.values(), default=0) + full[j]
        ):
            return False
        required = {restart}
        for (p, count, total), bound in prior.items():
            if total > limit - n:
                continue
            if count < depth:
                nxt = (j, count + 1, total + n)
                if nxt not in current or current[nxt] > bound + delta[p, j]:
                    return False
                required.add(nxt)
            if body[j] == body[p]:
                reuse = (p, count, total)
                if reuse not in current or current[reuse] > bound:
                    return False
                required.add(reuse)
        if required != current.keys():
            return False
        prior = current
    return min(prior.values()) == charge
