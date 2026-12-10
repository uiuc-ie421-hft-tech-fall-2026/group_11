"""Command-line entry point: ``adsbt``."""

from __future__ import annotations

import hashlib
from importlib.metadata import version as pkg_version
from pathlib import Path
from typing import Annotated

import typer

from adsb_trust import __version__
from adsb_trust.config import load_receiver_config
from adsb_trust.schema.manifest import SourceInfo, TimeInfo

app = typer.Typer(help="ADS-B spoofing test suite tools.", no_args_is_help=True)
convert_app = typer.Typer(help="Convert ADS-B data into the canonical recording format.")
schema_app = typer.Typer(help="Export or check the published JSON Schemas.")
app.add_typer(convert_app, name="convert")
app.add_typer(schema_app, name="schema")
suite_app = typer.Typer(help="Build and list scenario suites.")
app.add_typer(suite_app, name="suite")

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
    """ADS-B spoofing test suite tools."""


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
) -> None:
    """Convert a raw Beast (port 30005) byte capture."""
    from adsb_trust.ingest import beast
    from adsb_trust.recording.writer import write_recording

    data = input.read_bytes()
    result = beast.convert([data], clock_hz=beast_clock, t0=t0)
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
        converter_options={"beast_clock_hz": beast_clock, "t0": t0},
        pymodes_version=pkg_version("pyModeS"),
        receiver=load_receiver_config(receiver).receiver,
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
    from adsb_trust.schema_files import export

    for p in export(out):
        typer.echo(f"wrote {p}")


@schema_app.command("check")
def schema_check(out: Annotated[Path, typer.Option("--out")] = DEFAULT_SCHEMA_DIR) -> None:
    """Fail if the committed schemas differ from the code."""
    from adsb_trust.schema_files import drift

    bad = drift(out)
    if bad:
        typer.echo(f"schema drift in: {', '.join(bad)} (run: adsbt schema export)", err=True)
        raise typer.Exit(1)
    typer.echo("schemas up to date")


@app.command("mock-verdicts")
def mock_verdicts(
    recording: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    out: Annotated[Path, typer.Option("--out")],
    seed: Annotated[int, typer.Option(help="Mock seed")] = 0,
) -> None:
    """Write a deterministic fake verdict stream for a recording (for the live globe work)."""
    from dataclasses import asdict

    from adsb_trust.plugin_api import IcaoTrackView, RunContext, validate_verdict
    from adsb_trust.plugin_api.mock import MockDetector
    from adsb_trust.recording.jsonl import dumps_line, read_observations
    from adsb_trust.recording.writer import obs_path, read_manifest

    manifest = read_manifest(recording)
    det = MockDetector()
    det.reset(
        RunContext.create(
            seed=seed,
            capabilities=frozenset(manifest.capabilities),
            params={"seed": seed, "warmup_obs": 2},
        )
    )
    tracks: dict[str, IcaoTrackView] = {}
    lines = []
    for obs in read_observations(obs_path(recording)):
        track = tracks.setdefault(obs.icao, IcaoTrackView(obs.icao))
        track.ingest(obs)
        verdict = det.update(obs, track)
        if verdict is None:
            continue
        validate_verdict(verdict, MockDetector.meta)
        d = asdict(verdict)
        d["reasons"] = [dict(r, evidence=dict(r["evidence"])) for r in d["reasons"]]
        lines.append(dumps_line(d))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(lines), encoding="utf-8")
    typer.echo(f"wrote {out}: {len(lines)} verdicts")


@app.command("profile")
def profile_cmd(
    recording: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    out: Annotated[Path, typer.Option("--out", help="profile.json to write")],
) -> None:
    """Measure the field profile (real field statistics) of a recording."""
    from adsb_trust.sim.profile import measure, profile_json

    p = measure(recording)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(profile_json(p), encoding="utf-8")
    typer.echo(f"wrote {out}: {p.aircraft} aircraft, {len(p.joint)} identity combinations")


@app.command("synth")
def synth_cmd(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    out: OutOpt,
    seed: Annotated[int, typer.Option(help="Random seed")] = 0,
    gzip: GzOpt = False,
) -> None:
    """Simulate benign traffic (flagged synthetic) from a synth config TOML."""
    from adsb_trust.sim.synth import write_synth

    m = write_synth(config, seed, out, gz=gzip)
    _report(out, m.counts.observations, m.counts.aircraft, {})


@app.command("inject")
def inject_cmd(
    recording: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    out: OutOpt,
    spec: Annotated[list[Path], typer.Option("--spec", help="Attack spec TOML (repeatable)")] = [],  # noqa: B006
    seed: Annotated[int, typer.Option(help="Random seed")] = 0,
    name: NameOpt = None,
    profile: Annotated[
        Path | None, typer.Option(help="Field profile JSON (default: measure)")
    ] = None,
    split: Annotated[str, typer.Option(help="dev, test or none")] = "none",
    tag: Annotated[list[str], typer.Option("--tag", help="Scenario tag (repeatable)")] = [],  # noqa: B006
    gzip: GzOpt = False,
) -> None:
    """Inject spoofs into a recording and write the scenario plus its answer key."""
    from adsb_trust.injector.engine import InjectionError, inject
    from adsb_trust.injector.specs import load_spec

    try:
        specs = [load_spec(p) for p in spec]
        m = inject(
            recording, specs, seed, out, name=name, profile=profile, split=split, tags=tag, gz=gzip
        )
    except (InjectionError, ValueError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(1) from e
    typer.echo(
        f"wrote {out}: {m.counts['observations']} observations, {m.counts['attacks']} attacks, "
        f"{m.counts['injected']} injected and {m.counts['modified']} modified messages"
    )


@suite_app.command("build")
def suite_build(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    out: Annotated[Path, typer.Option("--out", help="Suite output directory")],
) -> None:
    """Build every scenario of a suite config (cached by input hash) and write suite.json."""
    from adsb_trust.scenarios.build import build_suite

    try:
        r = build_suite(config, out)
    except ValueError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(1) from e
    typer.echo(f"{out}: {r.built} built, {r.cached} cached, {r.skipped} skipped")
    for s in r.index["skipped"]:
        typer.echo(f"  skipped {s['name']}: {s['reason']}")


@suite_app.command("list")
def suite_list(
    suite: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
) -> None:
    """List the scenarios of a built suite."""
    from adsb_trust.scenarios.build import scenario_dirs

    for s, _ in scenario_dirs(suite):
        typer.echo(f"{s['split']:5} {s['kind']:13} {s['name']}  ({s['counts']['attacks']} attacks)")


@app.command("leakage-probe")
def leakage_probe(
    suite: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    out: Annotated[Path | None, typer.Option("--out", help="Write the report JSON here")] = None,
    seed: Annotated[int, typer.Option(help="Classifier seed")] = 0,
) -> None:
    """Check that injected messages cannot be told apart by artifacts (gate: AUROC <= 0.60)."""
    from adsb_trust.scenarios.build import scenario_dirs
    from adsb_trust.scenarios.leakage import run_probe

    report = run_probe([d for _, d in scenario_dirs(suite)], seed=seed)
    for name, cell in sorted(report.cells.items()):
        typer.echo(f"{name:10} {cell['status']:12} auroc={cell.get('auroc', '-')}")
    typer.echo(f"positive control auroc={report.control}")
    if out is not None:
        out.write_text(report.to_json(), encoding="utf-8")
    if not report.passed:
        typer.echo("leakage probe FAILED", err=True)
        raise typer.Exit(1)
    typer.echo("leakage probe passed")
