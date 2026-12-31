"""Optional RP-6 byte controls. No changes to the v0 receipt or default archive."""

from bisect import bisect_right
from hashlib import sha256

import zstandard as zstd

from checkpoint_check import check
from fact_archive import Archive, _expand, _problem, options

LEVEL = 6
# The first difference in a tie wins. Keep a dictionary on ties with row deltas.
MODES = {
    "rows": (b"D",),
    "tail": (b"T",),
    "whole": (b"W",),
    "dicts": (b"T", b"W"),
    "joint": (b"T", b"W", b"D"),
}


def _dictionary(raw, tag):
    source = raw[-32768:] if tag == b"T" else raw
    return zstd.ZstdCompressionDict(source, dict_type=zstd.DICT_TYPE_RAWCONTENT)


def _compress(data, dictionary=None):
    return zstd.ZstdCompressor(level=LEVEL, dict_data=dictionary).compress(data)


def candidates(receipts):
    """Use the same typed full frames and explicit one-byte selectors for all arms."""
    receipts = tuple(receipts)
    if not receipts:
        raise ValueError("empty history")
    out = {m: [] for m in MODES}
    previous = None
    for raw, (plain, row) in zip(receipts, options(receipts, False), strict=True):
        full = b"F" + _compress(plain[1:])
        if previous is None:
            for pairs in out.values():
                pairs.append((full, full))
        else:
            variants = {b"D": b"D" + _compress(row[1:])}
            bound = sha256(previous).hexdigest().encode("ascii") + raw
            for tag in (b"T", b"W"):
                variants[tag] = tag + _compress(bound, _dictionary(previous, tag))
            for mode, tags in MODES.items():
                delta = min((variants[t] for t in tags), key=len)
                out[mode].append((full, delta))
        previous = raw
    return {m: tuple(p) for m, p in out.items()}


def _restore(frame, previous):
    """Internal decoder for exact, admitted local bytes only."""
    tag = frame[:1]
    if tag == b"F":
        return zstd.ZstdDecompressor().decompress(frame[1:])
    if previous is None:
        raise ValueError("missing predecessor")
    if tag == b"D":
        plain = zstd.ZstdDecompressor().decompress(frame[1:])
        return _expand(tag + plain, previous, False)
    if tag not in (b"T", b"W"):
        raise ValueError("unknown frame type")
    decoder = zstd.ZstdDecompressor(dict_data=_dictionary(previous, tag))
    body = decoder.decompress(frame[1:])
    if body[:64] != sha256(previous).hexdigest().encode("ascii"):
        raise ValueError("incorrect predecessor")
    return body[64:]


def admit(store, budget, trusted, truths, *, byte_limit=None, terminal=None):
    """Experiment only. Supply verifier-side candidates rebuilt from trusted truths."""
    n = len(truths)
    if (
        type(store) is not Archive
        or type(store.frames) is not tuple
        or not n
        or len(store.frames) != n
        or len(trusted) != n
        or any(type(f) is not bytes for f in store.frames)
    ):
        raise ValueError("invalid frame stream")
    widths, costs = _problem(trusted)
    sizes = tuple(map(len, truths)) if byte_limit is not None else None
    price = check(
        widths,
        budget,
        store.plan,
        costs=costs,
        sizes=sizes,
        byte_limit=byte_limit,
        terminal=terminal,
    )
    if price is None or not store.plan.full or store.plan.full[0] != 0:
        raise ValueError("invalid placement")
    full = set(store.plan.full)
    if sum(map(len, store.frames)) != price or any(
        f != trusted[i][0 if i in full else 1] for i, f in enumerate(store.frames)
    ):
        raise ValueError("frame or price mismatch")
    raw = None
    for i, f in enumerate(store.frames):
        raw = _restore(f, None if i in full else raw)
        if raw != truths[i]:
            raise ValueError("replay mismatch")

    def read(index):
        if type(index) is not int or not 0 <= index < n:
            raise ValueError("outside admitted history")
        keys = store.plan.full
        start = keys[bisect_right(keys, index) - 1]
        previous = None
        for j in range(start, index + 1):
            previous = _restore(store.frames[j], previous)
        return previous

    return read
