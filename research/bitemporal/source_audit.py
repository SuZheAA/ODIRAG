"""Offline replay of public XML receipts. No private data or retrieval services."""

import gzip
import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import lineage
import policy_pilot
import replay
from incremental import Indexed
from public_boundaries import retrospective, transition
from reference import batch
from replay import export
from source_receipt import PINS, VAT, VAT_DIGESTS, issue, verify_receipt

ROOT = Path(__file__).parent / "sources"


def archive():
    paths = {pin.url: pin.instrument.replace("/", "-") for pin in PINS.values()}
    for version in VAT_DIGESTS:
        paths[f"{VAT}/{version}/data.xml"] = f"vat-{version[:4]}"
    documents = {}
    for url, name in paths.items():
        with gzip.open(ROOT / f"{name}.xml.gz", "rb") as f:
            raw = f.read(64 * 1024 + 1)
            if len(raw) > 64 * 1024:
                raise ValueError(f"oversized fixture: {name}")
            documents[url] = raw
    return documents


def cases():
    yield "vat", replay.pilot(), tuple(map(replay.question, replay.DATES))
    yield "wages", policy_pilot.pilot(), policy_pilot.queries()
    yield "transition", *transition()
    yield "retrospective", *retrospective()
    yield "lineage", lineage.pilot(), lineage.panel()


def audit(name, log, panel, documents):
    runs = [Indexed.replay(panel, log, fanout_limit=n) for n in (256, 0)]
    counts = Counter({"empty": 0, "bound": 0, "sources": 0, "links": 0, "steps": 0})
    fingerprints = []
    for k in range(log.head + 1):
        for i, q in enumerate(panel):
            proof = batch(log, q, k)
            wire = export(proof)
            if any(export(run.proof(i, k)) != wire for run in runs):
                raise AssertionError(("history", name, k, i))
            receipt = issue(wire, log, q, k, documents)
            if not proof.steps:
                if receipt is not None:
                    raise AssertionError(("false attribution", name, k, i))
                counts["empty"] += 1
            else:
                if not verify_receipt(receipt, wire, log, q, k, documents):
                    raise AssertionError(("binding", name, k, i))
                entries = json.loads(receipt)["sources"]
                if sorted(j for entry in entries for j in entry["steps"]) != list(
                    range(len(proof.steps))
                ):
                    raise AssertionError(("step coverage", name, k, i))
                counts["bound"] += 1
                counts["sources"] += len(entries)
                counts["links"] += sum(len(entry["links"]) for entry in entries)
                counts["steps"] += len(proof.steps)
            fingerprints.append(
                [
                    k,
                    i,
                    sha256(wire.encode()).hexdigest(),
                    sha256(receipt.encode()).hexdigest() if receipt else None,
                ]
            )
    return {"case": name, "counts": dict(counts), "snapshots": fingerprints}


if __name__ == "__main__":
    documents = archive()
    for case in cases():
        print(json.dumps(audit(*case, documents), sort_keys=True))
