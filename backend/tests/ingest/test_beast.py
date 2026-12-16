from pathlib import Path

import pytest

from adsb_trust.ingest.beast import _Clock, convert, kind_for, signal_to_dbfs
from adsb_trust.ingest.cpr_pairing import CprPairer, SurfaceCprPairer
from adsb_trust.iq.traffic import surface_position_stopped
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
        (17, 7, True, "position"),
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


# Surface pair from Sun, "The 1090 Megahertz Riddle" (surface position chapter), received near
# 51.990 N, 4.375 E; the book's answer is 52.32061, 4.73473 (Amsterdam Schiphol).
SURFACE_EVEN = "8c4841753aab238733c8cd4020b1"
SURFACE_ODD = "8c4841753a8a35323faebdac702d"
NL_REF = (51.990, 4.375)


def test_surface_pair_matches_textbook() -> None:
    chunks = [frame(0, SURFACE_EVEN), frame(12_000_000, SURFACE_ODD)]  # odd is the newer one
    last = convert(chunks, surface_ref=NL_REF).observations[1]
    assert (last.lat, last.lon) == (
        pytest.approx(52.32061, abs=1e-5),
        pytest.approx(4.73473, abs=1e-5),
    )
    assert last.kind == "position" and last.on_ground is True


def test_surface_without_reference_has_no_position() -> None:
    last = convert([frame(0, SURFACE_EVEN), frame(12_000_000, SURFACE_ODD)]).observations[1]
    assert last.lat is None and last.on_ground is True and last.cpr_lat == 39199


def test_airborne_is_not_marked_on_ground() -> None:
    assert convert([frame(0, EVEN)]).observations[0].on_ground is None


@pytest.mark.parametrize("where", [(41.9786, -87.9048), (-33.946, 151.177), (0.02, 179.99)])
def test_stopped_aircraft_round_trip(where: tuple[float, float]) -> None:
    chunks = [
        frame(k * 60_000_000, surface_position_stopped(0xDE0101, *where, odd=bool(k % 2)))
        for k in range(2)
    ]
    ref = (where[0] + 0.2, where[1] - 0.2)
    last = convert(chunks, surface_ref=ref).observations[1]
    # 17-bit CPR over 90 degrees: steps of about 1.2 m
    assert last.lat == pytest.approx(where[0], abs=2e-5)
    assert last.lon == pytest.approx(where[1], abs=2e-5)
    assert last.gs_kt == 0.0 and last.track_deg is None


@pytest.mark.parametrize(
    ("gap", "gs", "resolves"),
    [(24.0, None, True), (26.0, None, False), (49.0, 0.0, True), (51.0, 0.0, False)],
)
def test_surface_pair_window(gap: float, gs: float | None, resolves: bool) -> None:
    p = SurfaceCprPairer(NL_REF)
    assert p.add("x", 0.0, 1, 39199, 110269, gs) is None
    assert (p.add("x", gap, 0, 115609, 116941, gs) is not None) is resolves
