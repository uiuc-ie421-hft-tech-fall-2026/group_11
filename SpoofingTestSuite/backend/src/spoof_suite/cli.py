"""Command-line entry point for the parked spoofing test suite: ``spoofsuite``.

These commands were part of ``adsbt`` until 2026-12-10, when the project refocused on the
IQ -> decoder -> globe -> database pipeline and the spoofing work moved to
``SpoofingTestSuite/``. Behaviour is unchanged.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

from spoof_suite import __version__

app = typer.Typer(help="ADS-B spoofing test suite tools (parked).", no_args_is_help=True)
schema_app = typer.Typer(help="Export or check the spoofing suite's JSON Schemas.")
app.add_typer(schema_app, name="schema")
suite_app = typer.Typer(help="Build and list scenario suites.")
app.add_typer(suite_app, name="suite")

DEFAULT_SCHEMA_DIR = Path(__file__).resolve().parents[3] / "docs" / "schema"

OutOpt = Annotated[Path, typer.Option("--out", help="Output recording directory")]
NameOpt = Annotated[str | None, typer.Option("--name", help="Recording name (default: dir name)")]
GzOpt = Annotated[bool, typer.Option("--gzip", help="Write obs.jsonl.gz")]


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"spoofsuite {__version__}")
        raise typer.Exit()


@app.callback()
def main(
    version: Annotated[
        bool, typer.Option("--version", callback=_version_callback, is_eager=True)
    ] = False,
) -> None:
    """ADS-B spoofing test suite tools (parked)."""


def _report(out: Path, manifest_obs: int, aircraft: int) -> None:
    typer.echo(f"wrote {out}: {manifest_obs} observations, {aircraft} aircraft")


@schema_app.command("export")
def schema_export(out: Annotated[Path, typer.Option("--out")] = DEFAULT_SCHEMA_DIR) -> None:
    """Write SpoofingTestSuite/docs/schema/*.json from the code."""
    from spoof_suite.schema_files import export

    for p in export(out):
        typer.echo(f"wrote {p}")


@schema_app.command("check")
def schema_check(out: Annotated[Path, typer.Option("--out")] = DEFAULT_SCHEMA_DIR) -> None:
    """Fail if the committed schemas differ from the code."""
    from spoof_suite.schema_files import drift

    bad = drift(out)
    if bad:
        typer.echo(f"schema drift in: {', '.join(bad)} (run: spoofsuite schema export)", err=True)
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

    from adsb_trust.recording.jsonl import dumps_line, read_observations
    from adsb_trust.recording.writer import obs_path, read_manifest
    from spoof_suite.plugin_api import IcaoTrackView, RunContext, validate_verdict
    from spoof_suite.plugin_api.mock import MockDetector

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
    from spoof_suite.sim.profile import measure, profile_json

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
    from spoof_suite.sim.synth import write_synth

    m = write_synth(config, seed, out, gz=gzip)
    _report(out, m.counts.observations, m.counts.aircraft)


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
    from spoof_suite.injector.engine import InjectionError, inject
    from spoof_suite.injector.specs import load_spec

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
    from spoof_suite.scenarios.build import build_suite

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
    from spoof_suite.scenarios.build import scenario_dirs

    for s, _ in scenario_dirs(suite):
        typer.echo(f"{s['split']:5} {s['kind']:13} {s['name']}  ({s['counts']['attacks']} attacks)")


@app.command("leakage-probe")
def leakage_probe(
    suite: Annotated[Path, typer.Argument(exists=True, file_okay=False)],
    out: Annotated[Path | None, typer.Option("--out", help="Write the report JSON here")] = None,
    seed: Annotated[int, typer.Option(help="Classifier seed")] = 0,
) -> None:
    """Check that injected messages cannot be told apart by artifacts (gate: AUROC <= 0.60)."""
    from spoof_suite.scenarios.build import scenario_dirs
    from spoof_suite.scenarios.leakage import run_probe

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
