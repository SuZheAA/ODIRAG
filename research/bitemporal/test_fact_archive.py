"""Check untrusted frames, authority and lower bounds separately from the writer."""

from dataclasses import replace
from itertools import product

import pytest
from fact_archive import archive, choose, open_verified
from fact_archive_audit import brute, examples
from fact_receipt import packet


def test_exhaustive_lengths_including_wasteful_deltas():
    for lengths in product(((5, 1), (2, 3), (2, 2)), repeat=5):
        pairs = ((b"x", b"x"),) + tuple((bytes(a), bytes(b)) for a, b in lengths)
        for budget in range(6):
            result = choose(pairs, budget)
            assert sum(map(len, result.frames)) == brute(pairs, budget)


@pytest.mark.parametrize("compressed", [False, True])
def test_checks_before_decoding(compressed):
    _, view, docs = next(examples())
    cuts = tuple(range(7))
    store = archive(view, cuts, 1, documents=docs, compressed=compressed)

    def load(item, ledger=view.ledger, keys=cuts, sources=docs, budget=1):
        return open_verified(
            item, ledger, keys, budget, documents=sources, compressed=compressed
        )

    read = load(store)
    for k in reversed(cuts):
        assert read(k) == packet(view, k, documents=docs)
    for k in (-1, False, 7):
        with pytest.raises(ValueError):
            read(k)
    for frames in (
        store.frames[::-1],
        store.frames[:-1],
        store.frames[:-1] + (b"?",),
        store.frames[:-1]
        + (store.frames[-1][:-1] + bytes([store.frames[-1][-1] ^ 1]),),
    ):
        with pytest.raises(ValueError):
            load(replace(store, frames=frames))
    for keys in ((1, 2, 3), (0, 0, 1), (1, 0), (False, 1), ()):
        with pytest.raises(ValueError):
            load(store, keys=keys)
    with pytest.raises(ValueError):
        load(store, sources={})
    with pytest.raises(ValueError):
        load(store, budget=0)
    with pytest.raises(ValueError):
        load(replace(store, plan=replace(store.plan, dual=())))
    # The same truth values but a different record identity are bound.
    old = view.ledger.facts
    with pytest.raises(ValueError):
        load(
            store,
            ledger=replace(
                view.ledger, facts=old[:-1] + (replace(old[-1], source="other"),)
            ),
        )
    with pytest.raises(ValueError):
        load(
            store,
            ledger=replace(
                view.ledger,
                query=replace(view.ledger.query, scope="other"),
                facts=tuple(replace(f, scope="other") for f in old),
            ),
        )


@pytest.mark.parametrize("codec", ["dictionary", "best"])
def test_verified_dictionary_at_nonconsecutive_cuts(codec):
    _, view, docs = next(examples())
    cuts = (0, 2, 4, 6)
    opts = {"documents": docs, "compressed": True, "codec": codec}
    store = archive(view, cuts, 2, **opts)
    assert len(store.plan.full) < len(cuts)
    read = open_verified(store, view.ledger, cuts, 2, **opts)
    assert [read(k) for k in reversed(cuts)] == [
        packet(view, k, documents=docs) for k in reversed(cuts)
    ]
    with pytest.raises(ValueError):
        read(3)
    with pytest.raises(ValueError):
        open_verified(
            store, view.ledger, cuts, 2, documents=docs, compressed=True, codec="rows"
        )
    with pytest.raises(ValueError):
        archive(view, cuts, 2, codec=codec, documents=docs)
