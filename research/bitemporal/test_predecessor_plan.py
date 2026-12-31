"""F/W/R controls including full path mutation and shortcut counterexamples."""

from dataclasses import replace
from itertools import product
from random import Random

import pytest

from predecessor_check import verify
from predecessor_plan import solve


def problem():
    return (b"x",) * 3, (("a", "a", "b"), (9, 9, 9), {(0, 1): 1, (0, 2): 8, (1, 2): 1})


def test_optional_dictionary_can_change_minimum():
    raw, table = problem()
    solution = solve(raw, table, 2, 3)
    assert (solution.price, solution.actions) == (11, "FWW")
    assert verify(raw, table, 2, 3, solution)
    assert solve(raw, table, 1, 3).price == 17
    assert solve(raw, table, 2, 2).price == 17
    assert not verify(raw, table, 1, 3, solution)
    assert not verify(raw, table, 2, 2, solution)


def test_missing_unselected_branch_and_false_price_fail():
    raw, table = problem()
    cert = solve(raw, table, 2, 3)
    a, b, c = cert.labels
    bad = (
        replace(cert, labels=(a, tuple(row for row in b if row[0] != 0), c)),
        replace(cert, labels=(a, b + b[:1], c)),
        replace(cert, labels=(((0, 0, 1, 10),), b, c)),
        replace(cert, labels=(a, b, tuple((*row[:3], row[3] + 1) for row in c))),
        replace(cert, labels=(a, b, tuple((*row[:3], 0) for row in c))),
        replace(cert, actions="FRW", price=17),
        replace(cert, actions="FRR", price=9),
        replace(cert, actions="WWW"),
        replace(cert, price=True),
        replace(cert, labels=(a, b, ((0, 0, 1, False),))),
    )
    for obj in bad:
        assert not verify(raw, table, 2, 3, obj)


def test_state_budget_is_a_hard_stop():
    raw, table = problem()
    cert = solve(raw, table, 2, 3)
    count = sum(map(len, cert.labels))
    assert solve(raw, table, 2, 3, max_states=count) == cert
    with pytest.raises(OverflowError):
        solve(raw, table, 2, 3, max_states=count - 1)
    assert not verify(raw, table, 2, 3, cert, max_states=count - 1)
    with pytest.raises(ValueError):
        solve(raw, table, 2, 0)


def test_against_exhaustive_oracle_with_nonmetric_prices():
    pytest.importorskip("zstandard")
    from grant_audit import oracle

    rng = Random(41273)
    for n in range(1, 7):
        for _ in range(12):
            sizes = (rng.randint(1, 4), rng.randint(1, 4))
            kinds = tuple(rng.randrange(2) for _ in range(n))
            raw = tuple(bytes(sizes[k]) for k in kinds)
            table = (
                kinds,
                [rng.randint(1, 15) for _ in raw],
                {(i, j): rng.randint(1, 15) for j in range(n) for i in range(j)},
            )
            m = max(map(len, raw))
            for depth, limit in product((0, 1, 3), (m, m + 1, 3 * m)):
                opt = solve(raw, table, depth, limit)
                assert opt.price == oracle(raw, table, depth, limit)[0]
                assert verify(raw, table, depth, limit, opt)


def test_reissue_never_becomes_predecessor():
    raw = (b"x", b"x", b"x", b"x")
    table = (
        ("a", "a", "a", "b"),
        (8, 8, 8, 8),
        {(i, j): 1 for j in range(4) for i in range(j)},
    )
    cert = solve(raw, table, 1, 2)
    assert cert.actions == "FRRW" and cert.price == 9
    assert verify(raw, table, 1, 2, cert)


def test_reconstruct_fixed_anchor_certificate():
    pytest.importorskip("zstandard")
    from predecessor_review import fixed_price

    raw, table = problem()
    # F, R, W. Last point has price min(9, 8), so no positive dual is needed.
    record = {"restarts": [0], "weights": []}
    assert fixed_price(raw, table, 2, 3, record) == 17
    assert fixed_price(raw, table, 2, 3, dict(record, restarts=[0, 1])) is None
    assert fixed_price(raw, table, 2, 3, dict(record, weights=[[1, 2, 1]])) is None
