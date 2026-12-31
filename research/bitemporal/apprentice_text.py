"""Two UK editorial versions. Only the literal 5(1)(b) condition is evaluated."""

import gzip
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from app.policy_intelligence.models import Evidence
from model import Event

DOC = "https://www.legislation.gov.uk/uksi/2015/621/regulation/5"
CLAIM = "2015/621/5(1)(b)/either-condition"
AGE = "under-19"
SERVICE = "within-first-12-months"
PASSAGES = (
    (
        "regulation-5-1-b",
        (
            "who is within the first 12 months after the commencement of that employment or under 19 years of age.",
        ),
    ),
    (
        "regulation-5-3",
        (
            "In paragraph (1)(b), a worker does not commence employment with an employer where that worker has previously been employed by another employer and the continuity of employment is preserved between the two employments by or under any enactment.",
        ),
    ),
)


@dataclass(frozen=True)
class Edition:
    start: date
    stop: date
    digest: str

    @property
    def url(self):
        return f"{DOC}/{self.start}/data.xml"

    def check_source(self, raw):
        if sha256(raw).hexdigest() != self.digest:
            raise ValueError("apprentice XML mismatch")
        root = ElementTree.fromstring(raw)
        if (root.get("RestrictStartDate"), root.get("RestrictEndDate")) != (
            str(self.start),
            str(self.stop),
        ):
            raise ValueError("unexpected editorial date")
        for loc, lines in PASSAGES:
            nodes = root.findall(f".//*[@id='{loc}']")
            if (
                len(nodes) != 1
                or tuple("".join(t.itertext()) for t in nodes[0].findall(".//{*}Text"))
                != lines
            ):
                raise ValueError("apprenticeship text mismatch")

    def rules(self, k):
        text = "\n".join(lines[0] for _, lines in PASSAGES)
        return tuple(
            Event(
                ("2015/621", "5(1)(b)", key),
                "UK",
                CLAIM,
                k,
                self.start,
                self.stop,
                sign,
                0,
                str(self.start),
                text,
                Evidence(DOC, 0, len(text), text),
                req,
                exc,
            )
            for key, sign, req, exc in (
                (AGE, "support", (AGE,), ()),
                (SERVICE, "support", (SERVICE,), ()),
                ("neither", "oppose", (), (AGE, SERVICE)),
            )
        )


EDITIONS = (
    Edition(
        date(2024, 4, 1),
        date(2025, 4, 1),
        "71edd86e3ac09a5ada7ee93f3b33bd2506734395bfa5286b273d460da63517d3",
    ),
    Edition(
        date(2025, 4, 1),
        date(2026, 4, 1),
        "f46b82164f7bc758e538c7e79d4b5dc7ecbc887eb8ad44e404bf54bee21f211c",
    ),
)
PINS = {str(pin.start): pin for pin in EDITIONS}


def documents():
    root = Path(__file__).parent / "sources"
    return {
        p.url: gzip.decompress((root / f"2015-621-reg5-{p.start}.xml.gz").read_bytes())
        for p in EDITIONS
    }
