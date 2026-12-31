"""Detached RP-5 receipts for the pinned public XML projections. No network I/O."""

import json
from collections.abc import Mapping
from hashlib import sha256
from xml.etree import ElementTree

import apprentice_text
import sick_versions
from certificate import verify
from lineage import NEW, OLD, check_lineage
from model import Log, Query
from policy_pilot import PARAGRAPHS, SOURCES, Amendment
from public_boundaries import RETROSPECTIVE, TRANSITION, Provision

VAT = "https://www.legislation.gov.uk/ukpga/1994/23/section/2"
VAT_DIGESTS = {
    "2005-01-01": "dc8e66f9afeec29180d7ca6eb75783916cc179b33be3ad91063c3fdcbf27b69e",
    "2020-01-01": "71237161bd153f95ebfa3638b86ea2fb6d200e05636971c04159a0cd3b857417",
}
PINS = {
    **{(s.url, f"uksi/{s.instrument}/made"): s for s in SOURCES},
    **{(s.url, "made"): s for s in (OLD, TRANSITION, RETROSPECTIVE)},
    (NEW.url, "made/articles-1-3-4-5"): NEW,
}
EDITORIAL = {
    sick_versions.DOC: sick_versions.PINS,
    apprentice_text.DOC: apprentice_text.PINS,
}
Documents = Mapping[str, bytes]


def _read(documents, url):
    raw = documents.get(url)
    if type(raw) is not bytes:
        raise ValueError(f"missing source bytes: {url}")
    return raw


def _project(key, documents):
    """Use only local allowlisted locators and check whole bytes before parsing."""
    doc, version = key
    links = []
    if doc == sick_versions.DOC:
        pin = sick_versions.PINS.get(version)
        if pin is None:
            raise ValueError("unregistered historical version")
        url = pin.url
        raw = _read(documents, url)
        passages = ((sick_versions.LOCATOR, (pin.project(raw),)),)
        mode = "P4/P4para/Text; exclude Repeal; normalize spaces; extract guidance"
    elif doc == apprentice_text.DOC:
        pin = apprentice_text.PINS.get(version)
        if pin is None:
            raise ValueError("unregistered apprentice version")
        url = pin.url
        raw = _read(documents, url)
        pin.check_source(raw)
        passages = apprentice_text.PASSAGES
        mode = "descendant::Text"
    elif doc == VAT and version in VAT_DIGESTS:
        url = f"{VAT}/{version}/data.xml"
        raw = _read(documents, url)
        if sha256(raw).hexdigest() != VAT_DIGESTS[version]:
            raise ValueError("VAT source changed")
        nodes = ElementTree.fromstring(raw).findall(
            ".//{*}P2[@id='section-2-1']/{*}P2para/{*}Text"
        )
        if not nodes:
            raise ValueError("missing VAT paragraph")
        passages = (("section-2-1", ("".join(nodes[0].itertext()),)),)
        mode = "P2/P2para/Text[1]"
    else:
        pin = PINS.get(key)
        if pin is None:
            raise ValueError("unregistered document or projection")
        url = pin.url
        raw = _read(documents, url)
        if pin is NEW:
            for article, footnote, uri in check_lineage(_read(documents, OLD.url), raw):
                links.append(
                    {
                        "from": article,
                        "footnote": footnote,
                        "uri": uri,
                        "target_xml": OLD.url,
                        "target_version": "made",
                        "target_sha256": OLD.digest,
                    }
                )
        else:
            pin.check_source(raw)
        if isinstance(pin, Amendment):
            passages = tuple(
                (loc, (line,)) for loc, line in zip(PARAGRAPHS, pin.lines, strict=True)
            )
            mode = "P2/P2para/Text"
        elif isinstance(pin, Provision):
            passages = pin.passages
            mode = "descendant::Text"
        else:
            raise ValueError("unknown projection")

    parts, spans = [], []
    start = 0
    for locator, lines in passages:
        for i, line in enumerate(lines, 1):
            end = start + len(line)
            spans.append({"id": locator, "text": i, "start": start, "end": end})
            parts.append(line)
            start = end + 1
    text = "\n".join(parts)
    return text, {
        "document_id": doc,
        "version": version,
        "xml": url,
        "xml_sha256": sha256(raw).hexdigest(),
        "projection_sha256": sha256(text.encode()).hexdigest(),
        "selector": mode,
        "spans": spans,
        "links": links,
    }


def issue(
    wire: str, log: Log, query: Query, cutoff: int, documents: Documents
) -> str | None:
    """Return None for a valid empty proof. Reject unsupported or incomplete sources."""
    if not verify(wire, log, query, cutoff):
        raise ValueError("unverified proof")
    # Only parse a byte-for-byte match to independently reconstructed canonical JSON.
    steps = json.loads(wire)["steps"]
    if not steps:
        return None
    bindings = {}
    for index, step in enumerate(steps):
        rule = step["rule"]
        evidence = rule["evidence"]
        key = (evidence["document_id"], rule["version"])
        if key not in bindings:
            if PINS.get(key) is NEW and not any(
                event.recorded <= cutoff
                and event.evidence.document_id == OLD.url
                and event.version == "made"
                and event.text == OLD.text
                for event in log.events
            ):
                raise ValueError("cross-reference not admitted by this cutoff")
            text, binding = _project(key, documents)
            binding["steps"] = []
            bindings[key] = text, binding
        text, binding = bindings[key]
        if (
            rule["text"] != text
            or evidence["start"] != 0
            or evidence["end"] != len(text)
            or evidence["quote"] != text
        ):
            raise ValueError("expected the complete pinned projection")
        if key[0] in EDITORIAL:
            # Only designated snapshot projections require the exact XML
            # window. An authentic excerpt can survive a change of version.
            pin = EDITORIAL[key[0]][key[1]]
            if (rule["start"], rule["end"]) != (str(pin.start), str(pin.stop)):
                raise ValueError("rule differs from XML date window")
        binding["steps"].append(index)
    receipt = {
        "format": "odirag-rp5-xml-v1",
        "proof_sha256": sha256(wire.encode()).hexdigest(),
        "sources": [bindings[key][1] for key in sorted(bindings)],
    }
    return json.dumps(
        receipt, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )


def verify_receipt(
    receipt: str, wire: str, log: Log, query: Query, cutoff: int, documents: Documents
) -> bool:
    """No URLs, digests, lookup keys or code paths are taken from the receipt."""
    if type(receipt) is not str:
        return False
    try:
        return issue(wire, log, query, cutoff, documents) == receipt
    except (ValueError, ElementTree.ParseError):
        return False
