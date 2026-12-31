"""Optional experiment, independent of the runtime and the default demo."""

from dataclasses import replace

import pytest

from fact_archive import choose
from fact_archive_audit import brute
from fact_patches import Patched
from fact_receipt import expected, packet
from test_fact_calendar import DAY, D, Q, event, fact

pytest.importorskip("zstandard")
import zstd_history as experiment


def history(source="first"):
    view = Patched(Q, DAY + 4 * D)
    view.update(event(unless=("exception",)), fact(1, False, source=source))
    first = packet(view, 1)
    view.update(fact(3, False, 1, 2, source="same value, new source"))
    view.update(fact(5, True, 1, 3), event("veto", 5, "oppose"))
    view.update(fact(6, None, 0, 4))
    cuts = (1, 2, 3, 5, 6)
    assert packet(view, 1) == first
    return tuple(expected(view.ledger, k) for k in cuts)


@pytest.mark.parametrize("mode", experiment.MODES)
def test_boundaries_and_forced_deltas(mode):
    truth = history()
    pairs = experiment.candidates(truth)[mode]
    # Exercise even deltas the planner would discard.
    for i, (full, delta) in enumerate(pairs):
        assert experiment._restore(full, None) == truth[i]
        if i:
            assert experiment._restore(delta, truth[i - 1]) == truth[i]
            with pytest.raises(ValueError):
                experiment._restore(delta, None)
    for budget in range(len(pairs)):
        store = choose(pairs, budget)
        assert sum(map(len, store.frames)) == brute(pairs, budget)
        read = experiment.admit(store, budget, pairs, truth)
        for j in (4, 0, 2, 3, 1, 0):
            assert read(j) == truth[j]
        for j in (-1, True, len(pairs)):
            with pytest.raises(ValueError):
                read(j)


def test_reject_before_decode(monkeypatch):
    truth = history()
    pairs = experiment.candidates(truth)["joint"]
    store = choose(pairs, 2)
    assert len(store.plan.full) < len(truth)
    altered = experiment.candidates(history("alternate source"))["joint"]

    def forbidden(*args):
        pytest.fail("decoded before admission")

    monkeypatch.setattr(experiment, "_restore", forbidden)
    start = store.frames[0]
    for frames in (
        store.frames[:-1],
        store.frames[::-1],
        (start[:-1] + bytes([start[-1] ^ 1]),) + store.frames[1:],
        (bytearray(start),) + store.frames[1:],
    ):
        with pytest.raises(ValueError):
            experiment.admit(replace(store, frames=frames), 2, pairs, truth)
    with pytest.raises(ValueError):
        experiment.admit(store, 0, pairs, truth)
    with pytest.raises(ValueError):
        experiment.admit(store, 2, altered, truth)
    with pytest.raises(ValueError):
        experiment.admit(store, 2, pairs, truth[:-1])


def test_identical_suffix_still_binds_whole_predecessor():
    previous = b"x" + b"a" * 32768
    other = b"y" + previous[1:]
    bound = experiment.sha256(previous).hexdigest().encode("ascii") + b"content"
    frame = b"T" + experiment._compress(bound, experiment._dictionary(previous, b"T"))
    assert experiment._restore(frame, previous) == b"content"
    with pytest.raises(ValueError, match="incorrect predecessor"):
        experiment._restore(frame, other)
