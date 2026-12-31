"""Pinned public point-in-time texts. No general XML amendment interpreter."""

import gzip
from dataclasses import dataclass
from datetime import date
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree

from app.policy_intelligence.models import Evidence

from model import Event, Query
from public_boundaries import RETROSPECTIVE

DOC = "https://www.legislation.gov.uk/uksi/1982/894/regulation/2"
LOCATOR = "regulation-2-1-c-i"
CLAIM = "regulation-2-1-c-i/guidance-mentions-12th-March-2020"
GUIDANCE = "guidance published by Public Health England, NHS National Services Scotland or Public Health Wales and effective on "
ANCHOR = "The reference to regulation 2(1)(c) in paragraph (3)(b) above is a reference to the regulation which was in force on the first day of incapacity for work in question."


@dataclass(frozen=True)
class Version:
    start: date
    stop: date
    digest: str
    phrase: str

    @property
    def url(self):
        return f"{DOC}/{self.start}/data.xml"

    def project(self, raw):
        if type(raw) is not bytes or sha256(raw).hexdigest() != self.digest:
            raise ValueError("unrecognized historical XML")
        root = ElementTree.fromstring(raw)
        if (root.get("RestrictStartDate"), root.get("RestrictEndDate")) != (
            str(self.start),
            str(self.stop),
        ):
            raise ValueError("historical window mismatch")
        nodes = root.findall(f".//{{*}}P4[@id='{LOCATOR}']/{{*}}P4para/{{*}}Text")
        if len(nodes) != 1:
            raise ValueError("ambiguous historical passage")
        node = nodes[0]

        # ElementTree itertext includes deleted words. Retain each child's tail.
        def current(elem):
            yield elem.text or ""
            for child in elem:
                if not child.tag.endswith("}Repeal"):
                    yield from current(child)
                yield child.tail or ""

        text = " ".join("".join(current(node)).split())
        if text.count("in accordance with ") != 1 or not text.endswith("; and"):
            raise ValueError("unknown wording")
        phrase = text.split("in accordance with ")[1].removesuffix("; and")
        if phrase != self.phrase:
            raise ValueError("unexpected projected wording")
        return phrase

    def rule(self, tick, raw):
        text = self.project(raw)
        return Event(
            ("uksi/1982/894", "2(1)(c)(i)", "guidance"),
            "UK",
            CLAIM,
            tick,
            self.start,
            self.stop,
            "support" if "12th March 2020" in text else "oppose",
            0,
            str(self.start),
            text,
            Evidence(DOC, 0, len(text), text),
        )


VERSIONS = (
    Version(
        date(2020, 3, 13),
        date(2020, 3, 17),
        "ee7f51bd112c2a1387713378f2fa5a53bd0a5051a679e0cfbab8b37bf661f01c",
        GUIDANCE + "12th March 2020",
    ),
    Version(
        date(2020, 3, 17),
        date(2020, 3, 28),
        "1f1cff7c7a183cef855e58775f08ed15a21cc52a9b75af7e8ecce51d8c35b546",
        GUIDANCE + "16th March 2020",
    ),
    Version(
        date(2020, 3, 28),
        date(2020, 4, 6),
        "4ebf9b14bc9122e34aa9101c19816c7961d25faec932dd81ef6c657a71127469",
        "the Schedule",
    ),
)
QUERY = Query("UK", CLAIM, VERSIONS[0].start, (), "ssp/first-day-text-only", True)
STOP = VERSIONS[-1].stop


# Keep the earlier three-version study and its replay input fixed.
EXTENDED = (
    *VERSIONS,
    Version(
        STOP,
        date(2020, 4, 16),
        "765bdef24c185215b17039dcc7f7af98527b6a9c38eed551ae4889b074048fa5",
        "the Schedule",
    ),
)

# Sparse-cut replay extends the archive without changing earlier experiments.
SPARSE = (
    *EXTENDED,
    Version(
        date(2020, 4, 16),
        date(2020, 5, 28),
        "bab7abca9fec80b8220445eeb12573121ab7e94480a7c08d837622c8ede217de",
        "the Schedule",
    ),
    Version(
        date(2020, 5, 28),
        date(2020, 7, 6),
        "3e8c27306c0ef9a5e15435a883e23e81e0258d5720e893b45a2dde40894c57f2",
        "the Schedule",
    ),
    Version(
        date(2020, 7, 6),
        date(2020, 8, 5),
        "535793d59eeb2eebbf5020cbf1ccecbb9fd8175f66c5269200c83123dfeb1fdc",
        "Schedule 1",
    ),
)
PINS = {str(v.start): v for v in SPARSE}


def documents(versions=VERSIONS):
    base = Path(__file__).parent / "sources"
    return {
        v.url: gzip.decompress((base / f"1982-894-reg2-{v.start}.xml.gz").read_bytes())
        for v in versions
    }


def check_anchor(raw):
    RETROSPECTIVE.check_source(raw)
    root = ElementTree.fromstring(raw)
    nodes = root.findall(".//{*}P2[@id='regulation-2-4']//{*}Text")
    if len(nodes) != 1 or "".join(nodes[0].itertext()) != ANCHOR:
        raise ValueError("first-day reference mismatch")
