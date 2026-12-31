"""Share version costs only across explicitly requested cuts of one grant."""

from hashlib import sha256
from itertools import pairwise

from cost_bound import dual_weights
from grant_scope import validate
from rank_check import check_rank, encode
from rank_transfer import transfer
from window_display import Witness, _check, _context, _decide, _panel, _propose


def _group(raws, ledger, grants, cuts, documents):
    validate(ledger, grants)
    if (
        type(cuts) is not tuple
        or not cuts
        or type(raws) is not tuple
        or len(raws) != len(cuts)
        or any(type(k) is not int for k in cuts)
        or any(a >= b for a, b in pairwise(cuts))
    ):
        raise ValueError("expected one receipt per increasing cutoff")
    grant = next((g for g in grants if g[0] <= cuts[0] and cuts[-1] <= g[1]), None)
    if grant is None:
        raise ValueError("cuts must share one grant")
    panels = tuple(
        _panel(raw, ledger, k, documents) for raw, k in zip(raws, cuts, strict=True)
    )
    return grant, panels


def _combine(grant, cuts, raws, panels):
    manifest = encode(
        ["rp5-joint-v1", grant, cuts, [sha256(r).hexdigest() for r in raws]]
    )
    requests = tuple(q for _, qs, _ in panels for q in qs)
    wires = tuple(w for _, _, ws in panels for w in ws)
    return manifest, (panels[0][0], requests, wires)


def propose(
    raws, ledger, grants, cuts, prices, *, max_nodes, audit_nodes=0, documents=None
):
    grant, panels = _group(raws, ledger, grants, cuts, documents)
    return _propose(
        *_combine(grant, cuts, raws, panels), prices, max_nodes, audit_nodes
    )


def decide(raws, ledger, grants, cuts, prices, witness, *, cap, documents=None):
    grant, panels = _group(raws, ledger, grants, cuts, documents)
    return _decide(*_combine(grant, cuts, raws, panels), prices, witness, cap)


def extend(raws, ledger, grants, cuts, prices, prior_prices, prior, *, documents=None):
    """Try adding the last cut. None requests cold search. Invalid inputs raise."""
    grant, panels = _group(raws, ledger, grants, cuts, documents)
    if len(cuts) < 2:
        raise ValueError("expected a prefix and one new cutoff")
    before, old = _combine(grant, cuts[:-1], raws[:-1], panels[:-1])
    after, new = _combine(grant, cuts, raws, panels)
    prior_prices, prices = dict(prior_prices), dict(prices)
    _check(before, old, prior_prices, prior)
    if prior.rank is None:
        return None
    chosen = prior.candidate
    current = (*new, prices, chosen)
    rank = transfer(prior.rank, (*old, prior_prices, chosen), current)
    if rank is None or check_rank(rank, *current) != "optimal":
        return None
    # Reissue even on identical inner wires. Knowledge time and observation
    # provenance are properties of the outer receipts.
    weights = dual_weights(*new, prices)
    return Witness(_context(after, new[2], prices, chosen), chosen, weights, rank)
