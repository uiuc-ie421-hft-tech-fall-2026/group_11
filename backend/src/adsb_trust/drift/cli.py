"""``adsbt drift ...``: calibration drift between IQ streams.

Sources: none needed (command line only).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(help="Calibration drift between IQ streams.", no_args_is_help=True)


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
) -> None:
    """Write IQ from several made-up antennas, the last of which drifts by a known amount."""
    from adsb_trust.drift.config import AddedDrift
    from adsb_trust.drift.simulate import NO_DRIFT, SimConfig, write_sim

    drifts = (NO_DRIFT,) * (antennas - 1) + (AddedDrift(phase, gain, time),)
    write_sim(SimConfig(drifts, planes, seconds, seed=seed), out)
    typer.echo(f"wrote {out}: {antennas} antennas, {seconds:g} s; config {out / 'drift.toml'}")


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
