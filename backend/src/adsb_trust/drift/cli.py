"""``adsbt drift ...``: calibration drift between IQ streams.

Sources: none needed (command line only).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated

import typer

if TYPE_CHECKING:
    from adsb_trust.drift.measure import MeasureStats
    from adsb_trust.drift.track import Report

app = typer.Typer(help="Calibration drift between IQ streams.", no_args_is_help=True)


HEADER = f"{'window (s)':>13} {'stream':<8}{'phase':>9}{'gain':>10}{'time':>10}  planes  notes"


def _clocks(stats: MeasureStats) -> None:
    """What clock sync found for each other receiver."""
    for group, f in sorted(stats.clocks.items()):
        typer.echo(
            f"clock {group}: {f.offset_us:+.3f} us, {f.ppm:+.4f} ppm "
            f"({f.pairs} shared messages over {f.span_s:.0f} s, {f.rms_ns:.0f} ns rms)",
            err=True,
        )
    if stats.unaligned:
        typer.echo(f"{stats.unaligned} messages came before a clock was known", err=True)


def _line(r: Report) -> str:
    """One row of the table; unknown values are shown as a dash."""
    values = [
        "-".rjust(width) if v is None else f"{v:+.{digits}f} {unit}".rjust(width)
        for v, digits, unit, width in (
            (r.phase_deg, 1, "deg", 10),
            (r.gain_db, 2, "dB", 9),
            (r.time_ns, 1, "ns", 10),
        )
    ]
    notes = [f"DRIFT: {', '.join(r.alerts)}"] if r.alerts else []
    notes += [r.reason] if r.reason else []
    notes += [f"left out: {', '.join(r.left_out)}"] if r.left_out else []
    span = f"{r.start:g}-{r.end:g}"
    return f"{span:>13} {r.stream:<8}{''.join(values)}  {r.planes:>6}  {'; '.join(notes)}".rstrip()


@app.callback()
def main() -> None:
    """Calibration drift between IQ streams."""


@app.command("sim")
def sim_command(
    out: Annotated[Path, typer.Argument(help="Output folder", file_okay=False)],
    seconds: Annotated[float, typer.Option(min=1.0)] = 60.0,
    planes: Annotated[int, typer.Option(min=1, help="Parked aircraft")] = 4,
    antennas: Annotated[int, typer.Option(min=2)] = 2,
    phase: Annotated[float, typer.Option(help="Drift of the last antenna, degrees/min")] = 30.0,
    gain: Annotated[float, typer.Option(help="... dB/min")] = 0.5,
    time: Annotated[float, typer.Option(help="... ns/min")] = 20.0,
    seed: Annotated[int, typer.Option(min=0)] = 0,
    start_offset: Annotated[
        float,
        typer.Option(help="Last antenna on a second receiver that started this many ms later"),
    ] = 0.0,
    ppm: Annotated[
        float, typer.Option(help="... whose sample clock runs this many ppm fast")
    ] = 0.0,
    lo: Annotated[float, typer.Option(help="... and that tunes this many Hz above 1090 MHz")] = 0.0,
    cable: Annotated[float, typer.Option(help="Extra cable delay of the last antenna, ns")] = 0.0,
) -> None:
    """Write IQ from several made-up antennas, the last of which drifts by a known amount.

    With --start-offset, --ppm or --lo the last antenna is on a second receiver (sync_group
    "box2"), and drift.toml turns on clock sync (align = "arrival_time") to compare it.
    """
    from adsb_trust.drift.config import AddedDrift
    from adsb_trust.drift.simulate import NO_DRIFT, PERFECT, SimClock, SimConfig, write_sim

    drifts = (NO_DRIFT,) * (antennas - 1) + (AddedDrift(phase, gain, time),)
    box = "box2" if (start_offset, ppm, lo) != (0.0, 0.0, 0.0) else PERFECT.box
    last = SimClock(box, start_offset / 1000, ppm, lo, cable)
    clocks = (PERFECT,) * (antennas - 1) + (last,)
    write_sim(SimConfig(drifts, planes, seconds, seed=seed, clocks=clocks), out)
    note = f"; last antenna on {box}" if box != PERFECT.box else ""
    typer.echo(
        f"wrote {out}: {antennas} antennas, {seconds:g} s{note}; config {out / 'drift.toml'}"
    )


@app.command("measure")
def measure_command(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="drift.toml")],
    out: Annotated[Path, typer.Option(help="One JSON line per message")] = Path("measured.jsonl"),
) -> None:
    """Write phase, gain and time differences for every message of aircraft standing still."""
    import json
    from dataclasses import asdict

    from adsb_trust.drift.config import load_config
    from adsb_trust.drift.decode import DecoderError
    from adsb_trust.drift.measure import MeasureStats, messages
    from adsb_trust.drift.stops import StopFinder

    stats = MeasureStats()
    try:
        cfg = load_config(config)
        finder = StopFinder(cfg.location, cfg.settings.min_stop_s, cfg.settings.max_move_m)
        stops: set[str] = set()
        with out.open("w", encoding="utf-8") as f:
            for m in messages(cfg, stats):
                for r in finder.add(m):
                    stops.add(r.stop)
                    for name, d in r.message.differences.items():
                        row = {"t": round(r.message.t, 6), "stop": r.stop, "stream": name}
                        row |= {k: round(v, 3) for k, v in asdict(d).items()}
                        f.write(json.dumps(row) + "\n")
    except (ValueError, KeyError, OSError, DecoderError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    typer.echo(
        f"{stats.seconds:.1f} s, {stats.messages} messages, {stats.measured} from aircraft on the "
        f"ground, {len(stops)} stops; {stats.too_late} came too late",
        err=True,
    )
    _clocks(stats)


@app.command("run")
def run_command(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="drift.toml")],
    out: Annotated[
        Path | None, typer.Option(help="Also write the report here, one JSON line per window")
    ] = None,
    speed: Annotated[
        float | None,
        typer.Option(min=0, help="For files: 1 = as if live (for the globe), 0 = fastest"),
    ] = None,
) -> None:
    """Report how far each stream's phase, gain and time have drifted, window by window."""
    import contextlib
    import json
    import signal
    from dataclasses import asdict

    from adsb_trust.drift.config import load_config
    from adsb_trust.drift.decode import DecoderError
    from adsb_trust.drift.measure import MeasureStats, messages
    from adsb_trust.drift.track import make_method

    # stopped by `kill`: end the decoder and the sources too, as with Ctrl-C
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    stats = MeasureStats()
    try:
        cfg = load_config(config)
        method = make_method(cfg)
        if out is not None:
            out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w", encoding="utf-8") if out else contextlib.nullcontext() as file:

            def show(reports: list[Report]) -> None:
                for r in reports:
                    typer.echo(_line(r))
                    if file is not None:
                        row = {
                            k: round(v, 3) if isinstance(v, float) else v
                            for k, v in asdict(r).items()
                            if v is not None and v != ()
                        }
                        file.write(json.dumps(row) + "\n")
                        file.flush()

            typer.echo(HEADER)
            for m in messages(cfg, stats, speed):
                show(method.add(m))
            show(method.finish(stats.seconds))
    except (ValueError, KeyError, OSError, DecoderError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    typer.echo(f"{stats.seconds:.1f} s read, {stats.messages} messages", err=True)
    _clocks(stats)
