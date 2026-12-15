from pathlib import Path

import numpy as np
import pytest
from calib.helpers import beast

from adsb_trust.calib.geo import LocalFrame
from adsb_trust.calib.inputs import CalibError, address_of, load_config, read_capture
from adsb_trust.calib.parked import find_parked
from adsb_trust.iq.traffic import (
    acquisition_squitter,
    airborne_position,
    crc24,
    surface_position_stopped,
)
from adsb_trust.wire.beast import MLAT_MASK

REF = (41.97, -87.90)
GATE = (41.98, -87.91)
FRAME = LocalFrame(*REF, 200.0)


def test_address_of() -> None:
    df11 = bytes.fromhex(acquisition_squitter(0xDE0100))
    assert address_of(df11) == "de0100"
    with_code = df11[:-1] + bytes([df11[-1] ^ 0x16])  # interrogator code 22
    assert address_of(with_code) == "de0100"
    assert address_of(bytes([df11[0], df11[1] ^ 1]) + df11[2:]) is None
    df17 = bytes.fromhex(surface_position_stopped(0xDE0100, *GATE, odd=False))
    assert address_of(df17) == "de0100"
    assert address_of(df17[:-1] + bytes([df17[-1] ^ 1])) is None
    df18 = bytes([0x90]) + df17[1:11]
    assert address_of(df18 + crc24(df18).to_bytes(3, "big")) is None


def test_clock_wrap_and_restart() -> None:
    hx = acquisition_squitter(0xDE0100)
    near_end = (MLAT_MASK + 1) / 12e6 - 1.0
    c = read_capture(beast([(0.0, hx), (2.0, hx)], offset=near_end))
    assert c.t == pytest.approx([0.0, 2.0])
    with pytest.raises(CalibError, match="restart"):
        read_capture(beast([(500.0, hx), (1.0, hx)]))
    with pytest.raises(CalibError, match="no usable"):
        read_capture(b"")


def stopped(t0: float, t1: float, at: tuple[float, float] = GATE) -> list[tuple[float, str]]:
    times = np.arange(t0, t1, 5.0)
    return [
        (float(t), surface_position_stopped(0xDE0100, *at, odd=bool(k % 2)))
        for k, t in enumerate(times)
    ]


def moving(t: float) -> tuple[float, str]:
    """The same surface message with movement code 20 instead of 1 (stopped)."""
    raw = int(surface_position_stopped(0xDE0100, *GATE, odd=False), 16) >> 24
    head = ((raw & ~(0x7F << 44)) | (20 << 44)).to_bytes(11, "big")
    return t, (head + crc24(head).to_bytes(3, "big")).hex()


def parked(items: list[tuple[float, str]]) -> list:  # type: ignore[type-arg]
    return find_parked(read_capture(beast(items)), FRAME, REF, 170.0)


def test_parked_aircraft_found_at_its_gate() -> None:
    (p,) = parked(stopped(0, 100))
    assert p.icao == "de0100" and (p.start, p.end) == (0.0, 95.0)
    assert np.linalg.norm(p.enu - FRAME.enu(*GATE, 170.0)) < 2


def test_push_back_ends_the_stop() -> None:
    (p,) = parked([*stopped(0, 100), moving(101.0), *stopped(110, 150)])
    assert p.end == 95.0  # the longer of the two stops
    air = airborne_position(0xDE0100, *GATE, 1000, odd=False)
    (p,) = parked([*stopped(0, 100), (101.0, air), *stopped(110, 150)])
    assert p.end == 95.0


def test_not_parked() -> None:
    assert parked(stopped(0, 20)) == []  # too short
    assert parked([moving(float(t)) for t in range(0, 100, 5)]) == []
    drift = stopped(0, 50) + [(t, h) for t, h in stopped(50, 100, (41.981, -87.91))]
    assert parked(drift) == []  # says stopped, but the position moved 110 m
    (p,) = parked(stopped(0, 60) + stopped(400, 500))
    assert p.start == 400.0  # silence in between: not one long stop


def test_config_errors(tmp_path: Path) -> None:
    f = tmp_path / "calibration.toml"
    f.write_text("ground_alt_m = 1.0\n")
    with pytest.raises(CalibError, match="reference"):
        load_config(f)
    ref = '[reference]\nname = "A"\ncapture = "a"\nlat = 1\nlon = 2\nalt_m = 3\n'
    f.write_text("ground_alt_m = 1.0\n" + ref + '[[antenna]]\nname = "A"\ncapture = "b"\n')
    with pytest.raises(CalibError, match="differ"):
        load_config(f)
