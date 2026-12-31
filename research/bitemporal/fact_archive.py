"""Bounded reconstruction of complete fact receipts in a single authorization domain."""

import json
import zlib
from bisect import bisect_right
from dataclasses import dataclass
from hashlib import sha256

from checkpoint_bytes import _dump
from checkpoint_check import Plan, check
from checkpoint_plan import optimize
from fact_receipt import expected, packet


@dataclass(frozen=True)
class Archive:
    frames: tuple[bytes, ...]
    plan: Plan


def _validate(ledger, cuts, compressed):
    head = ledger.head
    if (
        type(compressed) is not bool
        or type(cuts) is not tuple
        or not cuts
        or any(type(k) is not int or not 0 <= k <= head for k in cuts)
        or tuple(sorted(set(cuts))) != cuts
    ):
        raise ValueError("expected one ordered history")


def options(receipts, compressed, *, codec="rows"):
    """Only consume locally produced or independently reconstructed inputs."""

    if codec not in ("rows", "dictionary", "best") or (
        not compressed and codec != "rows"
    ):
        raise ValueError("dictionary coding requires compression")

    def encode(raw):
        return zlib.compress(raw, 6) if compressed else raw

    pairs = []
    previous = None
    prior = {}
    for raw in receipts:
        header = json.loads(raw)
        rows = header.pop()
        full = encode(b"F" + raw)
        if previous is None:
            delta = full
        else:
            # Include the full ordered output shape, even if old boundaries vanish.
            items = [prior.get(_dump(row), row) for row in rows]
            delta = encode(b"D" + _dump([sha256(previous).hexdigest(), header, items]))
            if codec != "rows":
                writer = zlib.compressobj(level=6, zdict=previous[-32768:])
                # Both difference formats bind the same predecessor digest.
                payload = b"Z" + sha256(previous).hexdigest().encode("ascii") + raw
                dictionary = writer.compress(payload) + writer.flush()
                if codec == "dictionary" or len(dictionary) <= len(delta):
                    delta = dictionary
        pairs.append((full, delta))
        previous = raw
        prior = {_dump(row): i for i, row in enumerate(rows)}
    return tuple(pairs)


def _problem(pairs):
    widths = ((1, 1),) * len(pairs)
    # Replacing a costlier delta by a full frame also shortens recovery chains.
    costs = tuple((len(f), min(len(f), len(d))) for f, d in pairs)
    return widths, costs


def choose(pairs, budget, *, sizes=None, byte_limit=None, terminal=None):
    widths, costs = _problem(pairs)
    plan = optimize(
        widths,
        budget,
        costs=costs,
        sizes=sizes,
        byte_limit=byte_limit,
        terminal=terminal,
    )
    full = set(plan.full)
    full.update(i for i, (f, d) in enumerate(pairs) if len(f) <= len(d))
    return Archive(
        tuple(pair[0 if i in full else 1] for i, pair in enumerate(pairs)),
        Plan(tuple(sorted(full)), plan.dual),
    )


def archive(view, cuts, budget, *, documents=None, compressed=False, codec="rows"):
    _validate(view.ledger, cuts, compressed)
    return choose(
        options(
            (packet(view, k, documents=documents) for k in cuts),
            compressed,
            codec=codec,
        ),
        budget,
    )


def _expand(frame, raw, compressed):
    # Called only after immutable byte comparison. Never inflate untrusted data.
    if compressed:
        # Zlib FDICT distinguishes dictionary streams without an outer tag.
        if frame[1] & 0x20:
            if raw is None:
                raise ValueError("missing predecessor")
            decoder = zlib.decompressobj(zdict=raw[-32768:])
            plain = decoder.decompress(frame) + decoder.flush()
            if (
                not decoder.eof
                or decoder.unused_data
                or plain[:65] != b"Z" + sha256(raw).hexdigest().encode("ascii")
            ):
                raise ValueError("dictionary binding mismatch")
            return plain[65:]
        frame = zlib.decompress(frame)
    if frame[:1] == b"F":
        return frame[1:]
    digest, header, items = json.loads(frame[1:])
    if raw is None or frame[:1] != b"D" or digest != sha256(raw).hexdigest():
        raise ValueError("broken predecessor")
    prior = json.loads(raw)[-1]
    return _dump(header + [[prior[j] if type(j) is int else j for j in items]])


def open_verified(
    store, ledger, cuts, budget, *, documents=None, compressed=False, codec="rows"
):
    """Bound replay depth *after* full offline admission against trusted inputs."""
    _validate(ledger, cuts, compressed)
    if (
        type(store) is not Archive
        or type(store.frames) is not tuple
        or len(store.frames) != len(cuts)
        or any(type(b) is not bytes for b in store.frames)
    ):
        raise ValueError("invalid frame stream")
    truths = [expected(ledger, k, documents=documents) for k in cuts]
    trusted = options(truths, compressed, codec=codec)
    widths, costs = _problem(trusted)
    price = check(widths, budget, store.plan, costs=costs)
    if price is None or not store.plan.full or store.plan.full[0] != 0:
        raise ValueError("invalid checkpoint proof")
    full = set(store.plan.full)
    if sum(map(len, store.frames)) != price or any(
        frame != trusted[i][0 if i in full else 1]
        for i, frame in enumerate(store.frames)
    ):
        raise ValueError("incorrect frame or cost")
    raw = None
    for i, frame in enumerate(store.frames):
        raw = _expand(frame, None if i in full else raw, compressed)
        if raw != truths[i]:
            raise ValueError("replay drift")
    indexes = {k: i for i, k in enumerate(cuts)}

    def read(k):
        if type(k) is not int or k not in indexes:
            raise ValueError("cutoff not in authorized stream")
        index = indexes[k]
        checkpoints = store.plan.full
        start = checkpoints[bisect_right(checkpoints, index) - 1]
        raw = None
        for i in range(start, index + 1):
            raw = _expand(store.frames[i], raw, compressed)
        return raw

    return read
