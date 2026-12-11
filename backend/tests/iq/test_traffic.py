from __future__ import annotations

import math

import numpy as np
import pyModeS
import pytest
from pyModeS.position import airborne_position_pair

from adsb_trust.iq.synth import SynthConfig, generate, truth_lines
from adsb_trust.iq.traffic import (
    DEMO_FLEET,
    Flight,
    airborne_position,
    airborne_velocity,
    altitude_code,
    crc24,
    identification,
    messages,
)


def test_crc_matches_textbook_example() -> None:
    # Sun, "The 1090 Megahertz Riddle": 8D406B902015A678D4D220 has parity AA4BDA
    assert crc24(bytes.fromhex("8D406B902015A678D4D220")) == 0xAA4BDA


def test_identification_round_trip() -> None:
    d = pyModeS.decode(identification(0x4840D6, "KLM1023"))
    assert d["crc_valid"] and d["typecode"] == 4 and d["callsign"] == "KLM1023"
    assert d["icao"] == "4840D6"
    with pytest.raises(ValueError, match="only A-Z"):
        identification(1, "AB-1")


def test_position_pair_decodes_to_true_position() -> None:
    lat, lon, alt = 41.8789, -87.6359, 12350.0
    even = pyModeS.decode(airborne_position(0xDE0001, lat, lon, alt, odd=False))
    odd = pyModeS.decode(airborne_position(0xDE0001, lat, lon, alt, odd=True))
    assert even["crc_valid"] and odd["crc_valid"] and even["altitude"] == 12350
    assert (even["cpr_format"], odd["cpr_format"]) == (0, 1)
    pos = airborne_position_pair(
        even["cpr_lat"], even["cpr_lon"], odd["cpr_lat"], odd["cpr_lon"], even_is_newer=True
    )
    assert pos is not None
    assert abs(pos[0] - lat) < 1e-4 and abs(pos[1] - lon) < 1e-4  # CPR grid is about 5 m


def test_altitude_range() -> None:
    assert altitude_code(-1000) == 0b000000010000
    with pytest.raises(ValueError, match="out of the 25 ft"):
        altitude_code(60000)


def test_velocity_round_trip() -> None:
    d = pyModeS.decode(airborne_velocity(0xDE0002, 280, 300, -800))
    assert d["crc_valid"] and d["typecode"] == 19
    assert abs(d["groundspeed"] - 280) <= 1 and abs(d["track"] - 300) < 0.5
    assert d["vertical_rate"] == -768  # 64 ft/min steps
    with pytest.raises(ValueError, match="too large"):
        airborne_velocity(1, 2000, 0, 0)


def test_flight_moves_along_track() -> None:
    f = Flight(1, "SYN1", 41.0, -87.0, 10000, 360, 90, 600)
    lat, lon, alt = f.at(600)  # 10 minutes at 360 kt = 60 NM east
    assert abs(lat - 41.0) < 0.01 and alt == 16000
    east_nm = (lon + 87.0) * 60 * math.cos(math.radians(41.0))
    assert abs(east_nm - 60) < 0.2


def test_messages_rates_and_order() -> None:
    msgs = messages(DEMO_FLEET[:2], 10.0, 0.5, np.random.default_rng(1))
    assert [m.t for m in msgs] == sorted(m.t for m in msgs)
    per = {(m.icao, m.kind): 0 for m in msgs}
    for m in msgs:
        per[(m.icao, m.kind)] += 1
    assert per[("de0001", "position")] == 19 and per[("de0001", "velocity")] == 19
    assert per[("de0001", "ident")] == 2
    assert all(m.lat is not None for m in msgs if m.kind == "position")


def test_synth_with_traffic_truth() -> None:
    cfg = SynthConfig(seconds=3.0, traffic=DEMO_FLEET, lead_in_s=0.2, seed=2)
    bursts, chunks = generate(cfg)
    assert len(b"".join(chunks)) == 3 * 2_400_000 * 4
    gaps = np.diff([b.t for b in bursts])
    assert gaps.min() >= (120 + 150) * 1e-6 - 1e-9  # pushed apart so none overlap
    assert bursts[0].t >= 0.2 and bursts[-1].t < 3.0
    lines = truth_lines(bursts)
    assert '"kind":"position"' in lines and '"lat":' in lines and '"kind":"ident"' in lines
