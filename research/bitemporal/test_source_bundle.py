"""Public snapshot transport, whole-file deletion and read-set controls."""

import json
from pathlib import Path

import lineage
import pytest
import replay
from bundle_audit import records
from reference import batch
from replay import export
from source_audit import archive
from source_bundle import pack, verify_bundle


def encode(data):
    return json.dumps(
        data, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()


def test_exact_results_and_hidden_panel_dependency():
    path = Path(__file__).parent / "results" / "20261227-bundles.jsonl"
    rows = list(records())
    assert rows == [json.loads(line) for line in path.read_text().splitlines()]
    assert len(rows) == 100
    for key in ("direct_ok", "display_ok"):
        assert [(r["case"], r["cutoff"], r["row"]) for r in rows if not r[key]] == [
            ("lineage", 2, i) for i in (6, 7, 8)
        ]
    assert all(
        row["indirect"] == [lineage.OLD.url] for row in rows if not row["direct_ok"]
    )


def test_vat_versions_repeated_requests_and_unknown():
    log = replay.pilot()
    old, new = map(replay.question, replay.DATES)
    req = ((old, 1), (new, 2), (old, 1))
    wires = tuple(export(batch(log, q, k)) for q, k in req)
    docs = archive()
    payload = pack(log, req, wires, docs)
    assert verify_bundle(payload, log, req)
    assert not verify_bundle(payload, log, req[1:])
    assert not verify_bundle(payload, log, (req[1], req[0], req[2]))
    assert pack(log, req, wires, dict(reversed(docs.items()))) == payload
    content = json.loads(payload)
    assert len(content["xml"]) == 2
    a, b = sorted(content["xml"])
    content["xml"][b] = content["xml"][a]
    assert not verify_bundle(encode(content), log, req)
    empty = pack(log, ((new, 1),), (export(batch(log, new, 1)),), {})
    assert json.loads(empty)["xml"] == {}
    assert verify_bundle(empty, log, ((new, 1),))
    assert not verify_bundle(empty, log, ((new, 2),))


@pytest.mark.parametrize(
    "change",
    [
        "missing",
        "extra",
        "tampered",
        "erase-link",
        "null",
        "drop",
        "duplicate",
        "format",
        "xml-type",
        "wire-type",
    ],
)
def test_reject_altered_packages(change):
    log = lineage.pilot()
    q = lineage.panel()[7]
    req = ((q, 2),)
    payload = pack(log, req, (export(batch(log, q, 2)),), archive())
    data = json.loads(payload)
    assert set(data["xml"]) == {lineage.NEW.url, lineage.OLD.url}
    entries = data["entries"]
    if change == "missing":
        del data["xml"][lineage.OLD.url]
    elif change == "extra":
        data["xml"]["file:///unused"] = "unrequested"
    elif change == "tampered":
        data["xml"][lineage.OLD.url] += " "
    elif change == "erase-link":
        receipt = json.loads(entries[0][1])
        receipt["sources"][0]["links"].pop()
        entries[0][1] = encode(receipt).decode()
    elif change == "null":
        entries[0][1] = None
    elif change == "drop":
        entries.pop()
    elif change == "duplicate":
        entries.append(entries[0])
    elif change == "format":
        data["format"] = "other"
    elif change == "xml-type":
        data["xml"][lineage.OLD.url] = False
    else:
        entries[0][0] = []
    assert not verify_bundle(encode(data), log, req)


def test_unknown_envelopes_and_noncanonical_forms():
    log = lineage.pilot()
    q = lineage.panel()[4]
    req = ((q, 0),)
    wire = export(batch(log, q, 0))
    payload = pack(log, req, (wire,), {})
    for corrupt in (
        b"",
        b"null",
        b"\xff",
        payload + b" ",
        b'{"xml":{},' + payload[1:],
        payload.replace(b"null", b"false"),
        payload.decode(),
    ):
        assert not verify_bundle(corrupt, log, req)
    with pytest.raises(ValueError):
        pack(log, (), (), {})
    with pytest.raises(ValueError):
        pack(log, req, (), {})
    with pytest.raises(ValueError):
        pack(log, req, (wire + " ",), {})
