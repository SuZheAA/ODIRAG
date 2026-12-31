"""Trusted closed knowledge intervals, independent of receipt compression."""


def validate(ledger, grants):
    if type(grants) is not tuple or not grants:
        raise ValueError("expected nonempty grants")
    last = -1
    head = ledger.head
    for pair in grants:
        if (
            type(pair) is not tuple
            or len(pair) != 2
            or any(type(k) is not int for k in pair)
            or not last < pair[0] <= pair[1] <= head
        ):
            raise ValueError("expected ordered disjoint published intervals")
        last = pair[1]
