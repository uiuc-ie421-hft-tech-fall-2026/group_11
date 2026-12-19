"""Command-line entry point: ``adsbt``."""

from __future__ import annotations

import hashlib
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Annotated

import typer

from adsb_trust import __version__
from adsb_trust.api.cli import app as api_app
from adsb_trust.config import load_receiver_config
from adsb_trust.db.cli import app as db_app
from adsb_trust.direction.cli import app as direction_app
from adsb_trust.drift.cli import app as drift_app
from adsb_trust.geometry.cli import app as geometry_app
from adsb_trust.iq.cli import app as iq_app
from adsb_trust.pipeline.cli import app as pipeline_app
from adsb_trust.predict.cli import app as predict_app
from adsb_trust.schema.manifest import ReceiverInfo, SourceInfo, TimeInfo

app = typer.Typer(
    help="ADS-B pipeline tools (IQ replay, decoder output, database).", no_args_is_help=True
)
convert_app = typer.Typer(help="Convert ADS-B data into the canonical recording format.")
schema_app = typer.Typer(help="Export or check the published JSON Schemas.")
app.add_typer(db_app, name="db")
app.add_typer(api_app, name="api")
app.add_typer(iq_app, name="iq")
app.add_typer(pipeline_app, name="pipeline")
app.add_typer(drift_app, name="drift")
app.add_typer(predict_app, name="predict")
app.add_typer(geometry_app, name="geometry")
app.add_typer(direction_app, name="direction")
app.add_typer(convert_app, name="convert")
app.add_typer(schema_app, name="schema")

DEFAULT_RECEIVER = Path(__file__).resolve().parents[3] / "configs" / "receiver.toml"
DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parents[3] / "docs" / "schema"

OutOpt = Annotated[Path, typer.Option("--out", help="Output recording directory")]
NameOpt = Annotated[str | None, typer.Option("--name", help="Recording name (default: dir name)")]
GzOpt = Annotated[bool, typer.Option("--gzip", help="Write obs.jsonl.gz")]
ReceiverOpt = Annotated[Path, typer.Option("--receiver", help="Receiver config TOML")]


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"adsbt {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version_callback, is_eager=True)
    ] = False,
) -> None:
    """ADS-B pipeline tools (IQ replay, decoder output, database)."""


def _source(path: Path, fmt: str, data: bytes) -> SourceInfo:
    return SourceInfo(
        format=fmt,  # type: ignore[arg-type]
        file=path.name,
        sha256=hashlib.sha256(data).hexdigest(),
        size_bytes=len(data),
    )


def _report(out: Path, manifest_obs: int, aircraft: int, skipped: dict[str, int]) -> None:
    extra = ", ".join(f"{k}={v}" for k, v in skipped.items() if v)
    typer.echo(
        f"wrote {out}: {manifest_obs} observations, {aircraft} aircraft"
        + (f" (skipped: {extra})" if extra else "")
    )


@convert_app.command("hesperus-json")
def convert_hesperus(
    input: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    out: OutOpt,
    name: NameOpt = None,
    gzip: GzOpt = False,
    receiver: ReceiverOpt = DEFAULT_RECEIVER,
    snapshot_interval: Annotated[
        float | None, typer.Option(help="Seconds between snapshots (default: inferred)")
    ] = None,
) -> None:
    """Convert Hesperus test.txt / aircraft.json lines (no timestamps: time is inferred)."""
    from adsb_trust.ingest import hesperus_json
    from adsb_trust.recording.writer import write_recording

    data = input.read_bytes()
    result = hesperus_json.convert(
        data.decode("utf-8").splitlines(), snapshot_interval=snapshot_interval
    )
    method = (
        f"snapshot_interval_given={snapshot_interval}s"
        if snapshot_interval is not None
        else "inferred_from_seen_deltas; gaps_s=" + ",".join(f"{g:g}" for g in result.snapshot_gaps)
    )
    m = write_recording(
        out,
        result.observations,
        name=name or out.name,
        source=_source(input, "hesperus-json", data),
        converter_name="hesperus-json",
        converter_options={"snapshot_interval": snapshot_interval, "snapshots": result.snapshots},
        pymodes_version=None,
        receiver=load_receiver_config(receiver).receiver,
        synthetic=False,
        time=TimeInfo(kind="inferred", synthetic_time=True, method=method, origin=None),
        capabilities=set(hesperus_json.CAPABILITIES),
        skipped=result.skipped,
        gz=gzip,
    )
    _report(out, m.counts.observations, m.counts.aircraft, result.skipped)


@convert_app.command("sbs")
def convert_sbs(
    input: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    out: OutOpt,
    name: NameOpt = None,
    gzip: GzOpt = False,
    receiver: ReceiverOpt = DEFAULT_RECEIVER,
    tz: Annotated[str | None, typer.Option(help="Receiver time zone (default from config)")] = None,
    synthetic: Annotated[bool, typer.Option(help="Mark the traffic as made up")] = False,
) -> None:
    """Convert an SBS/BaseStation (port 30003) text capture."""
    from adsb_trust.ingest import sbs
    from adsb_trust.recording.writer import write_recording

    cfg = load_receiver_config(receiver)
    zone = tz or cfg.sbs_timezone
    data = input.read_bytes()
    result = sbs.convert(data.decode("utf-8").splitlines(), tz=zone)
    if result.bad_lines:
        typer.echo(f"skipped malformed lines: {result.bad_lines[:10]}", err=True)
    m = write_recording(
        out,
        result.observations,
        name=name or out.name,
        source=_source(input, "sbs", data),
        converter_name="sbs",
        converter_options={"tz": zone},
        pymodes_version=None,
        receiver=cfg.receiver,
        synthetic=synthetic,
        time=TimeInfo(
            kind="absolute",
            synthetic_time=False,
            method=f"sbs generated date/time in {zone}",
            origin=0.0,
        ),
        capabilities=set(sbs.CAPABILITIES),
        skipped=result.skipped,
        gz=gzip,
    )
    _report(out, m.counts.observations, m.counts.aircraft, result.skipped)


def _surface_ref(value: str | None, info: ReceiverInfo) -> tuple[float, float] | None:
    if value is None:
        return None if info.lat is None or info.lon is None else (info.lat, info.lon)
    from adsb_trust.ingest.cpr_pairing import parse_surface_ref

    try:
        return parse_surface_ref(value)
    except ValueError as e:
        raise typer.BadParameter(f"--surface-ref {value!r}: {e}") from e


@convert_app.command("beast")
def convert_beast(
    input: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    out: OutOpt,
    name: NameOpt = None,
    gzip: GzOpt = False,
    receiver: ReceiverOpt = DEFAULT_RECEIVER,
    beast_clock: Annotated[float, typer.Option(help="MLAT counter rate in Hz")] = 12e6,
    t0: Annotated[float | None, typer.Option(help="Epoch seconds of the first frame")] = None,
    synthetic: Annotated[bool, typer.Option(help="Mark the traffic as made up")] = False,
    surface_ref: Annotated[
        str | None,
        typer.Option(
            help="Point within 45 NM of aircraft on the ground: LAT,LON or an ICAO airport code "
            "(default: the receiver's location, if configured)"
        ),
    ] = None,
) -> None:
    """Convert a raw Beast (port 30005) byte capture."""
    from adsb_trust.ingest import beast
    from adsb_trust.recording.writer import write_recording

    data = input.read_bytes()
    info = load_receiver_config(receiver).receiver
    ref = _surface_ref(surface_ref, info)
    result = beast.convert([data], clock_hz=beast_clock, t0=t0, surface_ref=ref)
    if t0 is None:
        time = TimeInfo(
            kind="relative",
            synthetic_time=False,
            method=f"beast mlat counter at {beast_clock:g} Hz",
            origin=None,
        )
    else:
        time = TimeInfo(
            kind="absolute",
            synthetic_time=False,
            method=f"beast mlat counter at {beast_clock:g} Hz plus t0",
            origin=0.0,
        )
    m = write_recording(
        out,
        result.observations,
        name=name or out.name,
        source=_source(input, "beast", data),
        converter_name="beast",
        converter_options={
            "beast_clock_hz": beast_clock,
            "t0": t0,
            "surface_ref": None if ref is None else f"{ref[0]},{ref[1]}",
        },
        pymodes_version=pkg_version("pyModeS"),
        receiver=info,
        synthetic=synthetic,
        time=time,
        capabilities=set(beast.CAPABILITIES),
        skipped=result.skipped,
        gz=gzip,
    )
    _report(out, m.counts.observations, m.counts.aircraft, result.skipped)


@schema_app.command("export")
def schema_export(out: Annotated[Path, typer.Option("--out")] = DEFAULT_SCHEMA_DIR) -> None:
    """Write docs/schema/*.json from the code."""
    from adsb_trust.schema.export import export

    for p in export(out):
        typer.echo(f"wrote {p}")


@schema_app.command("check")
def schema_check(out: Annotated[Path, typer.Option("--out")] = DEFAULT_SCHEMA_DIR) -> None:
    """Fail if the committed schemas differ from the code."""
    from adsb_trust.schema.export import drift

    bad = drift(out)
    if bad:
        typer.echo(f"schema drift in: {', '.join(bad)} (run: adsbt schema export)", err=True)
        raise typer.Exit(1)
    typer.echo("schemas up to date")
