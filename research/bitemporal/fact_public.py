"""Public XML and simulated observations, not independent labels or eligibility advice."""

import json
from collections import Counter
from dataclasses import replace
from datetime import date, timedelta
from hashlib import sha256

from apprentice_text import AGE, CLAIM, EDITIONS, SERVICE, documents
from dated_facts import Observation
from fact_calendar import Calendar
from fact_oracle import point
from fact_receipt import packet, verify
from model import Query
from public_boundaries import RETROSPECTIVE, retrospective
from reference import batch
from source_audit import archive

D = timedelta(days=1)
START = date(2025, 3, 28)
Q = Query("UK", CLAIM, START, (), "dev/worker-1/5(1)(b)", True)


def obs(q, k, key, a, b, value, source):
    return Observation(q.scope, key, k, q.valid + a * D, q.valid + b * D, value, source)


def apprentice(order):
    # Day offsets 2/3/4/6 are Mar 30, Mar 31, Apr 1 and Apr 3.
    first, second = (EDITIONS[i] for i in order)
    return (
        (
            *first.rules(1),
            obs(Q, 1, AGE, 0, 2, True, "birthday"),
            obs(Q, 1, SERVICE, 0, 6, True, "initial-start"),
        ),
        (
            *second.rules(2),
            obs(Q, 2, AGE, 2, 9, False, "birthday"),
            obs(Q, 2, SERVICE, 6, 9, False, "initial-start"),
        ),
        (obs(Q, 3, SERVICE, 3, 6, False, "continuity-correction"),),
        (obs(Q, 4, SERVICE, 3, 6, None, "correction-retracted"),),
        (obs(Q, 5, SERVICE, 3, 6, False, "continuity-confirmed"),),
        (obs(Q, 6, AGE, 2, 9, False, "age-reconfirmed"),),
    )


def apprentice_truth(order, k, i):
    # Direct developer expectation, independent of the three-rule encoding.
    version = int(i >= 4)
    if version not in order[:k]:
        return None, "unknown"
    age = True if i < 2 else False if k >= 2 else None
    inside = True if i < 6 else False if k >= 2 else None
    if 3 <= i < 6 and k >= 3:
        inside = None if k == 4 else False
    if age or inside:
        status = "support"
    elif age is None or inside is None:
        status = "unknown"
    else:
        status = "oppose"
    return str(EDITIONS[version].start), status


def sick():
    # Two hypothetical spells. Between spells the two conditions are absent.
    rule = retrospective()[0].events[0]
    related, onset = rule.requires
    q = replace(RETROSPECTIVE.question(rule.start), scope="dev/employee-2/reg2")
    return q, (
        (
            rule,
            obs(q, 1, onset, 0, 5, False, "began-12-March"),
            obs(q, 1, related, 0, 5, True, "first-spell"),
        ),
        (obs(q, 2, onset, 10, 16, True, "began-23-March"),),
        (obs(q, 3, related, 10, 16, True, "second-spell"),),
        (obs(q, 4, related, 10, 16, None, "record-retracted"),),
    )


def replay(name, q, n, stream, docs, truth):
    view = Calendar(q, q.valid + n * D)
    packets = []
    counts = Counter()
    for k in range(len(stream) + 1):
        if k:
            view.update(*stream[k - 1])
        raw = packet(view, k, documents=docs)
        packets.append(raw)
        counts["segments"] += len(view.cells(k))
    ledger = view.ledger
    digest = sha256()
    for k, raw in enumerate(packets):
        if raw != packet(view, k, documents=docs) or not verify(
            raw, ledger, k, documents=docs
        ):
            raise AssertionError(("public history", name, k))
        digest.update(sha256(raw).digest())
        prior = None
        fixed = view.read(q.valid, k)[1].query
        for i in range(n):
            day = q.valid + i * D
            result = view.read(day, k)
            selected, p = result
            version, label = truth(k, i)
            versions = {s.rule.version for s in p.steps}
            if (
                result != point(ledger, day, k)
                or versions != ({version} if version else set())
                or p.status != label
            ):
                raise AssertionError(("public point", name, k, i))
            stale = batch(ledger.log, replace(fixed, valid=day), p.cutoff)
            counts["points"] += 1
            counts["fixed_answer_error"] += int(stale.status != p.status)
            counts["fixed_step_error"] += int(stale.steps != p.steps)
            if prior is not None:
                prev, prev_p = prior
                if (prev, prev_p.steps) != (
                    selected,
                    p.steps,
                ) and prev_p.status == p.status:
                    counts["hidden_boundary"] += 1
            prior = result
    return {"name": name, "counts": dict(counts), "sha256": digest.hexdigest()}


def records():
    for order in ((0, 1), (1, 0)):
        yield replay(
            f"apprentice-{order[0]}",
            Q,
            9,
            apprentice(order),
            documents(),
            lambda k, i, order=order: apprentice_truth(order, k, i),
        )
    q, stream = sick()
    yield replay(
        "two-spells",
        q,
        16,
        stream,
        archive(),
        lambda k, i: (
            "made" if k else None,
            "support" if k == 3 and i >= 10 else "unknown",
        ),
    )


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True))
