"""Wrong-adapter controls. A locally valid log can encode the wrong timeline."""

import json
from collections import Counter
from dataclasses import replace
from itertools import permutations

from certificate import verify
from model import Log
from policy_pilot import SOURCES, STOP, pilot, queries
from reference import batch
from replay import export
from source_audit import archive
from wage_audit import daily, key
from wage_check import receipt
from wage_panel import WagePanel


def counterfactual(admitted, mode):
    templates = {e.evidence.document_id: e for e in pilot().events}
    if mode not in ("arrival", "all_dates", "rewrite"):
        raise ValueError(mode)
    horizon = {"arrival": (), "all_dates": SOURCES, "rewrite": admitted}[mode]
    return Log(
        tuple(
            replace(
                templates[s.url],
                recorded=i,
                end=min((a.start for a in horizon if a.start > s.start), default=STOP),
            )
            for i, s in enumerate(admitted, 1)
        )
    )


def records():
    docs = archive()
    for dense in (False, True):
        panel = daily() if dense else queries()
        totals = {m: Counter() for m in ("arrival", "all_dates", "rewrite")}
        for order in permutations(SOURCES):
            engine = WagePanel(panel)
            for k in range(4):
                if k:
                    source = order[k - 1]
                    engine.admit(source.instrument, docs[source.url])
                prefix = tuple(s.instrument for s in order[:k])
                scoped = {s.url: docs[s.url] for s in order[:k]}
                for mode, counts in totals.items():
                    log = counterfactual(order[:k], mode)
                    for i, q in enumerate(panel):
                        true = engine.proof(i)
                        other = batch(log, q, k)
                        counts["snapshots"] += 1
                        if true == other:
                            continue
                        counts["different"] += 1
                        if key(true) != key(other):
                            counts["source"] += 1
                        else:
                            counts["same_source_different_step"] += 1
                        if true.status != other.status:
                            counts["status"] += 1
                        if not dense:
                            wire = export(other)
                            if not verify(wire, log, q, k):
                                raise AssertionError("internally inconsistent log")
                            try:
                                receipt(wire, prefix, q, scoped)
                            except ValueError as e:
                                if str(e) != "unverified proof":
                                    raise
                                counts["self_valid_prefix_rejected"] += 1
                            else:
                                raise AssertionError(
                                    "prefix checker accepted wrong timeline"
                                )
        yield {"daily": dense, "counts": totals}


if __name__ == "__main__":
    for row in records():
        print(json.dumps(row, sort_keys=True))
