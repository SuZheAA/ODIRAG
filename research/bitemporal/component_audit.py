"""Paired display witness checks. Local development inputs only."""

import json
from hashlib import sha256
from pathlib import Path

from rank_check import check_rank
from rank_proof import certify
from smt_control import fixtures


def triangles(k, bridged=False):
    groups = [
        [f"{i:02}{x}", f"{i:02}{y}"] for i in range(k) for x, y in ("ab", "bc", "ac")
    ]
    if bridged:
        groups.extend([[f"{i:02}a", f"{i+1:02}a"] for i in range(k - 1)])
    prices = {(name, "1"): 1 for name in {"counter"}.union(*groups)}
    selected = tuple(sorted(s for s in prices if not s[0].endswith("c")))
    return *fixtures(groups, False), prices, selected


def _pair(args, limit, expected):
    row = {}
    for mode in ("flat", "split"):
        result = certify(*args, max_nodes=limit, decompose=mode == "split")
        payload = result.payload
        status = "open"
        if payload is not None:
            status = check_rank(payload, *args)
            if status != expected or result.nodes > limit:
                raise AssertionError((mode, limit, expected, result))
        elif result.nodes != limit:
            raise AssertionError("unspent budget without decision")
        row[mode] = {
            "nodes": result.nodes,
            "bytes": len(payload or b""),
            "status": status,
            "kind": json.loads(payload)[1] if payload else None,
            "sha256": sha256(payload).hexdigest() if payload else None,
        }
    return row


def records():
    for k in range(1, 13):
        for bridged in (False, True):
            args = triangles(k, bridged)
            row = _pair(args, 4096, "optimal")
            if bridged and row["flat"] != row["split"]:
                raise AssertionError(("connected fallback", k))
            if (
                not bridged
                and row["flat"]["status"] == "optimal"
                and row["flat"]["nodes"] < 2 ** (k + 1) - 1
            ):
                raise AssertionError(("lower bound", k))
            yield {"k": k, "bridge": bridged, "budget": 4096, **row}
    path = Path(__file__).parent / "results" / "20261226-smt.jsonl"
    with path.open() as f:
        next(f)
        for case in map(json.loads, f):
            data = fixtures(case["groups"], case["case"][2])
            prices = {(s, "1"): p for s, p in case["prices"].items()}
            for pick in case["budgets"]:
                selected = tuple((s, "1") for s in pick["selected"])
                expected = (
                    "optimal" if pick["selected"] == case["optimum"][1] else "better"
                )
                for limit in (4, 32, 4096):
                    yield {
                        "case": case["case"],
                        "search_limit": pick["limit"],
                        "budget": limit,
                        **_pair((*data, prices, selected), limit, expected),
                    }


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True, separators=(",", ":")))
