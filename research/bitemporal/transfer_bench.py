"""Paired warm/cold cost controls, raw nanoseconds, one CPU, no external I/O."""

import gc
import json
import platform
import tracemalloc
from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter_ns, thread_time_ns

from cost_search import search
from rank_check import binding, check_rank, encode
from rank_proof import certify
from rank_transfer import Snapshot, prepare, reuse, transfer
from source_audit import cases
from test_cost_search import panel
from transfer_audit import stream

LIMIT = 4096
METHODS = ("cold", "rebind", "transfer", "prepared")
ROUNDS = 12


@dataclass(frozen=True)
class Trial:
    name: str
    prior: Snapshot
    payload: bytes
    current: Snapshot
    expected: str


def trials():
    for k in (2, 4, 6, 7, 8, 12):
        prior, bridge, changed = stream(k, 4096)
        initial = certify(*prior, max_nodes=LIMIT, decompose=True).payload
        next_packet = transfer(initial, prior, bridge)
        yield Trial(f"bridge-{k}", prior, initial, bridge, "optimal")
        yield Trial(f"cheaper-{k}", bridge, next_packet, changed, "better")
    for name, log, queries in cases():
        req = tuple((q, k) for k in range(log.head + 1) for q in queries)
        prices = {(e.evidence.document_id, e.version): 1 for e in log.events}
        data = panel(log, req)
        best = search(*data, prices, max_nodes=LIMIT)
        if not best.proven_optimal:
            raise AssertionError(name)
        prior = (*data, prices, best.sources)
        current = (*panel(log, req[::-1] + req), prices, best.sources)
        initial = certify(*prior, max_nodes=LIMIT, decompose=True).payload
        yield Trial(f"public-{name}", prior, initial, current, "optimal")


def resolve(method, t, cache):
    """Return status, complete checked packet and cold search nodes."""
    current = t.current
    if method == "rebind":
        trial = encode([binding(*current[2:]), *json.loads(t.payload)[1:]])
        if check_rank(trial, *current) == "optimal":
            return "optimal", trial, 0
    elif method == "transfer":
        trial = transfer(t.payload, t.prior, current)
        if trial is not None and check_rank(trial, *current) == "optimal":
            return "optimal", trial, 0
    elif method == "prepared":
        trial = reuse(cache, current)
        if trial is not None:
            return "optimal", trial, 0
    elif method != "cold":
        raise ValueError(method)
    result = certify(*current, max_nodes=LIMIT, decompose=True)
    if result.payload is None:
        if result.nodes != LIMIT:
            raise AssertionError("incomplete search")
        return "open", None, result.nodes
    status = check_rank(result.payload, *current)
    if status is None:
        raise AssertionError("unverified cold witness")
    return status, result.payload, result.nodes


def _time(fn, *args):
    start = perf_counter_ns()
    cpu = thread_time_ns()
    result = fn(*args)
    return result, [perf_counter_ns() - start, thread_time_ns() - cpu]


def _space(fn, *args):
    gc.collect()
    tracemalloc.start()
    try:
        result = fn(*args)
        live, peak = tracemalloc.get_traced_memory()
        return result, [live, peak]
    finally:
        tracemalloc.stop()


def measure(t):
    cache = prepare(t.payload, t.prior)
    if cache is None:
        raise AssertionError(("invalid prior", t.name))
    reference = {method: resolve(method, t, cache) for method in METHODS}
    meta = {}
    for method, (status, packet, nodes) in reference.items():
        if status != "open" and (
            status != t.expected or check_rank(packet, *t.current) != status
        ):
            raise AssertionError((t.name, method, status))
        meta[method] = {
            "status": status,
            "bytes": len(packet or b""),
            "nodes": nodes,
            "digest": sha256(packet).hexdigest() if packet else None,
        }
    if reference["transfer"] != reference["prepared"]:
        raise AssertionError("cache drift")
    rounds = []
    for i in range(ROUNDS):
        shift = i % len(METHODS)
        sample = {}
        for method in METHODS[shift:] + METHODS[:shift]:
            if method == "prepared":
                cache, sample["setup"] = _time(prepare, t.payload, t.prior)
            result, sample[method] = _time(resolve, method, t, cache)
            if result != reference[method]:
                raise AssertionError("unstable outcome")
        rounds.append(sample)
    cache, space = _space(prepare, t.payload, t.prior)
    for method in METHODS:
        result, memory = _space(resolve, method, t, cache)
        if result != reference[method]:
            raise AssertionError("memory run mismatch")
        meta[method]["memory"] = memory
    return {
        "name": t.name,
        "expected": t.expected,
        "requests": len(t.current[1]),
        "prior_bytes": len(t.payload),
        "prior_sha256": sha256(t.payload).hexdigest(),
        "current_binding": binding(*t.current[2:]),
        "setup_memory": space,
        "results": meta,
        "rounds": rounds,
    }


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "budget": LIMIT,
                "order": METHODS,
                "rounds": ROUNDS,
            }
        ),
        flush=True,
    )
    for case in trials():
        print(json.dumps(measure(case), separators=(",", ":")), flush=True)
