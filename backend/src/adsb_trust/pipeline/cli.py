"""``adsbt pipeline ...``: show or run IQ source -> (save raw IQ) -> decoder(s)."""

from __future__ import annotations

import signal
import time
from dataclasses import replace
from pathlib import Path
from typing import Annotated

import typer

from adsb_trust.pipeline.commands import build_plan
from adsb_trust.pipeline.config import PipelineConfig, load_pipeline
from adsb_trust.pipeline.run import SourceInfo, describe_source, missing_binaries, run

app = typer.Typer(help="The live pipeline: IQ source -> saved raw IQ -> readsb / dump1090-fa.")

ConfigArg = Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="pipeline TOML")]
NameOpt = Annotated[
    str | None,
    typer.Option("--name", help="Folder name for saved raw IQ (default: capture-<UTC time>)"),
]


def _load(config: Path) -> tuple[PipelineConfig, SourceInfo]:
    try:
        cfg = load_pipeline(config)
        info = describe_source(cfg.source)
    except (ValueError, KeyError, OSError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    db = cfg.output.db_file
    if db is not None and not db.exists():
        typer.echo(f"warning: {db} not found, running without aircraft types", err=True)
        cfg = replace(cfg, output=replace(cfg.output, db_file=None))
    return cfg, info


def _name(name: str | None) -> str:
    return name or "capture-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())


@app.command("plan")
def plan_cmd(config: ConfigArg, name: NameOpt = None) -> None:
    """Print the pipeline as shell commands (nothing is started)."""
    cfg, info = _load(config)
    plan = build_plan(cfg, info.fmt, run_dir=Path("/tmp/adsbt-pipeline"), capture_name=_name(name))
    typer.echo(f"# source: {info.description} ({info.fmt}, {info.rate_hz:g} S/s)")
    typer.echo(plan.shell())
    for b in missing_binaries(plan):
        typer.echo(f"# warning: {b} not found on PATH (see scripts/build-readsb.sh)", err=True)


@app.command("up")
def up_cmd(
    config: ConfigArg,
    name: NameOpt = None,
    linger: Annotated[
        float, typer.Option(help="Seconds the merger keeps serving after the stream ends")
    ] = 0.0,
) -> None:
    """Run the pipeline until the IQ stream ends (or Ctrl-C)."""
    # stopped by `kill`: end the decoder and the source too, as with Ctrl-C
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    cfg, info = _load(config)
    capture = _name(name)
    plan = build_plan(cfg, info.fmt, run_dir=Path("/tmp"), capture_name=capture)
    missing = missing_binaries(plan)
    if missing:
        typer.echo(f"error: not on PATH: {', '.join(missing)}", err=True)
        raise typer.Exit(2)
    o = cfg.output

    def ready() -> None:
        typer.echo(
            f"ready: Beast {o.host}:{o.beast_port}, SBS {o.host}:{o.sbs_port}"
            + (f", aircraft.json in {o.json_dir}" if o.json_dir else ""),
            err=True,
        )

    rc = run(cfg, info, capture_name=capture, linger_s=linger, on_ready=ready)
    if cfg.split.enabled:
        typer.echo(f"raw IQ saved under {cfg.split.dir / capture}", err=True)
    raise typer.Exit(rc)
