"""Single and simultaneous late changes on a fixed twelve-triangle panel."""

import json
from dataclasses import replace

from incremental import Indexed
from rank_check import check_rank
from rank_probe import probe
from replay import export
from test_cost_search import panel
from transfer_audit import stream


def cases():
    _, prior, _ = stream(12, 4096)
    log, req, _, prices, selected = prior
    first = tuple(e for e in log.events if e.recorded == 1)
    second = tuple(e for e in log.events if e.recorded == 2)
    sources = {e.evidence.document_id: e for e in first}
    current_requests = tuple((q, 3) for q, _ in req)
    for distractors in (False, True):
        for target in range(12):
            panel_idx = Indexed(tuple(q for q, _ in req))
            panel_idx.update(*first)
            panel_idx.update(*second)
            edits = []
            rows = range(12) if distractors else (target,)
            for i in rows:
                claim = str(3 * i)
                letter = "a" if i == target else "c"
                name = f"{(i+1)%12:02}{letter}"
                edits.append(
                    replace(
                        sources[name], recorded=3, slot=("p", name, claim), claim=claim
                    )
                )
            update = panel_idx.update(*edits)
            if update.affected != tuple(3 * i for i in rows) or update.decisions:
                raise AssertionError("proof-only update mismatch")
            for requests in (req, current_requests):
                data = panel(panel_idx.log, requests)
                actual = tuple(
                    export(panel_idx.proof(i, k)) for i, (_, k) in enumerate(requests)
                )
                if actual != data[2]:
                    raise AssertionError("batch replay mismatch")
            if prior[2] != panel(panel_idx.log, req)[2]:
                raise AssertionError("old cutoff changed")
            yield distractors, target, prior, (*data, prices, selected)


def records():
    for many, target, prior, current in cases():
        row = {"many": many, "target": target}
        for order in ("key", "exclusive", "delta"):
            result = probe(current, priority=order, budget=2, prior=prior)
            if result.packet is None:
                row[order] = None
            else:
                if check_rank(result.packet, *current) != "better":
                    raise AssertionError("unverified improvement")
                row[order] = json.loads(result.packet)[2]
        yield row


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, separators=(",", ":")))
