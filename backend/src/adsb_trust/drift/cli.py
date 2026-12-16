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
