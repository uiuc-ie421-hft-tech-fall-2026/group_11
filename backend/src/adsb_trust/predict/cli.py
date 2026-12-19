"""``adsbt predict ...``: score position predictors on stored tracks.

Sources: none needed (command line only).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(
    help="Predict aircraft positions and score the predictions.", no_args_is_help=True
)


@app.callback()
def main() -> None:
    """Position prediction (Phase 15)."""


def _numbers(text: str) -> tuple[float, ...]:
    try:
        values = tuple(float(x) for x in text.split(",") if x.strip())
    except ValueError as exc:
        raise typer.BadParameter(f"not a list of numbers: {text}") from exc
    if not values or any(v <= 0 for v in values):
        raise typer.BadParameter("give one or more positive numbers, e.g. 10,30,60,120")
    return values


def _time(text: str | None) -> datetime | None:
    if text is None:
        return None
    try:
        return datetime.fromtimestamp(float(text), UTC)
    except ValueError:
        pass
    try:
        t = datetime.fromisoformat(text)
    except ValueError as exc:
        raise typer.BadParameter(f"not a time (ISO 8601 or seconds since 1970): {text}") from exc
    return t if t.tzinfo else t.replace(tzinfo=UTC)


@app.command("eval")
def eval_command(
    dsn: Annotated[
        str | None,
        typer.Option(
            "--dsn", help="PostgreSQL connection string (default: $DATABASE_URL or local)"
        ),
    ] = None,
    until: Annotated[
        str | None,
        typer.Option(
            help="End of the window, ISO 8601 or seconds since 1970 (default: newest data)"
        ),
    ] = None,
    minutes: Annotated[float, typer.Option(min=1, help="Length of the window")] = 15.0,
    horizons: Annotated[str, typer.Option(help="Seconds ahead, comma separated")] = "10,30,60,120",
    every: Annotated[float, typer.Option(min=1, help="Seconds between anchor times")] = 10.0,
    methods: Annotated[
        str, typer.Option(help="Comma separated (default: all)")
    ] = "last_position,dead_reckoning,turn_rate,turn_decay,intent,kalman",
    phases: Annotated[bool, typer.Option(help="Also break the table down by flight phase")] = True,
    out: Annotated[Path | None, typer.Option(help="Folder for report.json and report.md")] = None,
) -> None:
    """Replay stored tracks and score each method at each horizon (docs/prediction.md)."""
    import psycopg

    from adsb_trust.db.history import data_range
    from adsb_trust.db.migrate import resolve_dsn
    from adsb_trust.predict.data import load_segments
    from adsb_trust.predict.evaluate import EvalConfig, format_table, report_json, score, summarise
    from adsb_trust.predict.methods import METHODS

    names = [m.strip() for m in methods.split(",") if m.strip()]
    unknown = [n for n in names if n not in METHODS]
    if unknown or not names:
        raise typer.BadParameter(
            f"unknown method(s): {', '.join(unknown) or '(none)'}; choose from {', '.join(METHODS)}"
        )
    cfg = EvalConfig(horizons=_numbers(horizons), every_s=every)
    end = _time(until)
    try:
        with psycopg.connect(resolve_dsn(dsn), connect_timeout=5) as conn:
            if end is None:
                rng = data_range(conn)
                if rng is None:
                    typer.echo("the database holds no receptions yet", err=True)
                    raise typer.Exit(1)
                end = rng[1] + timedelta(microseconds=1)
            start = end - timedelta(minutes=minutes)
            segments = load_segments(conn, start, end)
    except psycopg.OperationalError as exc:
        typer.echo(f"cannot reach the database: {exc}".strip(), err=True)
        raise typer.Exit(1) from exc
    chosen = [METHODS[n](cfg.limits) for n in names]
    scored = score(segments, chosen, cfg)
    rows = summarise(scored, names, cfg)
    if not phases:
        rows = [r for r in rows if r.phase == "all"]
    window = {"since": start.timestamp(), "until": end.timestamp()}
    typer.echo(
        f"{scored.aircraft} aircraft, {scored.segments} segments, {scored.possible} cases "
        f"({start:%Y-%m-%d %H:%M:%S} to {end:%H:%M:%S} UTC)"
    )
    typer.echo(
        "answered: "
        + ", ".join(f"{n} {100 * a / scored.possible:.0f} %" for n, a in scored.answered.items())
        if scored.possible
        else "no cases: no aircraft with enough positions in the window"
    )
    table = format_table(rows)
    typer.echo(table)
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        data = report_json(scored, rows, cfg, window)
        (out / "report.json").write_text(json.dumps(data, indent=1, sort_keys=True) + "\n")
        (out / "report.md").write_text(table + "\n")
        typer.echo(f"wrote {out / 'report.json'} and {out / 'report.md'}")
