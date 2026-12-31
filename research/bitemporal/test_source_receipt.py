"""Public XML dev fixtures only. Independent locator read-back and mutations."""

import json
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

import lineage
import pytest
import replay
from certificate import verify
from model import Log
from public_boundaries import transition
from reference import batch
from replay import export
from source_audit import archive, audit, cases
from source_receipt import issue, verify_receipt


@pytest.fixture(scope="module")
def documents():
    return archive()


def test_frozen_replay(documents):
    path = Path(__file__).parent / "results" / "20261227-xml.jsonl"
    with path.open() as f:
        for case, saved in zip(cases(), map(json.loads, f), strict=True):
            assert audit(*case, documents) == saved


def test_read_every_span_from_archived_xml(documents):
    observed = set()
    for _, log, panel in cases():
        for k in range(log.head + 1):
            for q in panel:
                proof = batch(log, q, k)
                wire = export(proof)
                receipt = issue(wire, log, q, k, documents)
                if not proof.steps:
                    assert receipt is None
                    assert not verify_receipt("", wire, log, q, k, documents)
                    continue
                data = json.loads(receipt)
                assert data["proof_sha256"] == sha256(wire.encode()).hexdigest()
                for entry in data["sources"]:
                    raw = documents[entry["xml"]]
                    assert entry["xml_sha256"] == sha256(raw).hexdigest()
                    observed.add((entry["xml"], entry["version"]))
                    elements = {
                        n.get("id"): n
                        for n in ElementTree.fromstring(raw).iter()
                        if n.get("id")
                    }
                    lines = []
                    for span in entry["spans"]:
                        texts = list(elements[span["id"]].iterfind(".//{*}Text"))
                        lines.append("".join(texts[span["text"] - 1].itertext()))
                    text = "\n".join(lines)
                    assert (
                        sha256(text.encode()).hexdigest() == entry["projection_sha256"]
                    )
                    for span, line in zip(entry["spans"], lines, strict=True):
                        assert text[span["start"] : span["end"]] == line
                    for i in entry["steps"]:
                        rule = proof.steps[i].rule
                        assert (rule.evidence.document_id, rule.version, rule.text) == (
                            entry["document_id"],
                            entry["version"],
                            text,
                        )
    assert len(observed) == 9
    assert {url for url, _ in observed} == set(documents)


def test_old_receipt_ignores_future_source_but_not_future_cutoff(documents):
    log, q = lineage.pilot(), lineage.panel()[3]
    prior = {lineage.OLD.url: documents[lineage.OLD.url]}
    wire = export(batch(log, q, 1))
    receipt = issue(wire, log, q, 1, prior)
    assert verify_receipt(receipt, wire, log, q, 1, documents)
    assert not verify_receipt(receipt, wire, log, q, 2, documents)
    later = export(batch(log, q, 2))
    assert not verify_receipt(receipt, later, log, q, 2, documents)
    assert not verify_receipt(receipt, later, log, q, 2, prior)


def test_cross_reference_requires_admission_not_just_file_access(documents):
    log, q = lineage.pilot(), lineage.panel()[7]
    later = replace(log.events[0], recorded=3)
    delayed = Log((*log.events[1:], later))
    wire = export(batch(delayed, q, 2))
    assert verify(wire, delayed, q, 2)
    with pytest.raises(ValueError, match="not admitted"):
        issue(wire, delayed, q, 2, documents)
    current = export(batch(delayed, q, 3))
    receipt = issue(current, delayed, q, 3, documents)
    assert not verify_receipt(
        receipt, current, delayed, q, 3, {lineage.NEW.url: documents[lineage.NEW.url]}
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "links",
        "version",
        "locator",
        "hash",
        "offset",
        "steps",
        "omit",
        "order",
        "proof",
    ],
)
def test_cross_file_receipt_mutations(documents, mutation):
    log, q = lineage.pilot(), lineage.panel()[4]
    wire = export(batch(log, q, 2))
    receipt = issue(wire, log, q, 2, documents)
    data = json.loads(receipt)
    old, new = data["sources"]
    assert [link["footnote"] for link in new["links"]] == ["f00003", "f00005"]
    assert all(link["target_sha256"] == old["xml_sha256"] for link in new["links"])
    if mutation == "links":
        new["links"].pop()
    elif mutation == "version":
        new["version"] = "made"
    elif mutation == "locator":
        old["spans"][0]["id"] = "article-5"
    elif mutation == "hash":
        new["xml_sha256"] = new["projection_sha256"]
    elif mutation == "offset":
        old["spans"][0]["end"] += 1
    elif mutation == "steps":
        new["steps"] = old["steps"]
    elif mutation == "omit":
        data["sources"].pop(0)
    elif mutation == "order":
        data["sources"].reverse()
    else:
        data["proof_sha256"] = "0" * 64
    forged = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert not verify_receipt(forged, wire, log, q, 2, documents)


def test_wrong_full_document_even_when_text_unchanged(documents):
    log = replay.pilot()
    q = replay.question(replay.DATES[0])
    wire = export(batch(log, q, 1))
    receipt = issue(wire, log, q, 1, documents)
    url = json.loads(receipt)["sources"][0]["xml"]
    newer = url.replace("2005-01-01", "2020-01-01")
    for changed in (documents[url] + b"\n", documents[newer], None):
        assert not verify_receipt(receipt, wire, log, q, 1, {url: changed})


def test_wrong_excerpt_or_projection_in_both_log_and_wire(documents):
    log, questions = transition()
    q = questions[2]
    for shortened in (False, True):
        edits = []
        for event in log.events:
            if shortened:
                ev = replace(event.evidence, start=1, quote=event.text[1:])
                edits.append(replace(event, evidence=ev))
            else:
                text = event.text.replace("two years", "six years")
                ev = replace(event.evidence, end=len(text), quote=text)
                edits.append(replace(event, text=text, evidence=ev))
        forged = Log(tuple(edits))
        wire = export(batch(forged, q, 1))
        assert verify(wire, forged, q, 1)
        with pytest.raises(ValueError, match="complete pinned projection"):
            issue(wire, forged, q, 1, documents)


def test_real_source_cannot_certify_a_rule_interpretation(documents):
    log = replay.pilot()
    q = replay.question(replay.DATES[0])
    wrong = Log((replace(log.events[0], effect="support"),))
    assert batch(log, q, 1).status == "oppose"
    assert batch(wrong, q, 1).status == "support"
    wire = export(batch(wrong, q, 1))
    receipt = issue(wire, wrong, q, 1, documents)
    assert verify_receipt(receipt, wire, wrong, q, 1, documents)
    assert not verify_receipt(receipt, wire, log, q, 1, documents)


def test_same_xml_different_projection_is_not_an_alias(documents):
    log, q = lineage.pilot(), lineage.panel()[4]
    forged = Log(
        tuple(replace(e, version="made") if e.recorded == 2 else e for e in log.events)
    )
    wire = export(batch(forged, q, 2))
    assert verify(wire, forged, q, 2)
    with pytest.raises(ValueError, match="complete pinned projection"):
        issue(wire, forged, q, 2, documents)


def test_display_cover_is_not_the_xml_verification_bundle(documents):
    from cost_search import search

    log, q = lineage.pilot(), lineage.panel()[7]
    wire = export(batch(log, q, 2))
    source = (lineage.NEW.url, "made/articles-1-3-4-5")
    selection = search(log, ((q, 2),), (wire,), {source: 1}, max_nodes=16)
    assert selection.sources == (source,) and selection.proven_optimal
    receipt = issue(wire, log, q, 2, documents)
    assert verify_receipt(receipt, wire, log, q, 2, documents)
    # The old instrument isn't a step in this revocation query, but both
    # footnotes in the new instrument resolve to it.
    display_only = {doc: documents[doc] for doc, _ in selection.sources}
    assert not verify_receipt(receipt, wire, log, q, 2, display_only)
