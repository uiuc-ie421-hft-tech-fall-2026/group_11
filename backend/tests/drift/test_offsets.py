"""The offset solver (drift/offsets.py), and one test that runs parts 1 to 4 together.

Every test prints what it found next to the true answer; run with ``-s`` to see them:

    uv run pytest -s -q tests/drift/test_offsets.py
"""

import json
import math
import shutil
from pathlib import Path

import pytest
from helpers import need_readsb
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift.config import (
    AddedDrift,
    DriftConfig,
    DriftConfigError,
    DriftSettings,
    StreamConfig,
    load_config,
)
from adsb_trust.drift.geometry import (
    WAVELENGTH_M,
    distance,
    from_enu,
    to_enu,
)
from adsb_trust.drift.measure import Difference, Message
from adsb_trust.drift.offsets import (
    Estimate,
    SolveOffsets,
    _Heard,
    circular_mean,
    solve,
    weighted_median,
)
from adsb_trust.drift.simulate import NO_DRIFT, ORD, PERFECT, SimClock, SimConfig, write_sim
from adsb_trust.drift.track import make_method, wrap
from adsb_trust.iq.traffic import surface_position_stopped

ROOF = (ORD[0], ORD[1], 215.0)  # rx1 on a roof about 15 m above the parked aircraft


def show(what: str, found: float | None, truth: float | None, unit: str) -> None:
    f = "  (not reported)" if found is None else f"{found:+10.2f} {unit}"
    t = "  (not known)   " if truth is None else f"{truth:+10.2f} {unit}"
    print(f"\n  {what:<34} found {f:<16} truth {t}")


# ---------------------------------------------------------------- geometry


def test_positions_in_metres() -> None:
    for enu in [(3.0, 0.0, 0.0), (0.0, 2.0, 1.0), (-400.0, 300.0, -15.0)]:
        back = to_enu(from_enu(enu, ROOF), ROOF)
        assert back == pytest.approx(enu, abs=1e-6)  # a micrometre
    north = to_enu((ROOF[0] + 1, ROOF[1], ROOF[2]), ROOF)
    assert north[1] == pytest.approx(111_080, rel=1e-3)  # one degree of latitude at 42 N
    assert WAVELENGTH_M == pytest.approx(0.27504, abs=1e-5)


# ---------------------------------------------------------------- combining the aircraft


def est(stop: str, ns: float, deg: float, weight: float = 1.0) -> Estimate:
    return Estimate(stop, ns, deg, weight)


def test_clean_estimates_give_the_offset() -> None:
    found = solve([est(f"p{k}", 3.4 + 0.1 * (-1) ** k, 47 + (-1) ** k) for k in range(6)], 30, 10)
    show("time offset", found.time_ns, 3.4, "ns")
    show("phase offset", found.phase_deg, 47.0, "deg")
    assert found.time_ns == pytest.approx(3.4, abs=0.01)
    assert found.phase_deg == pytest.approx(47.0, abs=0.01)
    assert found.left_out == ()


def test_a_reflected_aircraft_is_left_out() -> None:
    found = solve(
        [est("p1", 3.4, 47), est("p2", 3.5, 48), est("p3", 3.3, 46), est("p4", 9.0, 110)], 30, 10
    )
    print(f"\n  left out: {found.left_out}")
    assert found.left_out == ("p4",) and found.phase_deg == pytest.approx(47.0, abs=0.01)
    late = solve([est("p1", 3.4, 47), est("p2", 3.5, 48), est("p3", 80.0, 47)], 30, 10)
    assert late.left_out == ("p3",)  # far off in time alone is enough


def test_better_heard_aircraft_count_more() -> None:
    clean = [est(f"c{k}", 2.0, 30.0, weight=50.0) for k in range(3)]
    noisy = [est("n1", 2.5, 36.0, weight=1.0), est("n2", 1.6, 25.0, weight=1.0)]
    found = solve(clean + noisy, 30, 10)
    assert found.phase_deg == pytest.approx(30.0, abs=0.2)
    assert found.time_ns == pytest.approx(2.0, abs=0.02)


def test_an_aircraft_counts_by_its_messages_and_their_coherence() -> None:
    """Weight = messages x coherence squared: many clean messages beat a few weak ones."""
    clean, weak = _Heard(), _Heard()
    for _ in range(40):
        clean.n, clean.coherence = clean.n + 1, clean.coherence + 0.95
    for _ in range(8):
        weak.n, weak.coherence = weak.n + 1, weak.coherence + 0.65
    print(f"\n  weight: 40 messages at 0.95 -> {clean.weight:.1f}, 8 at 0.65 -> {weak.weight:.1f}")
    assert clean.weight == pytest.approx(40 * 0.95**2)
    assert weak.weight == pytest.approx(8 * 0.65**2)
    assert clean.weight > 10 * weak.weight


def test_phase_is_averaged_across_the_wrap() -> None:
    assert circular_mean([179.0, -179.0], [1.0, 1.0]) == pytest.approx(180.0, abs=1e-9) or (
        circular_mean([179.0, -179.0], [1.0, 1.0]) == pytest.approx(-180.0, abs=1e-9)
    )
    found = solve([est("a", 0, 178), est("b", 0, -178), est("c", 0, 179)], 30, 10)
    assert abs(wrap(found.phase_deg - 180)) < 1.0 and found.left_out == ()
    assert weighted_median([1, 2, 10], [1, 1, 5]) == 10


def test_solver_needs_every_antenna_position() -> None:
    streams = (StreamConfig("rx1", Path("a"), position=ROOF), StreamConfig("rx2", Path("b")))
    cfg = DriftConfig("rx1", streams, ORD, DriftSettings(method="solve_offsets"))
    with pytest.raises(DriftConfigError, match="needs positions: rx2"):
        make_method(cfg)


def test_position_in_the_config(tmp_path: Path) -> None:
    write_sim(SimConfig(seconds=1.0, positions=(ROOF, from_enu((3, 0, 0), ROOF))), tmp_path)
    toml = tmp_path / "drift.toml"
    cfg = load_config(toml)
    assert cfg.streams[0].position == pytest.approx(ROOF, abs=1e-6)
    assert cfg.settings.ground_alt_m == 200.0
    text = toml.read_text()
    toml.write_text(text.replace("[drift]", '[drift]\nmethod = "solve_offsets"'))
    assert load_config(toml).settings.method == "solve_offsets"
    lines = [x for x in text.splitlines() if not x.startswith("position") or "rx2" in x]
    toml.write_text("\n".join(lines).replace("[drift]", '[drift]\nmethod = "solve_offsets"'))
    with pytest.raises(DriftConfigError, match="needs a position for every stream"):
        load_config(toml)
    toml.write_text(text.replace("position = [", "position = [1.0, ", 1))
    with pytest.raises(DriftConfigError, match=r"position must be \[lat, lon, height_m\]"):
        load_config(toml)


# ---------------------------------------------------------------- from measurements (no readsb)


def parked(k: int) -> tuple[float, float]:
    """Six aircraft on a ring about 500 m around the roof, in different directions."""
    return ROOF[0] + 0.0045 * math.cos(1.05 * k), ROOF[1] + 0.006 * math.sin(1.05 * k)


def test_offsets_from_measurements_with_a_reflection_and_another_receiver() -> None:
    """Measurements made from exact geometry plus known offsets, fed straight into the solver.
    rx3 hears aircraft 4 through a reflection (1.5 m longer path); rx4 is on another receiver."""
    antennas = {
        "rx1": ROOF,
        "rx2": from_enu((3.0, 0.0, 0.0), ROOF),
        "rx3": from_enu((0.0, 2.0, 1.0), ROOF),
        "rx4": from_enu((-3.0, 2.0, 0.0), ROOF),
    }
    offsets = {"rx2": (2.5, 40.0), "rx3": (-1.2, -100.0), "rx4": (4.0, 120.0)}
    streams = tuple(
        StreamConfig(n, Path(n), position=p, sync_group="box2" if n == "rx4" else "main")
        for n, p in antennas.items()
    )
    settings = DriftSettings(
        method="solve_offsets", window_s=10, min_stop_s=4, ground_alt_m=200.0, align="arrival_time"
    )
    method = make_method(DriftConfig("rx1", streams, ORD, settings))
    enu = {n: to_enu(p, ROOF) for n, p in antennas.items()}
    reports = []
    for t in range(60):
        for k in range(6):
            lat, lon = parked(k)
            place = to_enu((lat, lon, 200.0), ROOF)
            found = {}
            for n in offsets:
                path = distance(place, enu[n]) - distance(place, enu["rx1"])
                if n == "rx3" and k == 4:
                    path += 1.5  # the reflection
                ns, deg = offsets[n]
                found[n] = Difference(
                    wrap(-360 * path / WAVELENGTH_M + deg), 0.0, path / 0.299792458 + ns, 0.9
                )
            frame = surface_position_stopped(0xDE0200 + k, lat, lon, odd=bool(t % 2))
            msg = Message(t + k / 10, f"{0xDE0200 + k:06x}", bytes.fromhex(frame), found)
            reports += method.add(msg)
    reports += method.finish(60.0)
    last = {r.stream: r for r in reports if r.start == 50.0}
    for n, (ns, deg) in offsets.items():
        r = last[n]
        same_clock = n != "rx4"
        show(f"{n} phase offset", r.phase_deg, deg, "deg")
        show(f"{n} time offset", r.time_ns, ns if same_clock else None, "ns")
        # positions come from the aircraft's own (rounded) broadcasts: about a metre, a few degrees
        assert r.phase_deg == pytest.approx(deg, abs=4.0)
        assert r.confidence == "ok"
        if same_clock:
            assert r.time_ns == pytest.approx(ns, abs=0.1)
        else:
            assert r.time_ns is None  # another receiver: taken in by clock sync
    assert last["rx3"].left_out == ("de0204/1",) and last["rx3"].planes == 5
    assert last["rx2"].left_out == () and last["rx2"].planes == 6
    assert isinstance(method, SolveOffsets) and not method.estimates("rx2") == []


# ---------------------------------------------------------------- from simulated IQ (readsb)


def layout() -> dict[str, tuple[tuple[float, float, float], SimClock]]:
    """Five antennas on one roof: rx1-rx4 on the first receiver, rx5 on a second one that started
    1.5 ms late and runs 20 ppm fast. Each has its own cable and electronics."""
    box2 = {"box": "box2", "start_offset_s": 0.0015, "rate_ppm": 20.0}
    return {
        "rx1": (ROOF, PERFECT),
        "rx2": (from_enu((3.0, 0.0, 0.0), ROOF), SimClock(cable_ns=2.5, phase_deg=40.0)),
        "rx3": (from_enu((0.0, 2.0, 1.0), ROOF), SimClock(cable_ns=-1.2, phase_deg=-100.0)),
        "rx4": (from_enu((-3.0, 2.0, 0.0), ROOF), SimClock(cable_ns=4.0, phase_deg=120.0)),
        "rx5": (from_enu((1.5, -2.5, 0.5), ROOF), SimClock(**box2, cable_ns=1.0, phase_deg=-60.0)),  # type: ignore[arg-type]
    }


def simulate(out: Path, drifts: dict[str, AddedDrift], method: str) -> Path:
    shutil.rmtree(out, ignore_errors=True)
    names = list(layout())
    cfg = SimConfig(
        tuple(drifts.get(n, NO_DRIFT) for n in names),
        seconds=40.0,
        clocks=tuple(c for _, c in layout().values()),
        positions=tuple(p for p, _ in layout().values()),
    )
    write_sim(cfg, out)
    toml = out / "drift.toml"
    toml.write_text(toml.read_text().replace("[drift]", f'[drift]\nmethod = "{method}"'))
    return toml


def run(toml: Path, out: Path) -> tuple[str, dict[str, dict]]:
    res = CliRunner().invoke(app, ["drift", "run", str(toml), "--out", str(out)])
    assert res.exit_code == 0, res.output
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    return res.output, {r["stream"]: r for r in rows if r["start"] == 30.0}


def test_offsets_from_simulated_iq(tmp_path: Path) -> None:
    need_readsb()
    toml = simulate(tmp_path / "sim", {}, "solve_offsets")
    _, last = run(toml, tmp_path / "r.jsonl")
    truth = json.loads((tmp_path / "sim/truth.json").read_text())["offsets_vs_rx1"]
    for n in ("rx2", "rx3", "rx4"):
        show(f"{n} phase offset", last[n]["phase_deg"], truth[n]["phase_deg"], "deg")
        show(f"{n} time offset", last[n]["time_ns"], truth[n]["time_ns"], "ns")
        assert last[n]["phase_deg"] == pytest.approx(truth[n]["phase_deg"], abs=3.0)
        assert last[n]["time_ns"] == pytest.approx(truth[n]["time_ns"], abs=0.6)


def test_parts_1_to_4_together(tmp_path: Path) -> None:
    """Part 1: the simulator makes five antennas on two receivers, each receiver with its own
    clock and each antenna with its own cable, electronics and place on the roof.
    Part 2: clock sync lines the second receiver up from the messages both heard.
    Part 3: five antennas at once, each judged on its own.
    Part 4: the offset solver finds each antenna's time and phase offset from the parked aircraft.
    Then, on the same layout with drift added to rx3 and rx5, the drift detector flags exactly
    those two."""
    need_readsb()

    # parts 1, 2, 3 and 4: offsets
    toml = simulate(tmp_path / "offsets", {}, "solve_offsets")
    output, last = run(toml, tmp_path / "offsets.jsonl")
    truth = json.loads((tmp_path / "offsets/truth.json").read_text())
    clock = load_config(toml)  # rx5 is in its own sync group, lined up by arrival time
    assert [s.sync_group for s in clock.streams] == ["main"] * 4 + ["box2"]
    print("\n  " + next(x for x in output.splitlines() if x.startswith("clock box2")))
    assert "clock box2: +1500.0" in output and "+20.00" in output  # part 2
    for n, t in truth["offsets_vs_rx1"].items():
        r = last[n]
        other = n == "rx5"
        show(f"{n} phase offset", r["phase_deg"], t["phase_deg"], "deg")
        show(f"{n} time offset", r.get("time_ns"), None if other else t["time_ns"], "ns")
        assert r["confidence"] == "ok" and r["planes"] == 4  # part 3: every antenna on its own
        assert r["phase_deg"] == pytest.approx(t["phase_deg"], abs=3.0)  # part 4
        if other:
            assert "time_ns" not in r  # its delay was taken in by clock sync (part 2)
        else:
            assert r["time_ns"] == pytest.approx(t["time_ns"], abs=0.6)

    # the same layout, now drifting on rx3 (phase) and on rx5, the other receiver (gain)
    drifts = {"rx3": AddedDrift(phase_deg_per_min=30.0), "rx5": AddedDrift(gain_db_per_min=2.4)}
    toml = simulate(tmp_path / "drift", drifts, "stopped_planes")
    _, last = run(toml, tmp_path / "drift.jsonl")
    flagged = {n: tuple(r.get("alerts", ())) for n, r in last.items() if r.get("alerts")}
    print(f"\n  drift flagged: {flagged}")
    show("rx3 phase drift", last["rx3"]["phase_deg"], 15.0, "deg")
    show("rx5 gain drift", last["rx5"]["gain_db"], 1.2, "dB")
    assert flagged == {"rx3": ("phase",), "rx5": ("gain",)}
    assert last["rx3"]["phase_deg"] == pytest.approx(15.0, abs=1.5)
    assert last["rx5"]["gain_db"] == pytest.approx(1.2, abs=0.1)


# ---------------------------------------------------------------- a wrong antenna position

LOOP = (41.8781, -87.6298, 200.0)  # downtown Chicago, about 25 km from O'Hare
MDW = (41.7868, -87.7522)  # Midway: south-west of downtown, while O'Hare is north-west
LAYOUT = {
    "rx1": (0.0, 0.0, 0.0),
    "rx2": (3.0, 0.0, 0.0),
    "rx3": (0.0, 2.0, 1.0),
    "rx4": (-3.0, 2.0, 0.0),
}
OFFSETS = {"rx2": (2.5, 40.0), "rx3": (-1.2, -100.0), "rx4": (4.0, 120.0)}
Place3 = tuple[float, float, float]


def parked_at(two_airports: bool) -> list[tuple[float, float]]:
    """Six parked aircraft: all at O'Hare, or three at O'Hare and three at Midway."""
    if not two_airports:
        return [
            (ORD[0] + 0.0045 * math.cos(1.05 * k), ORD[1] + 0.006 * math.sin(1.05 * k))
            for k in range(6)
        ]
    ohare = [
        (ORD[0] + 0.0045 * math.cos(2.1 * k), ORD[1] + 0.006 * math.sin(2.1 * k)) for k in range(3)
    ]
    midway = [
        (MDW[0] + 0.004 * math.cos(2.1 * k + 1), MDW[1] + 0.005 * math.sin(2.1 * k + 1))
        for k in range(3)
    ]
    return ohare + midway


def solved(true_place: Place3, config_place: Place3, two_airports: bool = False) -> dict:
    """Antennas really around ``true_place``, typed into the config around ``config_place``;
    six parked aircraft (``parked_at``). The last report per antenna."""
    true = {n: to_enu(from_enu(e, true_place), true_place) for n, e in LAYOUT.items()}
    streams = tuple(
        StreamConfig(n, Path(n), position=from_enu(e, config_place)) for n, e in LAYOUT.items()
    )
    settings = DriftSettings(method="solve_offsets", window_s=10, min_stop_s=4, ground_alt_m=200.0)
    method = make_method(DriftConfig("rx1", streams, (41.88, -87.80), settings))
    reports = []
    for t in range(60):
        for k, (lat, lon) in enumerate(parked_at(two_airports)):
            place = to_enu((lat, lon, 200.0), true_place)
            found = {}
            for n, (ns, deg) in OFFSETS.items():
                path = distance(place, true[n]) - distance(place, true["rx1"])
                found[n] = Difference(
                    wrap(-360 * path / WAVELENGTH_M + deg), 0.0, path / 0.299792458 + ns, 0.9
                )
            frame = surface_position_stopped(0xDE0300 + k, lat, lon, odd=bool(t % 2))
            icao = f"{0xDE0300 + k:06x}"
            reports += method.add(Message(t + k / 10, icao, bytes.fromhex(frame), found))
    reports += method.finish(60.0)
    return {r.stream: r for r in reports if r.start == 50.0}


def test_a_wrong_antenna_position_is_not_reported_as_ok() -> None:
    """The antennas are downtown. With their real positions the offsets come out right; with the
    positions typed in at O'Hare (25 km off, among the parked aircraft) every antenna says "low:
    check the antenna positions" instead of giving a wrong answer as if it were right."""
    right = solved(LOOP, LOOP)
    wrong = solved(LOOP, (ORD[0], ORD[1], 215.0))
    for n, (ns, deg) in OFFSETS.items():
        r, w = right[n], wrong[n]
        show(f"{n} phase, right position", r.phase_deg, deg, "deg")
        show(f"{n} phase, position 25 km off", w.phase_deg, deg, "deg")
        print(f"  {n} with the wrong position: {w.confidence}, {w.reason}")
        assert r.confidence == "ok" and r.reason is None
        assert r.phase_deg == pytest.approx(deg, abs=1.0)
        assert r.time_ns == pytest.approx(ns, abs=0.1)
        assert w.confidence == "low" and "check the antenna positions" in (w.reason or "")


@pytest.mark.parametrize("metres", [1000.0, 3000.0])
def test_a_position_off_by_kilometres_shows_only_with_aircraft_in_several_directions(
    metres: float,
) -> None:
    """Seen from downtown, every aircraft at O'Hare is in nearly the same direction. A position
    a few km off turns that direction for all of them alike, so they agree on a wrong answer and
    nothing in the data can tell: the positions have to be right to begin with. With aircraft at
    O'Hare and at Midway (two directions) the two airports disagree, and the answer is "low"."""
    off = from_enu((metres, 0.0, 0.0), LOOP)
    one, two = solved(LOOP, off), solved(LOOP, off, two_airports=True)
    for n, (_, deg) in OFFSETS.items():
        err = wrap((one[n].phase_deg or 0.0) - deg)
        print(
            f"\n  {metres:g} m off, {n}: one airport {one[n].confidence} ({err:+.1f} deg wrong);"
            f" two airports {two[n].confidence}, {two[n].reason}"
        )
        assert one[n].confidence == "ok" and abs(err) > 10  # wrong, and it cannot tell
    flagged = [n for n in OFFSETS if two[n].confidence == "low"]
    assert len(flagged) >= 2  # most antennas flagged; one can line up by chance (see the doc)
    assert all("check the antenna positions" in (two[n].reason or "") for n in flagged)


def test_correct_positions_stay_ok_with_aircraft_at_two_airports() -> None:
    got = solved(LOOP, LOOP, two_airports=True)
    for n, (ns, deg) in OFFSETS.items():
        assert got[n].confidence == "ok", got[n].reason
        assert got[n].phase_deg == pytest.approx(deg, abs=1.0)
        assert got[n].time_ns == pytest.approx(ns, abs=0.1)


def test_aircraft_far_apart_in_time_are_flagged() -> None:
    """Phases agree but times scatter by several ns (a wrong height, say): "low", not "ok"."""
    streams = tuple(StreamConfig(n, Path(n), position=ROOF) for n in ("rx1", "rx2"))
    method = make_method(DriftConfig("rx1", streams, ORD, DriftSettings(method="solve_offsets")))
    assert isinstance(method, SolveOffsets)
    times = [0.0, 4.0, -4.0, 5.0, -5.0, 0.5]
    found = [est(f"p{k}", ns, 47.0) for k, ns in enumerate(times)]
    reason = method._doubt(found, solve(found, 30, 10), same_clock=True)
    print(f"\n  times {times} ns: {reason}")
    assert reason == "aircraft 4.1 ns apart: check the antenna positions"  # median of |t - 0.08|
    assert method._doubt(found, solve(found, 30, 10), same_clock=False) is None  # time not used
