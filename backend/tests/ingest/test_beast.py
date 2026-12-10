from pathlib import Path

import pytest

from adsb_trust.ingest.beast import _Clock, convert, kind_for, signal_to_dbfs
from adsb_trust.ingest.cpr_pairing import CprPairer
from adsb_trust.wire.beast import MLAT_MASK, BeastFrame, encode_frame

EVEN = "8d40621d58c382d690c8ac2863a7"
ODD = "8d40621d58c386435cc412692ad6"


def frame(ticks: int, hexmsg: str, signal: int = 0x80) -> bytes:
    return encode_frame(BeastFrame(0x33, ticks, signal, bytes.fromhex(hexmsg)))


def test_signal_to_dbfs_uses_20log10() -> None:
    assert signal_to_dbfs(255) == 0.0
    assert signal_to_dbfs(26) == pytest.approx(-19.83, abs=0.01)
    assert signal_to_dbfs(0) is None


@pytest.mark.parametrize(
    ("df", "tc", "crc", "kind"),
    [
        (17, 4, True, "ident"),
        (17, 11, True, "position"),
        (17, 19, True, "velocity"),
        (17, 31, True, "status"),
        (17, 11, False, "other"),
        (4, None, True, "other"),
        (17, 28, True, "other"),
    ],
)
def test_kind_for(df: int, tc: int | None, crc: bool, kind: str) -> None:
    assert kind_for(df, tc, crc) == kind


def test_clock_relative_and_wrap() -> None:
    c = _Clock(12e6)
    assert c.seconds(MLAT_MASK - 12_000_000) == 0.0
    assert c.seconds(MLAT_MASK) == pytest.approx(1.0)
    assert c.seconds(11_999_999) == pytest.approx(2.0)  # wrapped past zero


def test_known_pair_decodes_without_filter() -> None:
    r = convert([frame(0, EVEN), frame(6_000_000, ODD)])
    first, second = r.observations
    assert first.lat is None
    assert (second.lat, second.lon) == (
        pytest.approx(52.2658, abs=1e-4),
        pytest.approx(3.9389, abs=1e-4),
    )
    assert second.t == pytest.approx(0.5)
    assert first.icao == "40621d" and first.cpr_fmt == 0 and second.cpr_fmt == 1


def test_pair_window() -> None:
    p = CprPairer(window_s=10.0)
    assert p.add("x", 0.0, 0, 93000, 51372) is None
    assert p.add("x", 11.0, 1, 74158, 50194) is None  # too old to pair
    assert p.add("x", 12.0, 0, 93000, 51372) is not None


def test_t0_shifts_time() -> None:
    r = convert([frame(0, EVEN)], t0=1000.0)
    assert r.observations[0].t == 1000.0


def test_fixture(fixtures_dir: Path) -> None:
    r = convert([(fixtures_dir / "captures" / "sample.beast").read_bytes()])
    assert r.skipped["heartbeats"] == 1
    assert r.skipped["status_frames"] == 1
    assert r.skipped["bad_crc"] == 1
    assert r.skipped["dropped_bytes"] == 5
    ident = [o for o in r.observations if o.kind == "ident"]
    assert ident[0].callsign == "KLM1023"
    assert any(o.rssi_dbfs == pytest.approx(-19.83, abs=0.01) for o in r.observations)
    bad = [o for o in r.observations if o.crc_ok is False]
    assert len(bad) == 1 and bad[0].kind == "other" and bad[0].lat is None
    assert any(o.lat is not None for o in r.observations)
