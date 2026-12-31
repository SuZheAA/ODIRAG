"""Public UK provisions, simulated knowledge cuts and AI-coded dev questions.

Contains public sector information licensed under the Open Government Licence
v3.0. The dates describe the cited provisions, not an eligibility determination.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from xml.etree import ElementTree

from app.policy_intelligence.models import Evidence
from model import Event, Log, Query


@dataclass(frozen=True)
class Provision:
    instrument: str
    made: date
    commenced: date
    valid: date
    claim: str
    digest: str
    passages: tuple[tuple[str, tuple[str, ...]], ...]

    @property
    def url(self):
        return f"https://www.legislation.gov.uk/uksi/{self.instrument}/made/data.xml"

    @property
    def text(self):
        return "\n".join(line for _, lines in self.passages for line in lines)

    def check_source(self, raw: bytes):
        if sha256(raw).hexdigest() != self.digest:
            raise ValueError(f"source changed: {self.url}")
        root = ElementTree.fromstring(raw)
        made = root.findall(".//{*}Made")
        if len(made) != 1 or made[0].get("Date") != self.made.isoformat():
            raise ValueError("instrument date mismatch")
        for locator, lines in self.passages:
            nodes = root.findall(f".//*[@id='{locator}']")
            if (
                len(nodes) != 1
                or tuple("".join(t.itertext()) for t in nodes[0].findall(".//{*}Text"))
                != lines
            ):
                raise ValueError(f"provision mismatch: {self.url}#{locator}")

    def question(self, day, facts=()):
        return Query(
            "UK", self.claim, day, facts, self.instrument + "/made/extract", True
        )

    def rule(self, article, effect, *, requires=(), unless=()):
        return Event(
            (self.instrument, article, self.claim),
            "UK",
            self.claim,
            1,
            self.valid,
            self.commenced + timedelta(days=1),
            effect,
            0,
            "made",
            self.text,
            Evidence(self.url, 0, len(self.text), self.text),
            requires,
            unless,
        )


TRANSITION = Provision(
    "2012/989",
    date(2012, 3, 30),
    date(2012, 4, 6),
    date(2012, 4, 6),
    "article-3-two-year-substitution-within-article-4-scope",
    "0d64b1c0da9d47789e1a34bee090d43e2d7bcbe0610d1399f54784e0d7fb445e",
    (
        (
            "article-1",
            (
                "This Order may be cited as the Unfair Dismissal and Statement of Reasons for Dismissal (Variation of Qualifying Period) Order 2012 and comes into force on 6th April 2012.",
            ),
        ),
        (
            "article-3",
            (
                "In subsections (1) and (2) of section 108 of the Employment Rights Act 1996 for “one year” substitute “two years”.",
            ),
        ),
        (
            "article-4",
            (
                "Articles 2, 3 and 5 do not have effect in any case where the period of continuous employment begins before 6th April 2012.",
            ),
        ),
    ),
)
RETROSPECTIVE = Provision(
    "2020/374",
    date(2020, 3, 27),
    date(2020, 3, 28),
    date(2020, 3, 13),
    "regulation-2-1-disapplies-section-155-1-on-day",
    "8359892fe0836c9a29ee039ea87c020e16aa6dff6da4a754bbda07673e3841bd",
    (
        (
            "regulation-1",
            (
                "These Regulations may be cited as the Statutory Sick Pay (Coronavirus) (Suspension of Waiting Days and General Amendment) Regulations 2020 and come into force on 28th March 2020.",
            ),
        ),
        (
            "regulation-2-1",
            (
                "Section 155(1) (limitations on entitlement) of the Social Security Contributions and Benefits Act 1992 (“the 1992 Act”) does not apply in relation to an employee where—",
                "that employee’s period of incapacity for work is related to coronavirus; and",
                "the first day of incapacity for work in that period arose on or after 13th March 2020.",
            ),
        ),
        (
            "regulation-2-2",
            (
                "Paragraph (1) applies in relation to a day of incapacity for work that falls on or after 13th March 2020.",
            ),
        ),
    ),
)


def transition():
    source = TRANSITION
    key = "continuous-employment-began-before-2012-04-06"
    log = Log().append(
        source.rule("3", "support", unless=(key,)),
        source.rule("4", "oppose", requires=(key,)),
    )
    questions = [source.question(source.valid - timedelta(days=1))]
    for start in (date(2012, 4, 5), date(2012, 4, 6), None):
        facts = () if start is None else ((key, start < source.valid),)
        questions.append(source.question(source.valid, facts))
    return log, tuple(questions)


def retrospective():
    source = RETROSPECTIVE
    related, onset = "related-per-reg-2-3-4", "first-day-on-or-after-2020-03-13"
    log = Log().append(source.rule("2(1)-(2)", "support", requires=(related, onset)))
    questions = [source.question(source.valid - timedelta(days=1))]
    for day in (source.valid, source.made, source.commenced):
        for condition, first_day in (
            (True, date(2020, 3, 13)),
            (True, date(2020, 3, 12)),
            (False, date(2020, 3, 13)),
            (None, date(2020, 3, 13)),
        ):
            facts = ((onset, first_day >= source.valid),)
            if condition is not None:
                facts += ((related, condition),)
            questions.append(source.question(day, facts))
    return log, tuple(questions)
