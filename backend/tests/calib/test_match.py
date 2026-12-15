from dataclasses import replace

import numpy as np
import pytest
from calib.helpers import beast

from adsb_trust.calib.inputs import CalibError, read_capture
from adsb_trust.calib.match import align, match
from adsb_trust.calib.sim import CLOCK_HZ, SimAntenna, scenario, simulate
from adsb_trust.iq.traffic import acquisition_squitter, identification
from adsb_trust.wire.beast import BeastReader


def captures(flights: bool = True, **k: object):  # type: ignore[no-untyped-def]
    cfg = replace(scenario("airport", gates=6), seconds=300.0, **k)  # type: ignore[arg-type]
    if not flights:
        cfg = replace(cfg, flights=())
    return simulate(cfg).captures


@pytest.mark.parametrize("flights", [True, False])
def test_unrelated_clocks_line_up(flights: bool) -> None:
    """Also with parked aircraft only, whose messages are the same bytes over and over."""
    data = captures(flights)
    a, b = read_capture(data["A0"]), read_capture(data["A2"])
    al = align(a, b)
    first = [BeastReader().feed(data[n])[0].mlat / CLOCK_HZ for n in ("A0", "A2")]
    # true B = 95310.2 + (A) * (1 - 2.4 ppm); captures count from their own first frame
    expect = 95310.2 - 2.4e-6 * first[0] + first[0] - first[1]
    assert al.offset_s == pytest.approx(expect, abs=30e-6)
    assert al.rate == pytest.approx(-2.4e-6, abs=0.05e-6)


def test_matches_are_the_same_transmission() -> None:
    ants = tuple(
        SimAntenna(n, e, o, p, 1.1)
        for n, e, o, p in (("A0", (0.0, 0.0, 0.0), 0.0, 0.0), ("A1", (2e3, 0.0, 0.0), 50.0, 3.0))
    )
    data = captures(antennas=ants)
    a, b = read_capture(data["A0"]), read_capture(data["A1"])
    m = match(a, b)
    assert len(m.index_a) == len(a.t)  # everything heard by both is paired once
    assert np.abs(m.lag).max() < 20e-6


def test_captures_from_different_times_are_refused() -> None:
    one = [(float(k), identification(0xDE0100, f"A{k}")) for k in range(50)]
    two = [(float(k), identification(0xDE0100, f"B{k}")) for k in range(50)]
    a, b = read_capture(beast(one)), read_capture(beast(two))
    with pytest.raises(CalibError, match="no messages in common"):
        align(a, b)


def test_one_repeated_message_is_ambiguous() -> None:
    same = [(float(k), identification(0xDE0100, "SAME")) for k in range(50)]
    with pytest.raises(CalibError, match="cannot line up"):
        align(read_capture(beast(same)), read_capture(beast(same, offset=9.0)))


def test_df11_alone_is_not_used_to_line_up() -> None:
    c = read_capture(beast([(float(k), acquisition_squitter(0xDE0100)) for k in range(50)]))
    with pytest.raises(CalibError, match="no messages in common"):
        align(c, c)
