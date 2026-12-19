"""Clock sync between receivers that do not share a clock (drift/align.py).

Every test prints what it found next to the true answer; run with ``-s`` to see them:

    uv run pytest -s -q tests/drift/test_align.py
"""

import json
from pathlib import Path

import numpy as np
import pytest
from helpers import need_readsb
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift.align import (
    AlignSettings,
    ClockSyncError,
    ClockTracker,
    first_lock,
    fit_clock,
)
from adsb_trust.drift.config import AddedDrift, DriftConfigError, load_config
from adsb_trust.drift.decode import Heard
from adsb_trust.drift.measure import MeasureStats, messages
from adsb_trust.drift.simulate import NO_DRIFT, PERFECT, SimClock, SimConfig, write_sim

RATE = 2.4e6


def show(what: str, found: float, truth: float, unit: str) -> None:
    print(f"\n  {what:<32} found {found:+14.4f} {unit:<4} truth {truth:+14.4f} {unit}")


def traffic(
    seconds: float, offset_s: float, ppm: float, *, jitter_ns: float = 40.0, seed: int = 0
) -> tuple[list[Heard], list[Heard]]:
    """What two boxes decode from the same broadcasts: a few aircraft repeating the same bytes.

    Box B's file has sample ``offset + (1 + ppm/1e6) * a`` where box A has sample ``a``.
    """
    rng = np.random.default_rng(seed)
    a, b = [], []
    t = 0.01
    while t < seconds:
        payload = bytes([0x8D, int(rng.integers(0, 6))]) + b"\0" * 12  # 6 look-alike messages
        x = t * RATE + rng.normal(0, jitter_ns * 1e-9 * RATE)
        y = offset_s * RATE + (1 + ppm * 1e-6) * t * RATE + rng.normal(0, jitter_ns * 1e-9 * RATE)
        a.append(Heard(x, payload))
        if rng.random() > 0.1:  # box B misses one in ten
            b.append(Heard(y, payload))
        t += float(rng.uniform(0.005, 0.05))
    return a, b


def feed(tracker: ClockTracker, a: list[Heard], b: list[Heard], step_s: float = 0.1) -> None:
    """In 0.1 s pieces, as the decoders deliver them."""
    end = max(h.sample for h in a + b)
    at = 0.0
    while at <= end:
        nxt = at + step_s * RATE
        tracker.add([h for h in a if at <= h.sample < nxt], [h for h in b if at <= h.sample < nxt])
        at = nxt


# ---------------------------------------------------------------- the fit


def test_fit_recovers_offset_and_rate() -> None:
    rng = np.random.default_rng(1)
    a = np.sort(rng.uniform(0, 60, 800)) * RATE
    b = 0.0015 * RATE + (1 + 20e-6) * a + rng.normal(0, 40e-9 * RATE, a.size)
    b[::20] += rng.choice([-1, 1], b[::20].size) * 0.003 * RATE  # 5% wrong pairs, 3 ms off
    fit = fit_clock(list(zip(a, b, strict=True)))
    show("offset", fit.offset_us, 1500.0, "us")
    show("rate", fit.ppm, 20.0, "ppm")
    assert fit.offset_us == pytest.approx(1500.0, abs=0.01)
    assert fit.ppm == pytest.approx(20.0, abs=0.005)
    assert fit.pairs == pytest.approx(760, abs=5)  # the wrong ones were dropped
    assert fit.rms_ns == pytest.approx(40, abs=5)


def test_short_stretch_fits_the_offset_only() -> None:
    a = np.linspace(0, 1.0, 50) * RATE  # one second cannot tell an offset from a rate
    fit = fit_clock([(x, 1000 + x * (1 + 50e-6)) for x in a])
    assert fit.ratio == 1.0 and fit.span_s < 2.0
    assert fit.offset == pytest.approx(1000 + 50e-6 * 0.5 * RATE, abs=1)


def test_too_few_or_scattered_pairs_give_no_clock() -> None:
    with pytest.raises(ClockSyncError, match="need at least 2"):
        fit_clock([(1.0, 2.0)])
    with pytest.raises(ClockSyncError, match="one line"):
        fit_clock([(0.0, 0.0), (RATE, 1e6), (2 * RATE, -5e6)], outlier_ns=1.0)


# ---------------------------------------------------------------- finding the pairs


def test_first_lock_is_not_fooled_by_repeated_messages() -> None:
    a, b = traffic(0.3, offset_s=0.0015, ppm=0.0, jitter_ns=0.0)
    pairs = first_lock(a, b, search_s=1.0)
    diffs = {round((y - x) / RATE * 1e6, 3) for x, y in pairs}
    print(f"\n  first lock: {len(pairs)} pairs, b - a = {sorted(diffs)} us (truth 1500.0)")
    assert len(pairs) >= 3 and diffs == {1500.0}


def test_first_lock_with_nothing_in_common() -> None:
    a = [Heard(100.0, b"\x8d\x01")]
    assert first_lock(a, [Heard(200.0, b"\x8d\x02")], 1.0) == []
    assert first_lock(a, [Heard(100.0 + 2 * RATE, b"\x8d\x01")], 1.0) == []  # too far apart


@pytest.mark.parametrize(
    ("offset_ms", "ppm"), [(1.5, 20.0), (-250.0, -35.0), (0.0, 0.0), (800.0, 90.0)]
)
def test_tracker_follows_another_box(offset_ms: float, ppm: float) -> None:
    a, b = traffic(30.0, offset_s=offset_ms / 1000, ppm=ppm)
    tracker = ClockTracker()
    feed(tracker, a, b)
    fit = tracker.fit
    assert fit is not None and tracker.ready
    show(f"offset ({offset_ms:g} ms box)", fit.offset_us, offset_ms * 1000, "us")
    show(f"rate ({ppm:g} ppm box)", fit.ppm, ppm, "ppm")
    assert fit.offset_us == pytest.approx(offset_ms * 1000, abs=0.05)
    assert fit.ppm == pytest.approx(ppm, abs=0.01)
    assert fit.span_s > 25  # it kept pairing to the end, not only at the start


def test_tracker_follows_a_clock_that_changes() -> None:
    """Warming up: the box runs 10 ppm fast for 20 s, then 12 ppm; only the newest pairs count."""
    a1, b1 = traffic(20.0, offset_s=0.002, ppm=10.0, seed=2)
    end_b = 0.002 * RATE + (1 + 10e-6) * 20.0 * RATE
    a2, b2 = traffic(20.0, offset_s=0.0, ppm=12.0, seed=3)
    a2 = [Heard(h.sample + 20.0 * RATE, h.payload) for h in a2]
    b2 = [Heard(h.sample + end_b, h.payload) for h in b2]
    tracker = ClockTracker(AlignSettings(span_s=8.0))
    feed(tracker, a1 + a2, b1 + b2)
    assert tracker.fit is not None
    show("rate after the change", tracker.fit.ppm, 12.0, "ppm")
    assert tracker.fit.ppm == pytest.approx(12.0, abs=0.05)


def test_tracker_waits_until_it_has_enough_pairs() -> None:
    a, b = traffic(0.2, offset_s=0.001, ppm=0.0)
    tracker = ClockTracker(AlignSettings(min_pairs=1000))
    feed(tracker, a, b)
    assert tracker.fit is not None and not tracker.ready
    empty = ClockTracker()
    empty.add([], [])
    assert empty.fit is None and not empty.ready


# ---------------------------------------------------------------- config


def test_align_setting(tmp_path: Path) -> None:
    write_sim(SimConfig(seconds=1.0, clocks=(PERFECT, SimClock("box2", rate_ppm=5.0))), tmp_path)
    toml = tmp_path / "drift.toml"
    assert load_config(toml).settings.align == "arrival_time"
    toml.write_text(toml.read_text().replace('"arrival_time"', '"magic"'))
    with pytest.raises(DriftConfigError, match="align must be one of"):
        load_config(toml)


# ---------------------------------------------------------------- end to end (readsb)


def three_antennas(tmp_path: Path) -> tuple[Path, dict[str, AddedDrift]]:
    """rx1 and rx2 on one receiver, rx3 on a second one that started 1.5 ms late and runs 20 ppm
    fast. rx2 and rx3 drift by different known amounts."""
    drifts = {
        "rx2": AddedDrift(phase_deg_per_min=-24.0, gain_db_per_min=0.3),
        "rx3": AddedDrift(phase_deg_per_min=30.0, gain_db_per_min=0.5),
    }
    clocks = (PERFECT, PERFECT, SimClock("box2", start_offset_s=0.0015, rate_ppm=20.0))
    cfg = SimConfig((NO_DRIFT, drifts["rx2"], drifts["rx3"]), seconds=40.0, clocks=clocks)
    write_sim(cfg, tmp_path)
    return tmp_path / "drift.toml", drifts


def test_two_receivers_are_lined_up_and_both_drifts_found(tmp_path: Path) -> None:
    need_readsb()
    toml, drifts = three_antennas(tmp_path)
    out = tmp_path / "report.jsonl"
    res = CliRunner().invoke(app, ["drift", "run", str(toml), "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "clock box2: +1500.0" in res.output

    rows = [json.loads(x) for x in out.read_text().splitlines()]
    last = {r["stream"]: r for r in rows if r["start"] == 30.0}
    # drift is measured from the middle of the first window (5 s) to the middle of the last (35 s)
    minutes = 30 / 60
    for name, d in drifts.items():
        r = last[name]
        show(f"{name} phase drift", r["phase_deg"], d.phase_deg_per_min * minutes, "deg")
        show(f"{name} gain drift", r["gain_db"], d.gain_db_per_min * minutes, "dB")
        assert r["planes"] == 4 and r["confidence"] == "ok"
        assert r["phase_deg"] == pytest.approx(d.phase_deg_per_min * minutes, abs=1.5)
        assert r["gain_db"] == pytest.approx(d.gain_db_per_min * minutes, abs=0.05)


def test_clock_found_matches_the_simulated_receiver(tmp_path: Path) -> None:
    need_readsb()
    toml, _ = three_antennas(tmp_path)
    stats = MeasureStats()
    measured = [m for m in messages(load_config(toml), stats) if "rx3" in m.differences]
    fit = stats.clocks["box2"]
    truth = json.loads((tmp_path / "truth.json").read_text())["config"]["clocks"][2]
    show("box2 start offset", fit.offset_us, truth["start_offset_s"] * 1e6, "us")
    show("box2 sample clock", fit.ppm, truth["rate_ppm"], "ppm")
    print(f"\n  {fit.pairs} shared messages over {fit.span_s:.1f} s, {fit.rms_ns:.0f} ns rms")
    assert fit.offset_us == pytest.approx(1500.0, abs=0.05)
    assert fit.ppm == pytest.approx(20.0, abs=0.01)
    assert fit.span_s > 35
    # nearly every message of a parked aircraft is measured on the other receiver too
    assert len(measured) >= 0.95 * stats.measured - stats.unaligned
    times = [m.differences["rx3"].time_ns for m in measured]
    assert float(np.median(np.abs(np.array(times) - np.median(times)))) < 20


def test_steady_time_drift_on_another_receiver_is_taken_for_its_clock(tmp_path: Path) -> None:
    """A delay that grows steadily on another receiver looks exactly like its clock running a
    little fast, so arrival-time sync takes it in: across receivers, the time column only shows
    what the clock fit leaves (see docs/clock-sync.md). Phase and gain are still found."""
    need_readsb()
    drift = AddedDrift(phase_deg_per_min=30.0, gain_db_per_min=0.5, time_ns_per_min=20.0)
    clocks = (PERFECT, SimClock("box2", start_offset_s=0.0015, rate_ppm=20.0))
    write_sim(SimConfig((NO_DRIFT, drift), seconds=40.0, clocks=clocks), tmp_path)
    out = tmp_path / "r.jsonl"
    res = CliRunner().invoke(app, ["drift", "run", str(tmp_path / "drift.toml"), "--out", str(out)])
    assert res.exit_code == 0, res.output
    last = [json.loads(x) for x in out.read_text().splitlines()][-1]
    show("time drift (same box would see)", last["time_ns"], 10.0, "ns")
    show("phase drift", last["phase_deg"], 15.0, "deg")
    assert abs(last["time_ns"]) < 15  # not the 10 ns a shared clock would report reliably
    assert last["phase_deg"] == pytest.approx(15.0, abs=1.5)


def test_without_align_another_receiver_is_still_refused(tmp_path: Path) -> None:
    write_sim(SimConfig(seconds=1.0, clocks=(PERFECT, SimClock("box2", rate_ppm=5.0))), tmp_path)
    toml = tmp_path / "drift.toml"
    toml.write_text(toml.read_text().replace('align = "arrival_time"', ""))
    res = CliRunner().invoke(app, ["drift", "run", str(toml)])
    assert res.exit_code == 2 and 'align = "arrival_time"' in res.output
