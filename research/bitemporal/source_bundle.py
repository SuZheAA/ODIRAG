"""Offline RP-5 transport. Trust the supplied log and requests, never a bundle."""

import json
from collections.abc import Mapping
from hashlib import sha256
from xml.etree.ElementTree import ParseError

from model import Log, Query
from source_receipt import Documents, issue

Requests = tuple[tuple[Query, int], ...]
FORMAT = "odirag-rp5-source-bundle-v1"


def _encode(value) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def pack(
    log: Log, requests: Requests, wires: tuple[str, ...], documents: Documents
) -> bytes:
    """Follow only references in freshly issued receipts, preserving request order."""
    if not requests or len(wires) != len(requests):
        raise ValueError("expected one proof per request")
    xml, entries = {}, []

    def include(url, digest):
        if url not in xml:
            xml[url] = documents[url]
        if sha256(xml[url]).hexdigest() != digest:
            raise ValueError("conflicting document snapshot")

    for (query, cutoff), wire in zip(requests, wires, strict=True):
        receipt = issue(wire, log, query, cutoff, documents)
        entries.append([wire, receipt])
        if receipt is None:
            continue
        for source in json.loads(receipt)["sources"]:
            include(source["xml"], source["xml_sha256"])
            for link in source["links"]:
                include(link["target_xml"], link["target_sha256"])
    return _encode(
        {
            "format": FORMAT,
            "entries": entries,
            "xml": {url: raw.decode("utf-8") for url, raw in xml.items()},
        }
    )


class _Reads(Mapping):
    """Measure the verifier's actual input set independently of receipt metadata."""

    def __init__(self, xml):
        self.xml = xml
        self.used = set()

    def __getitem__(self, key):
        text = self.xml[key]
        if type(text) is not str:
            raise ValueError("expected UTF-8 document")
        self.used.add(key)
        return text.encode()

    def __iter__(self):
        return iter(self.xml)

    def __len__(self):
        return len(self.xml)


def verify_bundle(payload: bytes, log: Log, requests: Requests) -> bool:
    """Check exact canonical bytes, complete proofs, receipts and XML minimality."""
    if not requests or type(payload) is not bytes:
        return False
    try:
        data = json.loads(payload.decode("utf-8"))
        if (
            type(data) is not dict
            or data.keys() != {"format", "entries", "xml"}
            or data["format"] != FORMAT
            or type(data["xml"]) is not dict
            or type(data["entries"]) is not list
            or len(data["entries"]) != len(requests)
            or _encode(data) != payload
        ):
            return False
        documents = _Reads(data["xml"])
        for (query, cutoff), entry in zip(requests, data["entries"], strict=True):
            if type(entry) is not list or len(entry) != 2:
                return False
            wire, receipt = entry
            # None is valid only if issue verifies the proof and finds no steps.
            if issue(wire, log, query, cutoff, documents) != receipt:
                return False
        return documents.used == data["xml"].keys()
    except (ValueError, ParseError, RecursionError):
        return False
