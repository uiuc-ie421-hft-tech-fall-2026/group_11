"""``adsbt calib ...``: find antenna positions from aircraft parked at the gate.

Sources: none needed (command line only).
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(help="Antenna positions from parked aircraft.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Antenna positions from parked aircraft."""


@app.command("sim")
def sim_command(
    out: Annotated[Path, typer.Argument(help="Output folder", file_okay=False)],
    scenario: Annotated[str, typer.Option(help="airport or downtown")] = "airport",
    seconds: Annotated[float, typer.Option(min=1.0, help="Length of the captures")] = 600.0,
    gates: Annotated[int, typer.Option(min=0, help="Number of parked aircraft")] = 12,
    noise_ns: Annotated[float, typer.Option(min=0.0, help="Timing error per message")] = 100.0,
    shared_clock: Annotated[bool, typer.Option(help="All antennas on one clock")] = False,
    seed: Annotated[int, typer.Option(min=0)] = 0,
) -> None:
    """Write one Beast capture per made-up antenna, and the true answer."""
    from adsb_trust.calib import sim

    try:
        cfg = sim.scenario(scenario, gates=gates, seed=seed)
    except ValueError as e:
        raise typer.BadParameter(str(e)) from e
    cfg = replace(cfg, seconds=seconds, timing_noise_s=noise_ns * 1e-9, shared_clock=shared_clock)
    result = sim.write_sim(cfg, out)
    sizes = ", ".join(f"{a['name']} {a['heard']}" for a in result.truth["antennas"])  # type: ignore[attr-defined]
    typer.echo(f"wrote {out}: {result.truth['messages_sent']} messages sent; heard: {sizes}")
