"""The drift tracker with many antennas: one antenna's trouble must not reach the others.

``test_track.py`` checks the tracker with two antennas. Here every test has three to eight, each
with its own drift, fixed (cable) offsets, quiet spells or reflections, fed straight into the
tracker as measurements: no IQ and no decoder, so they run in a second, on Windows too.

Every test prints what it found next to what it should find; run with ``-s`` to see them:

    uv run pytest -s -q tests/drift/test_multi_receiver.py
"""

from dataclasses import dataclass, field
from pathlib import Path

import pytest
from helpers import surface

from adsb_trust.drift.config import DriftConfig, DriftSettings, StreamConfig
from adsb_trust.drift.measure import Difference
from adsb_trust.drift.track import Report, make_method, wrap

WINDOW = 10  # seconds per report line, as in test_track.py


@dataclass(frozen=True)
class Antenna:
    """How one antenna differs from the reference, apart from each aircraft's own direction."""

    phase_per_s: float = 0.0  # drift
    gain_per_s: float = 0.0
    time_per_s: float = 0.0
    cable_deg: float = 0.0  # fixed: a longer cable, another amplifier
    cable_db: float = 0.0
    cable_ns: float = 0.0
    quiet: tuple[float, float] | None = None  # no measurements from..to (s)
    reflection: dict[int, tuple[float, float]] = field(
        default_factory=dict
    )  # aircraft: (from, deg)


def own(icao: int, k: int) -> tuple[float, float, float]:
    """Aircraft ``icao`` as heard by antenna ``k``: its direction gives it its own fixed values."""
    return (icao * 53 + k * 97) % 360 - 180, ((icao + k) % 5) - 2.0, ((icao * 7 + k) % 9) * 20.0


def run(
    antennas: dict[str, Antenna], seconds: int = 100, planes: int = 4
) -> dict[str, list[Report]]:
    """Reports per antenna; rx1 is the reference, ``planes`` aircraft parked the whole time."""
    names = ["rx1", *antennas]
    settings = DriftSettings(window_s=WINDOW, baseline_s=20, min_stop_s=4)
    streams = tuple(StreamConfig(n, Path(n)) for n in names)
    method = make_method(DriftConfig("rx1", streams, (41.98, -87.9), settings))
    reports: list[Report] = []
    for t in range(seconds):
        for icao in range(1, planes + 1):
            found = {}
            for k, (name, a) in enumerate(antennas.items()):
                if a.quiet and a.quiet[0] <= t < a.quiet[1]:
                    continue
                p, g, d = own(icao, k)
                at, deg = a.reflection.get(icao, (1e9, 0.0))
                phase = p + a.cable_deg + a.phase_per_s * t + (deg if t >= at else 0.0)
                found[name] = Difference(
                    wrap(phase),
                    g + a.cable_db + a.gain_per_s * t,
                    d + a.cable_ns + a.time_per_s * t,
                    0.9,
                )
            reports += method.add(surface(t + icao / 10, icao, odd=bool(t % 2), differences=found))
    reports += method.finish(float(seconds))
    out: dict[str, list[Report]] = {n: [] for n in antennas}
    for r in reports:
        out[r.stream].append(r)
    return out


def expected(a: Antenna, r: Report) -> tuple[float, float, float]:
    """The drift a window should show: rate times how far it is from the first window."""
    return a.phase_per_s * r.start, a.gain_per_s * r.start, a.time_per_s * r.start


def show(name: str, r: Report, want: tuple[float, float, float]) -> None:
    got = (r.phase_deg or 0.0, r.gain_db or 0.0, r.time_ns or 0.0)
    print(
        f"\n  {name} {r.start:>4g}-{r.end:<4g}s  found {got[0]:+7.2f} deg {got[1]:+6.2f} dB "
        f"{got[2]:+7.1f} ns   should be {want[0]:+7.2f} deg {want[1]:+6.2f} dB {want[2]:+7.1f} ns"
        f"   {r.confidence}{' DRIFT: ' + ', '.join(r.alerts) if r.alerts else ''}"
    )


def check(
    antennas: dict[str, Antenna], got: dict[str, list[Report]], *, last_only: bool = True
) -> None:
    """Every antenna's drift matches its own rates, and alerts only for its own quantities."""
    for name, a in antennas.items():
        rows = got[name][-1:] if last_only else got[name]
        for r in rows:
            if r.confidence == "none":
                continue
            want = expected(a, r)
            show(name, r, want)
            assert r.phase_deg == pytest.approx(want[0], abs=0.5)
            assert r.gain_db == pytest.approx(want[1], abs=0.01)
            assert r.time_ns == pytest.approx(want[2], abs=0.5)
            if r.confidence == "ok":
                limits = {"phase": 15.0, "gain": 1.0, "time": 50.0}
                should = {q for q, v in zip(limits, want, strict=True) if abs(v) >= limits[q]}
                assert set(r.alerts) == should, f"{name}: alerts {r.alerts}, expected {should}"


# ---------------------------------------------------------------------------------------------


def test_only_the_drifting_antenna_is_flagged() -> None:
    antennas = {"rx2": Antenna(), "rx3": Antenna(phase_per_s=0.5), "rx4": Antenna()}
    got = run(antennas)
    check(antennas, got)
    assert got["rx3"][-1].alerts == ("phase",)
    assert not any(r.alerts for n in ("rx2", "rx4") for r in got[n])


def test_fixed_cable_offsets_are_not_drift() -> None:
    """Big fixed differences, one near the 180-degree wrap: the baseline takes them in."""
    antennas = {
        "rx2": Antenna(cable_deg=37.0, cable_db=2.0, cable_ns=400.0),
        "rx3": Antenna(cable_deg=-120.0, cable_db=-3.0, cable_ns=-250.0),
        "rx4": Antenna(cable_deg=179.0, cable_db=0.5, cable_ns=1500.0),
    }
    got = run(antennas)
    check(antennas, got, last_only=False)
    assert not any(r.alerts for rows in got.values() for r in rows)


def test_each_antenna_drifts_in_its_own_quantity() -> None:
    antennas = {
        "rx2": Antenna(phase_per_s=0.4),
        "rx3": Antenna(gain_per_s=0.02),
        "rx4": Antenna(time_per_s=1.0),
    }
    got = run(antennas)
    check(antennas, got)
    assert [got[n][-1].alerts for n in antennas] == [("phase",), ("gain",), ("time",)]


def test_other_antennas_do_not_change_an_antennas_result() -> None:
    """rx2's reports are the same whether it is alone or one of seven, some of them drifting."""
    rx2 = Antenna(phase_per_s=0.3, gain_per_s=-0.01)
    alone = run({"rx2": rx2})["rx2"]
    crowd = {
        "rx2": rx2,
        "rx3": Antenna(phase_per_s=-0.8),
        "rx4": Antenna(cable_deg=90.0),
        "rx5": Antenna(quiet=(20.0, 60.0)),
        "rx6": Antenna(reflection={2: (30.0, 60.0)}),
        "rx7": Antenna(time_per_s=2.0),
        "rx8": Antenna(gain_per_s=0.05),
    }
    together = run(crowd)["rx2"]
    print(f"\n  rx2 alone and among 7: {len(alone)} reports each, identical: {alone == together}")
    assert together == alone


def test_a_quiet_antenna_does_not_disturb_the_others() -> None:
    antennas = {
        "rx2": Antenna(phase_per_s=0.5),
        "rx3": Antenna(gain_per_s=0.015),
        "rx4": Antenna(quiet=(30.0, 70.0)),
    }
    got = run(antennas)
    quiet = [r for r in got["rx4"] if 30 <= r.start < 60]
    print(f"\n  rx4 while quiet: {[(r.start, r.confidence, r.reason) for r in quiet]}")
    assert quiet and all(r.confidence == "none" and r.phase_deg is None for r in quiet)
    check(antennas, got, last_only=False)  # rx2 and rx3 right in every window, rx4 when heard
    assert all(r.confidence == "ok" for n in ("rx2", "rx3") for r in got[n][1:])


def test_an_antenna_that_comes_back_carries_on_from_its_baseline() -> None:
    """rx4 keeps drifting while it is quiet; when it is heard again (same aircraft) the drift
    carries on from the old baseline: no restart, no false alarm, the value is right."""
    rx4 = Antenna(phase_per_s=0.2, quiet=(30.0, 60.0))
    got = run({"rx2": Antenna(), "rx4": rx4})["rx4"]
    back = [r for r in got if r.start >= 60]
    for r in back:
        show("rx4", r, expected(rx4, r))
        assert r.confidence == "ok" and r.since == 0.0
        assert r.phase_deg == pytest.approx(expected(rx4, r)[0], abs=0.5)
    assert back[-1].alerts == ("phase",)  # 0.2 deg/s * 90 s = 18 degrees


def test_a_reflection_on_one_antenna_is_left_out_only_there() -> None:
    """Aircraft 2 jumps 40 degrees on rx3 only (a reflection): rx3 leaves it out, rx2 keeps it."""
    antennas = {"rx2": Antenna(), "rx3": Antenna(reflection={2: (30.0, 40.0)})}
    got = run(antennas)
    rx2, rx3 = got["rx2"][-1], got["rx3"][-1]
    print(
        f"\n  rx3 left out {rx3.left_out}, uses {rx3.planes} aircraft; "
        f"rx2 left out {rx2.left_out}, uses {rx2.planes}"
    )
    assert rx3.left_out == ("000002/1",) and rx3.planes == 3
    assert rx2.left_out == () and rx2.planes == 4
    check(antennas, got, last_only=False)
    assert not any(r.alerts for rows in got.values() for r in rows)


def test_eight_antennas_two_drifting() -> None:
    antennas = {f"rx{k}": Antenna(cable_deg=25.0 * k, cable_ns=30.0 * k) for k in range(2, 9)}
    antennas["rx5"] = Antenna(phase_per_s=0.6, cable_deg=125.0)
    antennas["rx7"] = Antenna(gain_per_s=0.03, cable_ns=210.0)
    got = run(antennas, planes=6)
    check(antennas, got)
    flagged = {n: got[n][-1].alerts for n in antennas if got[n][-1].alerts}
    print(f"\n  flagged: {flagged}")
    assert flagged == {"rx5": ("phase",), "rx7": ("gain",)}


def test_fast_drift_past_half_a_circle_on_one_antenna() -> None:
    """rx3 turns 2.5 degrees a second: 225 degrees by the end, so every aircraft's value crosses
    the +-180 wrap at some point. The drift must carry on through it; rx2 must not notice."""
    antennas = {"rx2": Antenna(cable_deg=-60.0), "rx3": Antenna(phase_per_s=2.5)}
    got = run(antennas)
    check(antennas, got, last_only=False)
    assert got["rx3"][-1].phase_deg == pytest.approx(225.0, abs=0.5)
    assert not any(r.alerts for r in got["rx2"])


def test_disagreement_on_one_antenna_is_reported_not_alarmed() -> None:
    """Two of rx3's four aircraft jump by 60 degrees at once (say, a truck parks in front of the
    antenna): its aircraft disagree, so rx3 says so with low confidence and raises no alert, even
    though its middle value is large. rx2, with the same aircraft, is not affected."""
    antennas = {"rx2": Antenna(), "rx3": Antenna(reflection={1: (30.0, 60.0), 2: (30.0, 60.0)})}
    got = run(antennas)
    hit = got["rx3"][3]  # the window 30-40 s
    print(f"\n  rx3 30-40 s: {hit.confidence}, {hit.reason!r}, phase {hit.phase_deg:+.1f} deg")
    print(f"  alerts: {hit.alerts or 'none'}")
    assert hit.confidence == "low" and hit.reason == "the aircraft disagree"
    assert abs(hit.phase_deg or 0.0) >= 15.0 and hit.alerts == ()  # large, yet no alarm
    assert not any(r.alerts for r in got["rx3"])
    check({"rx2": antennas["rx2"]}, {"rx2": got["rx2"]}, last_only=False)
