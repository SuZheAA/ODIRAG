"""Public s.108(1) substitution chain, simulated knowledge and termination dates.

Contains public sector information licensed under the Open Government Licence
v3.0. See LINEAGE.md for scope, cross-references and limitations.
"""

from dataclasses import replace
from datetime import date, timedelta
from xml.etree import ElementTree

from model import Log, Query
from public_boundaries import TRANSITION, Provision

CLAIM = "two-orders/s108-1/substitution-is-two-years"
REVOKES = "article-5-revocation-in-scope"
BEFORE = "continuous-employment-began-before-2012-04-06"
OLD = Provision(
    "1999/1436",
    date(1999, 5, 23),
    date(1999, 6, 1),
    date(1999, 6, 1),
    CLAIM,
    "faa0cfe42861ba320d91c97aa3c49f80d6814a5f645156bf800ca4490431388f",
    (
        (
            "article-1",
            (
                "This Order may be cited as the Unfair Dismissal and Statement of Reasons for Dismissal (Variation of Qualifying Period) Order 1999 and shall come into force on 1st June 1999.",
                "In this Order, “the 1996 Act” means the Employment Rights Act 1996.",
            ),
        ),
        (
            "article-3",
            (
                "Section 108(1) of the 1996 Act is varied so that for the reference to “two years” there is substituted a reference to “one year”.",
            ),
        ),
        (
            "article-5",
            (
                "The provisions of articles 2 and 3 of this Order shall have effect in all cases where the effective date of termination falls on or after 1st June 1999.",
            ),
        ),
    ),
)
NEW = replace(
    TRANSITION,
    claim=CLAIM,
    passages=(
        *TRANSITION.passages,
        (
            "article-5",
            (
                "The Unfair Dismissal and Statement of Reasons for Dismissal (Variation of Qualifying Period) Order 1999 is revoked.",
            ),
        ),
    ),
)


def check_lineage(old: bytes, new: bytes):
    """Verify pinned texts and resolve both footnote links to the old instrument."""
    OLD.check_source(old)
    NEW.check_source(new)
    root = ElementTree.fromstring(new)
    links = []
    for article in ("article-3", "article-5"):
        refs = root.findall(f".//*[@id='{article}']//{{*}}FootnoteRef")
        if len(refs) != 1:
            raise ValueError("ambiguous cross-reference")
        key = refs[0].attrib["Ref"]
        nodes = root.findall(f".//{{*}}Footnote[@id='{key}']//{{*}}Citation")
        if [n.get("URI") for n in nodes] != [
            f"http://www.legislation.gov.uk/id/uksi/{OLD.instrument}"
        ]:
            raise ValueError("wrong cross-reference")
        links.append((article, key, nodes[0].attrib["URI"]))
    return tuple(links)


def pilot():
    # Retain the old candidate as adverse evidence. The newer, higher-priority
    # instruction is conditional. Do not encode a universal withdrawal.
    old = replace(OLD.rule("3", "oppose"), end=NEW.commenced + timedelta(days=1))
    new = replace(NEW.rule("3", "support", unless=(BEFORE,)), priority=1)
    scoped = replace(NEW, claim=REVOKES)
    revoke = scoped.rule("5", "support", unless=(BEFORE,))
    excluded = scoped.rule("4", "oppose", requires=(BEFORE,))
    # A different excerpt from the earlier three-article transition fixture.
    return (
        Log()
        .append(old)
        .append(
            *(
                replace(e, recorded=2, version="made/articles-1-3-4-5")
                for e in (new, revoke, excluded)
            )
        )
    )


def panel():
    def question(claim, day, start=None):
        facts = () if start is None else ((BEFORE, start < NEW.commenced),)
        return Query("UK", claim, day, facts, "1999/1436+2012/989/made", True)

    return (
        question(CLAIM, date(1999, 5, 31)),
        question(CLAIM, date(1999, 6, 1)),
        question(CLAIM, date(2012, 4, 5)),
        *(
            question(claim, NEW.commenced, start)
            for claim in (CLAIM, REVOKES)
            for start in (date(2012, 4, 5), date(2012, 4, 6), None)
        ),
    )
