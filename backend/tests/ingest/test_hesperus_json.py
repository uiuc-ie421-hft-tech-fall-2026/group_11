import json
from pathlib import Path

import pytest

from adsb_trust.ingest.hesperus_json import HesperusJsonError, convert, parse_line


def rec(**kw: object) -> str:
    return json.dumps(json.dumps({"hex": "abc123", "messages": 10, "seen": 0.5, **kw}))


def test_parse_plain_and_double_encoded() -> None:
    assert parse_line('{"hex":"abc123"}', 1)["hex"] == "abc123"
    assert parse_line(json.dumps('{"hex":"abc123"}'), 1)["hex"] == "abc123"
    with pytest.raises(HesperusJsonError, match="line 7"):
        parse_line("not json", 7)
    with pytest.raises(HesperusJsonError):
        parse_line('{"nohex":1}', 2)


def test_real_test_txt_structure(test_txt: Path) -> None:
    r = convert(test_txt.read_text().splitlines())
    assert r.snapshots == 8
    assert r.snapshot_gaps == pytest.approx([2.1, 1.0, 1.0, 1.0, 1.0, 1.0, 1.0], abs=0.05)
    icaos = {o.icao for o in r.observations}
    assert len(icaos) == 204
    positions = [o for o in r.observations if o.kind == "position"]
    assert 0 < len(positions) <= 741
    assert [o.id for o in r.observations] == list(range(len(r.observations)))
    ts = [o.t for o in r.observations]
    assert ts == sorted(ts)
    assert all(o.src == "ajson" for o in r.observations)


def test_ground_altitude_becomes_on_ground() -> None:
    r = convert([rec(alt_baro="ground")])
    (o,) = r.observations
    assert o.on_ground is True and o.alt_baro_ft is None


def test_drops_nonstandard_fields_and_trims_callsign() -> None:
    r = convert([rec(flight="RPA3455 ", dlat=1.0, dlon=2.0, ELU=3.0, alt_baro=1000)])
    d = r.observations[0].to_json_dict()
    assert d["callsign"] == "RPA3455"
    assert not {"dlat", "dlon", "ELU", "seen", "messages"} & set(d)


def test_position_time_and_stale_repeat() -> None:
    # same aircraft in two snapshots one second apart; position not updated in between
    a = rec(lat=41.0, lon=-87.0, seen_pos=0.2, seen=0.1, messages=10)
    b = rec(lat=41.0, lon=-87.0, seen_pos=1.2, seen=1.1, messages=10)
    r = convert([a, b], snapshot_interval=1.0)
    pos = [o for o in r.observations if o.kind == "position"]
    snaps = [o for o in r.observations if o.kind == "snapshot"]
    assert [o.t for o in pos] == [pytest.approx(-0.2)]
    assert len(snaps) == 1
    assert r.skipped["stale_positions"] == 1 and r.skipped["stale_snapshots"] == 1


def test_fresh_position_emitted() -> None:
    a = rec(lat=41.0, lon=-87.0, seen_pos=0.2)
    b = rec(lat=41.01, lon=-87.0, seen_pos=0.1, messages=12)
    r = convert([a, b], snapshot_interval=1.0)
    pos = [o for o in r.observations if o.kind == "position"]
    assert [o.t for o in pos] == [pytest.approx(-0.2), pytest.approx(0.9)]


def test_gap_falls_back_without_quiet_aircraft() -> None:
    a = rec(messages=1)
    b = rec(messages=2)
    assert convert([a, b]).snapshot_gaps == [1.0]


def test_blank_lines_counted() -> None:
    assert convert([rec(), "  ", ""]).skipped["blank_lines"] == 2
