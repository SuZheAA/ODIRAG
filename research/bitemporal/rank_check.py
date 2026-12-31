"""Read-only RP-5 display rank witness verifier. No optimizer imports."""

import json
from hashlib import sha256

from certificate import verify


def encode(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


def binding(wires, prices, selected):
    """Bind the ordered complete proofs, versioned prices and candidate."""
    entries = sorted(prices.items())
    return sha256(encode(["rp5-rank-v1", wires, entries, selected])).hexdigest()


def _obligations(log, requests, wires):
    if not requests or type(wires) is not tuple or len(requests) != len(wires):
        raise ValueError("invalid panel")
    domain, mandatory, groups = set(), set(), []
    for (q, k), wire in zip(requests, wires, strict=True):
        if not verify(wire, log, q, k):
            raise ValueError("unverified proof")
        proof = json.loads(wire)
        verdict = proof["status"]
        winners = []
        for step in proof["steps"]:
            rule = step["rule"]
            key = (rule["evidence"]["document_id"], rule["version"])
            domain.add(key)
            supports = (
                verdict in ("oppose", "support")
                and step["state"] == "active"
                and rule["effect"] == verdict
            )
            if supports:
                winners.append((rule["priority"], key))
            if not supports or rule["unless"]:
                mandatory.add(key)
        if verdict in ("oppose", "support"):
            top = max(p for p, _ in winners)
            groups.append({key for p, key in winners if p == top})
    return sorted(domain), mandatory, groups


def _tree(nodes, keys, mandatory, groups, prices, selected):
    # Encode lexicographic tie-breaking as a reward for earlier selected keys.
    n = len(keys)
    reward = {s: 1 << (n - i - 1) for i, s in enumerate(keys)}

    def score(taken):
        primary = sum(prices[s] for s in taken) * (n + 1) + len(taken)
        return (primary << n) - sum(reward[s] for s in taken)

    target = score(selected)
    pending = [(mandatory, set())]
    for token in nodes:
        if not pending:
            return False
        taken, out = pending.pop()
        if type(token) is int:
            if not 0 <= token < n:
                return False
            s = keys[token]
            if s in taken or s in out:
                return False
            pending.append((taken, out | {s}))
            pending.append((taken | {s}, out))
        elif token is None:
            if not any(group <= out for group in groups):
                return False
        elif type(token) is list and len(token) == len(groups):
            loads = {}
            for weight, group in zip(token, groups, strict=True):
                if type(weight) is not int or weight < 0:
                    return False
                if weight:
                    free = group - out
                    if not free or not group.isdisjoint(taken):
                        return False
                    for s in free:
                        loads[s] = loads.get(s, 0) + weight
            if any(load > score((s,)) for s, load in loads.items()):
                return False
            if score(taken) + sum(token) < target:
                return False
        else:
            return False
    return not pending


def _partition(tokens, keys, mandatory, groups, prices, selected):
    """Check the supplied cut directly, without trusting a graph traversal."""
    if len(tokens) < 2:
        return False
    owner, blocks = {}, []
    for i, pair in enumerate(tokens):
        if type(pair) is not list or len(pair) != 2:
            return False
        ids, tree = pair
        if type(ids) is not list or not ids or type(tree) is not list:
            return False
        if any(type(j) is not int or not 0 <= j < len(keys) for j in ids):
            return False
        if ids != sorted(ids):
            return False
        domain = [keys[j] for j in ids]
        for s in domain:
            if s in owner or s in mandatory:
                return False
            owner[s] = i
        blocks.append((domain, [], tree))

    required_keys = set()
    for group in groups:
        if not group.isdisjoint(mandatory):
            continue
        index = owner.get(next(iter(group)))
        if index is None or any(owner.get(s) != index for s in group):
            return False
        blocks[index][1].append(group)
        required_keys.update(group)
    chosen = set(selected) - mandatory
    if owner.keys() != required_keys or not chosen <= required_keys:
        return False
    return all(
        _tree(tree, domain, set(), targets, prices, chosen.intersection(domain))
        for domain, targets, tree in blocks
    )


def check_rank(payload, log, requests, wires, prices, selected):
    """Return 'optimal', 'better' (strict counterexample), or None on rejection."""
    if type(payload) is not bytes or type(selected) is not tuple:
        return None
    try:
        data = json.loads(payload.decode())
        if type(data) is not list or len(data) != 3 or encode(data) != payload:
            return None
        digest, kind, tokens = data
        if type(tokens) is not list:
            return None
        keys, mandatory, groups = _obligations(log, requests, wires)
        prices = dict(prices)
        if set(keys) != prices.keys() or any(
            type(p) is not int or p < 0 for p in prices.values()
        ):
            return None
        if digest != binding(wires, prices, selected):
            return None

        def feasible(items):
            return (
                tuple(sorted(set(items))) == items
                and mandatory <= set(items) <= prices.keys()
                and all(not group.isdisjoint(items) for group in groups)
            )

        if not feasible(selected):
            return None
        if kind == "basis":
            # Feasibility above always uses ALL current obligations. A lower
            # bound for a relaxation also holds for the full problem.
            if len(tokens) != 3:
                return None
            indices, kind, tokens = tokens
            if (
                kind not in ("optimal", "components")
                or type(tokens) is not list
                or type(indices) is not list
                or any(type(i) is not int or not 0 <= i < len(groups) for i in indices)
            ):
                return None
            groups = [groups[i] for i in indices]
        if kind == "optimal" and _tree(
            tokens, keys, mandatory, groups, prices, selected
        ):
            return kind
        if kind == "components" and _partition(
            tokens, keys, mandatory, groups, prices, selected
        ):
            return "optimal"
        if kind == "better":
            if any(type(i) is not int or not 0 <= i < len(keys) for i in tokens):
                return None
            other = tuple(keys[i] for i in tokens)

            def rank(items):
                return sum(prices[s] for s in items), len(items), items

            if feasible(other) and rank(other) < rank(selected):
                return kind
    except (ValueError, TypeError, RecursionError):
        return None
    return None
