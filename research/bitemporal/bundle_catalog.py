"""Build measured edge costs for two fixed orders of the public replay."""

import json

from bundle_limit_check import catalog
from incremental import Indexed
from reference import batch
from replay import export
from source_audit import archive, cases


def panels():
    for name, log, queries in cases():
        engine = Indexed.replay(queries, log)
        snapshots = {}
        for k in range(log.head + 1):
            for i, q in enumerate(queries):
                p = engine.proof(i, k)
                if p != batch(log, q, k):
                    raise AssertionError((name, i, k))
                snapshots[k, i] = export(p)
        for mode in ("cutoff", "row"):
            order = sorted(snapshots, key=lambda x: x if mode == "cutoff" else x[::-1])
            requests = tuple((queries[i], k) for k, i in order)
            yield name, mode, log, requests, tuple(snapshots[key] for key in order)


def records():
    docs = archive()
    for name, mode, log, requests, wires in panels():
        sizes, digests = catalog(log, requests, wires, docs)
        yield {
            "name": name,
            "order": mode,
            "n": len(requests),
            "edges": [[a, b, c, digests[a, b]] for (a, b), c in sizes.items()],
        }


if __name__ == "__main__":
    for item in records():
        print(json.dumps(item, sort_keys=True), flush=True)
