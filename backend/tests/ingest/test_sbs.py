from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from adsb_trust.ingest.sbs import convert, parse_time


def test_timezone_applied_across_dst() -> None:
    tz = ZoneInfo("America/Chicago")
    # 2026-03-08 02:00 CST -> CDT. 01:59:59 CST is 07:59:59 UTC; 03:00 CDT is 08:00 UTC.
    before = parse_time("2026/03/08", "01:59:59.000", tz)
    after = parse_time("2026/03/08", "03:00:00.000", tz)
    assert after - before == pytest.approx(1.0)
    assert parse_time("2026/01/01", "00:00:00.000", ZoneInfo("UTC")) == 1767225600.0


def test_fixture(fixtures_dir: Path) -> None:
    r = convert(
        (fixtures_dir / "captures" / "sample.sbs").read_text().splitlines(), tz="America/Chicago"
    )
    assert r.skipped["bad_lines"] == 2
    assert r.bad_lines == [8, 10]
    assert {o.icao for o in r.observations} == {"a6d88b", "aa477b", "a434f9"}
    kinds = {o.kind for o in r.observations}
    assert kinds == {"ident", "position", "velocity", "other"}
    blank = [o for o in r.observations if o.icao == "a434f9" and o.kind == "velocity"]
    assert blank[0].gs_kt is None and blank[0].track_deg is None  # empty, not zero
    assert all(o.rssi_dbfs is None and o.nic is None for o in r.observations)
    first = r.observations[0]
    assert first.callsign == "RPA3455"
    assert first.t == parse_time("2026/12/01", "14:30:00.100", ZoneInfo("America/Chicago"))
