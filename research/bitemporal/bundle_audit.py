"""Compare complete, direct and display-only XML sets for frozen public inputs."""

import json
from hashlib import sha256

from cost_search import search
from incremental import Indexed
from reference import batch
from replay import export
from source_audit import archive, cases
from source_bundle import pack, verify_bundle


def audit(log, requests, wires, documents):
    payload = pack(log, requests, wires, documents)
    if not verify_bundle(payload, log, requests):
        raise AssertionError("invalid full bundle")
    data = json.loads(payload)
    files = data["xml"]

    def accepts(urls):
        reduced = dict(data, xml={url: files[url] for url in urls})
        encoded = json.dumps(
            reduced, ensure_ascii=False, sort_keys=True, separators=(",", ":")
        ).encode()
        return verify_bundle(encoded, log, requests)

    for url in files:
        if accepts(files.keys() - {url}):
            raise AssertionError(("redundant source", url))
    mapping = {}
    for _, receipt in data["entries"]:
        if receipt is None:
            continue
        for item in json.loads(receipt)["sources"]:
            mapping[item["document_id"], item["version"]] = item["xml"]
    chosen = search(log, requests, wires, dict.fromkeys(mapping, 1), max_nodes=4096)
    if not chosen.proven_optimal:
        raise AssertionError("display budget exhausted")
    direct = set(mapping.values())
    display = {mapping[key] for key in chosen.sources}
    return {
        "sha256": sha256(payload).hexdigest(),
        "bytes": len(payload),
        "xml_bytes": sum(len(documents[url]) for url in files),
        "files": len(files),
        "direct_ok": accepts(direct),
        "display_ok": accepts(display),
        "indirect": sorted(files.keys() - direct),
    }


def records():
    documents = archive()
    for name, log, panel in cases():
        engine = Indexed.replay(panel, log)
        requests, wires = [], []
        for k in range(log.head + 1):
            for i, q in enumerate(panel):
                wire = export(engine.proof(i, k))
                if wire != export(batch(log, q, k)):
                    raise AssertionError((name, k, i))
                requests.append((q, k))
                wires.append(wire)
                yield {
                    "case": name,
                    "cutoff": k,
                    "row": i,
                    **audit(log, ((q, k),), (wire,), documents),
                }
        yield {
            "case": name,
            "panel": len(requests),
            **audit(log, tuple(requests), tuple(wires), documents),
        }


if __name__ == "__main__":
    for record in records():
        print(json.dumps(record, sort_keys=True))
