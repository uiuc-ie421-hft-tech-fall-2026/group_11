"""``adsbt geometry ...``: measure the antennas against aircraft (Phase 16).

Sources: none needed (command line only).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(help="Antenna geometry from aircraft signals.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Antenna geometry (Phase 16)."""


@app.command("sim")
def sim_command(
    out: Annotated[Path, typer.Argument(help="Folder for the recordings")],
    planes: int = 6,
    seconds: float = 30.0,
    seed: int = 0,
) -> None:
    """Write made-up IQ from two antennas 3 m apart hearing aircraft around them."""
    from adsb_trust.geometry.simulate import GeoSimConfig, write_geo_sim

    write_geo_sim(GeoSimConfig(planes=planes, seconds=seconds, seed=seed), out)
    typer.echo(f"wrote {out}; config {out / 'drift.toml'}, answer {out / 'truth.json'}")


@app.command("measure")
def measure_command(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="drift.toml")],
    out: Annotated[Path, typer.Option(help="One JSON line per message and stream")] = Path(
        "geometry.jsonl"
    ),
) -> None:
    """Phase, gain and time differences of every message, with the aircraft's position."""
    import json
    import time

    from adsb_trust.drift.config import load_config
    from adsb_trust.drift.decode import DecoderError
    from adsb_trust.drift.measure import MeasureStats
    from adsb_trust.geometry.measure import GOOD_COHERENCE, Summary, measure

    stats, summary = MeasureStats(), Summary()
    started = time.monotonic()  # only for the speed in the summary; never in the output
    try:
        cfg = load_config(config)
        with out.open("w", encoding="utf-8") as f:
            for row in measure(cfg, stats):
                summary.add(row)
                f.write(json.dumps(row) + "\n")
    except (ValueError, KeyError, OSError, DecoderError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    took = max(time.monotonic() - started, 1e-9)

    def share(n: int) -> str:
        return f"{100 * n / summary.rows:.0f}%" if summary.rows else "-"

    typer.echo(
        f"{stats.seconds:.1f} s of IQ in {took:.1f} s ({stats.seconds / took:.2f}x real time); "
        f"{stats.messages} messages, {stats.measured} measured, {stats.too_late} came too late; "
        f"{summary.rows} rows from {len(summary.aircraft)} aircraft, {share(summary.located)} "
        f"with a position ({share(summary.own)} their own), {share(summary.coherent)} with "
        f"coherence >= {GOOD_COHERENCE}",
        err=True,
    )
