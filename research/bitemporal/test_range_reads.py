from dataclasses import replace

import pytest
from proof_ranges import RegisteredRanges
from range_audit import PANEL, STOP
from range_reads import workload
from read_report import load, table
from reference import batch


def test_point_binds_full_panel_once_but_never_reuses_cutoff():
    q = PANEL[0]
    points = [PANEL[-1], q, q]
    view = RegisteredRanges(q, STOP, points, split_limit=0)
    points.clear()
    for group in workload(41701)[0][:4]:
        assert view.update(*group).rebuilt
    for k in range(5):
        for i, query in enumerate((PANEL[-1], q, q)):
            p = view.point(i, k)
            assert p == batch(view.log, query, k)
            assert p.query is query
    for i in (-1, True, 3, 0.0):
        with pytest.raises(IndexError):
            view.point(i)
    for k in (-1, False, 5):
        with pytest.raises(ValueError):
            view.point(0, k)


def test_registration_rejects_unrelated_queries():
    q = PANEL[0]
    for bad in (
        None,
        replace(q, valid=STOP),
        replace(q, scope="another"),
        replace(q, complete=False),
        replace(q, region="B"),
        replace(q, facts=()),
        replace(q, claim="different"),
    ):
        with pytest.raises(ValueError):
            RegisteredRanges(q, STOP, (q, bad))


def test_recorded_read_grid():
    from pathlib import Path

    text = Path(__file__).with_name("RANGE_READS.md").read_text()
    assert "\n".join(table(load())) in text
