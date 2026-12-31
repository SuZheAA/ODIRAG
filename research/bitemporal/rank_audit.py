"""Offline recheck of frozen RP-5 candidates. No Z3 or search execution."""

import json
from pathlib import Path

from rank_check import check_rank
from rank_proof import certify
from smt_control import fixtures


def records():
    path = Path(__file__).parent / "results" / "20261226-smt.jsonl"
    with path.open() as f:
        limits = json.loads(next(f))["budgets"]
        for row in map(json.loads, f):
            data = fixtures(row["groups"], row["case"][2])
            prices = {(s, "1"): p for s, p in row["prices"].items()}
            for pick in row["budgets"]:
                selected = tuple((s, "1") for s in pick["selected"])
                exact = pick["selected"] == row["optimum"][1]
                expected = "optimal" if exact else "better"
                checks = []
                witness = None
                for limit in limits:
                    result = certify(*data, prices, selected, max_nodes=limit)
                    payload = result.payload
                    if payload is None:
                        if witness is not None or result.nodes != limit:
                            raise AssertionError("invalid audit prefix")
                        status = "open"
                    else:
                        status = check_rank(payload, *data, prices, selected)
                        if status != expected or (witness and witness != payload):
                            raise AssertionError((row["case"], pick, limit, status))
                        witness = payload
                    checks.append([limit, result.nodes, status, len(payload or b"")])
                yield {
                    "case": row["case"],
                    "search_limit": pick["limit"],
                    "search_proved": pick["proven"],
                    "candidate": pick["selected"],
                    "checks": checks,
                    "witness": witness.decode() if witness else None,
                }


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, separators=(",", ":")))
