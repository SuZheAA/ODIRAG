"""Full-period public replay. Official XML with AI-coded questions and simulated ticks."""

import json
from collections import Counter
from dataclasses import replace
from datetime import timedelta
from hashlib import sha256
from itertools import permutations
from xml.etree import ElementTree

import lineage
import policy_pilot
from model import Log
from proof_ranges import LocalRanges
from public_boundaries import RETROSPECTIVE, retrospective, transition
from range_certificate import packet, verify_range
from reference import batch
from sick_versions import LOCATOR, QUERY, STOP, VERSIONS, check_anchor, documents
from source_audit import archive
from wage_panel import WagePanel

DAY = timedelta(days=1)


def replay(name, query, end, log, docs):
    view = LocalRanges(query, end)
    frozen = []
    counts = Counter()
    digest = sha256()
    for k in range(log.head + 1):
        if k:
            view.update(*(e for e in log.events if e.recorded == k))
        raw = packet(view, k, documents=docs)
        frozen.append(raw)
        digest.update(sha256(raw).digest())
        counts["runs"] += len(view.runs())
        counts["windows"] += 1
        day = query.valid
        prior = None
        while day < end:
            p = view.proof(day)
            if p != batch(log, replace(query, valid=day), k):
                raise AssertionError((name, k, day))
            if (
                prior is not None
                and prior.status == p.status
                and prior.steps != p.steps
            ):
                counts["same_verdict_cut"] += 1
            counts["day_checks"] += 1
            prior = p
            day += DAY
    for k, raw in enumerate(frozen):
        if packet(view, k, documents=docs) != raw or not verify_range(
            raw, log, query, end, k, documents=docs
        ):
            raise AssertionError(("history", name, k))
    return {"name": name, "counts": dict(counts), "sha256": digest.hexdigest()}


def sick(order, docs):
    log = Log()
    for k, v in enumerate(order, 1):
        log = log.append(v.rule(k, docs[v.url]))
    result = replay("first_day", QUERY, STOP, log, docs)
    result["order"] = [str(v.start) for v in order]
    # Independent expected IDs from the three fixed editorial windows.
    costs = Counter()
    for k in range(4):
        for offset in range(24):
            day = QUERY.valid + offset * DAY
            p = batch(log, replace(QUERY, valid=day), k)
            which = 0 if offset < 4 else 1 if offset < 15 else 2
            expected = VERSIONS[which] if VERSIONS[which] in order[:k] else None
            actual = p.steps[0].rule.version if p.steps else None
            if actual != (str(expected.start) if expected else None):
                raise AssertionError("wrong version")
            label = "unknown" if not expected else "support" if which == 0 else "oppose"
            if p.status != label:
                raise AssertionError("wrong direction")
            if k == 3:
                # Negative control: first day vs a fixed later observation day.
                observed = batch(log, replace(QUERY, valid=VERSIONS[-1].start), k)
                costs["wrong_observation_version"] += int(p.steps != observed.steps)
                costs["wrong_observation_status"] += int(p.status != observed.status)
                node = ElementTree.fromstring(docs[expected.url]).find(
                    f".//*[@id='{LOCATOR}']//{{*}}Text"
                )
                flat = " ".join("".join(node.itertext()).split())
                # Naive recognition of the obsolete ordinal, not exact phrase matching.
                costs["retained_old_ordinal"] += int(
                    ("12th" in flat) != (p.status == "support")
                )
    result["final_controls"] = dict(costs)
    return result


def records():
    docs = archive()
    check_anchor(docs[RETROSPECTIVE.url])
    pinned = documents()
    for order in permutations(VERSIONS):
        yield sick(order, pinned)
    for name, (log, questions) in (
        ("retrospective", retrospective()),
        ("transition", transition()),
        ("lineage", (lineage.pilot(), lineage.panel())),
    ):
        for i, q in enumerate(questions):
            # Hold facts fixed while varying the effective date over the study.
            start = min(e.start for e in log.events) - DAY
            stop = max(e.end for e in log.events)
            if name == "lineage":
                start = lineage.NEW.commenced - DAY
            if any(replace(prev, valid=q.valid) == q for prev in questions[:i]):
                continue
            yield replay(f"{name}-{i}", replace(q, valid=start), stop, log, docs)
    for order in permutations(policy_pilot.SOURCES):
        adapter = WagePanel(policy_pilot.queries())
        for source in order:
            adapter.admit(source.instrument, docs[source.url])
        record = replay(
            "wage", policy_pilot.queries()[0], policy_pilot.STOP, adapter.log, docs
        )
        record["order"] = [s.instrument for s in order]
        yield record


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True))
