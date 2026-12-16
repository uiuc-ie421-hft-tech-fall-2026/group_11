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
    noise_ns: Annotated[
        float, typer.Option(min=0.0, help="Random timing error per message")
    ] = 50.0,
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


@app.command("solve")
def solve_command(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="calibration.toml")],
    out: Annotated[Path | None, typer.Option(help="Write the full report as JSON")] = None,
    truth: Annotated[
        Path | None, typer.Option(exists=True, help="truth.json of simulated data, to compare")
    ] = None,
    position_error: Annotated[
        float, typer.Option(min=0.1, help="Typical error of parked aircraft's positions (m)")
    ] = 10.0,
) -> None:
    """Find the other antennas' positions. Exit code 1 if any antenna has no answer."""
    import json

    from adsb_trust.calib.inputs import CalibError, load_config
    from adsb_trust.calib.run import calibrate, errors_against
    from adsb_trust.calib.solve import SolveOptions

    try:
        cfg = load_config(config)
        captures = {a.name: a.capture.read_bytes() for a in (cfg.reference, *cfg.others)}
        report = calibrate(cfg, captures, SolveOptions(position_sigma_m=position_error))
    except (CalibError, OSError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    if truth is not None:
        errors = errors_against(report, json.loads(truth.read_text("utf-8")))
        for a in report["antennas"]:
            if a["name"] in errors:
                a["error_enu_m"] = errors[a["name"]]
    typer.echo(f"{len(report['parked'])} parked aircraft; metres east, north, up of the reference")
    for a in report["antennas"]:
        if a["status"] == "failed":
            typer.echo(f"{a['name']}: FAILED: {a['reason']}")
            continue
        place = ", ".join(
            f"{v:.1f} +/- {s:.1f}" for v, s in zip(a["enu_m"], a["sigma_enu_m"], strict=True)
        )
        typer.echo(
            f"{a['name']}: {a['status']}: {place} ({a['aircraft']} aircraft, "
            f"{a['messages']} messages, timing {a['timing_sigma_ns']:.0f} ns)"
            + "".join(f"; {n}" for n in a["notes"])
        )
        if "error_enu_m" in a:
            typer.echo(f"    true error: {a['error_enu_m']}")
    if out is not None:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", "utf-8")
    if any(a["status"] == "failed" for a in report["antennas"]):
        raise typer.Exit(1)


@app.command("timing")
def timing_command(
    recording: Annotated[
        Path, typer.Argument(exists=True, file_okay=False, help="Folder from adsbt iq synth")
    ],
    capture: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="Beast output of the decoder")
    ],
) -> None:
    """Measure how precisely a decoder stamps messages, on synthetic IQ."""
    from adsb_trust.calib.timing import timing_errors
    from adsb_trust.wire.beast import BeastReader

    try:
        r = timing_errors(recording / "truth.jsonl", BeastReader().feed(capture.read_bytes()))
    except (OSError, ValueError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    typer.echo(
        f"{len(r.errors_s)} of {r.sent} messages decoded: delay {r.delay_s * 1e9:.0f} ns, "
        f"scatter {r.scatter_s * 1e9:.0f} ns"
    )


@app.command("study")
def study_command(
    runs: Annotated[int, typer.Option(min=1, help="Simulations per case")] = 10,
    only: Annotated[str, typer.Option(help="Only cases containing this text")] = "",
) -> None:
    """Simulated accuracy for different layouts, as a Markdown table. Slow: seconds per run."""
    from adsb_trust.calib.study import CASES, HEADER, line, run_case

    chosen = {n: b for n, b in CASES.items() if only in n}
    if not chosen:
        raise typer.BadParameter(f"no case contains {only!r}")
    typer.echo(HEADER)
    for name, build in chosen.items():
        typer.echo(line(run_case(name, build, range(runs))))
