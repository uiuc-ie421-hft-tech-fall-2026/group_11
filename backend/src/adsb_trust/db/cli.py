"""``adsbt db ...``: PostgreSQL migrations, batch loading, live streaming, and pruning."""

from __future__ import annotations

import signal
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote

import psycopg
import typer

from adsb_trust.db.health import format_report, readsb_samples, report_json, writer_health
from adsb_trust.db.history import import_registry
from adsb_trust.db.live_writer import LiveBeastWriter, LiveWriterConfig
from adsb_trust.db.loader import DEFAULT_MATCH_WINDOW_S, LoadTarget, load_beast_file, load_recording
from adsb_trust.db.migrate import (
    ensure_partitions,
    migrate,
    migration_status,
    prune_partitions,
    resolve_dsn,
)
from adsb_trust.ingest.cpr_pairing import parse_surface_ref

app = typer.Typer(
    help="Normalized PostgreSQL database tools (migrations, load, write, health, prune)."
)

DsnOpt = Annotated[
    str | None,
    typer.Option("--dsn", help="PostgreSQL connection string (default: $DATABASE_URL or local)"),
]
SiteOpt = Annotated[str, typer.Option("--site", help="Site name")]
ReceiverOpt = Annotated[str, typer.Option("--receiver", help="Receiver name")]
AntennaOpt = Annotated[str, typer.Option("--antenna", help="Antenna name")]
DecoderOpt = Annotated[str, typer.Option("--decoder", help="Decoder name")]
SurfaceOpt = Annotated[
    str | None,
    typer.Option(
        help="Point within 45 NM of aircraft on the ground, LAT,LON or an ICAO airport code; "
        "without it they are stored without a position"
    ),
]


def _surface(value: str | None) -> tuple[float, float] | None:
    try:
        return None if value is None else parse_surface_ref(value)
    except ValueError as e:
        raise typer.BadParameter(f"--surface-ref {value!r}: {e}") from e


def _spool_name(target: LoadTarget) -> str:
    names = (target.site_name, target.receiver_name, target.antenna_name, target.decoder_name)
    return "_".join(quote(n, safe="") for n in names)


@app.command("migrate")
def migrate_cmd(dsn: DsnOpt = None) -> None:
    """Apply pending SQL migrations to PostgreSQL."""
    target = resolve_dsn(dsn)
    try:
        applied = migrate(target)
    except psycopg.OperationalError as e:
        typer.echo(f"error: could not connect to PostgreSQL ({e})", err=True)
        raise typer.Exit(2) from e
    if applied:
        typer.echo(f"applied migrations: {', '.join(applied)}")
    else:
        typer.echo("database schema is up to date")


@app.command("status")
def status_cmd(dsn: DsnOpt = None) -> None:
    """Show applied and pending SQL migrations."""
    target = resolve_dsn(dsn)
    try:
        rows = migration_status(target)
    except psycopg.OperationalError as e:
        typer.echo(f"error: could not connect to PostgreSQL ({e})", err=True)
        raise typer.Exit(2) from e
    for version, is_applied in rows:
        state = "applied" if is_applied else "pending"
        typer.echo(f"{version}: {state}")


@app.command("ensure-partitions")
def ensure_partitions_cmd(
    dsn: DsnOpt = None,
    start: Annotated[
        str | None, typer.Option("--start", help="UTC, e.g. 2026-12-11T15:00 (default: now)")
    ] = None,
    hours: Annotated[int, typer.Option(min=1, help="Number of hours to cover")] = 24,
) -> None:
    """Create hourly partitions ahead of time (loading also creates the ones it needs)."""
    first = datetime.fromisoformat(start) if start is not None else None
    if first is not None and first.tzinfo is None:
        first = first.replace(tzinfo=UTC)
    try:
        created = ensure_partitions(resolve_dsn(dsn), start=first, hours=hours)
    except psycopg.OperationalError as e:
        typer.echo(f"error: could not connect to PostgreSQL ({e})", err=True)
        raise typer.Exit(2) from e
    typer.echo(f"created {created} new partition(s)")


@app.command("prune")
def prune_cmd(
    keep_days: Annotated[
        int, typer.Option("--keep-days", help="Keep partitions newer than N days")
    ],
    dsn: DsnOpt = None,
) -> None:
    """Drop partitions older than ``--keep-days`` days."""
    try:
        dropped = prune_partitions(resolve_dsn(dsn), keep_days=keep_days)
    except (ValueError, psycopg.OperationalError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    if dropped:
        typer.echo(f"dropped {len(dropped)} partition(s): {', '.join(dropped)}")
    else:
        typer.echo("no expired partitions to drop")


@app.command("load")
def load_cmd(
    path: Annotated[Path, typer.Argument(exists=True, help="Recording dir or .beast file")],
    dsn: DsnOpt = None,
    beast: Annotated[bool, typer.Option("--beast", help="Treat input as a raw Beast file")] = False,
    site: SiteOpt = "default",
    receiver: ReceiverOpt = "default",
    antenna: AntennaOpt = "default",
    decoder: DecoderOpt = "readsb",
    t0: Annotated[float | None, typer.Option(help="Epoch seconds of first Beast frame")] = None,
    batch_size: Annotated[int, typer.Option(help="Rows per COPY batch")] = 2000,
    surface_ref: SurfaceOpt = None,
) -> None:
    """Bulk-load a canonical recording or Beast capture into PostgreSQL via COPY."""
    ref = _surface(surface_ref)
    target = LoadTarget(
        site_name=site,
        receiver_name=receiver,
        antenna_name=antenna,
        decoder_name=decoder,
    )
    try:
        with psycopg.connect(resolve_dsn(dsn)) as conn:
            if beast or path.is_file():
                stats = load_beast_file(
                    conn, path, target, t0=t0, batch_size=batch_size, surface_ref=ref
                )
            else:
                stats = load_recording(conn, path, target, batch_size=batch_size)
    except psycopg.OperationalError as e:
        typer.echo(f"error: could not connect to PostgreSQL ({e})", err=True)
        raise typer.Exit(2) from e
    typer.echo(
        f"loaded {stats.observations_in} observations: "
        f"{stats.messages_inserted} messages, {stats.receptions_inserted} receptions"
    )


@app.command("write")
def write_cmd(
    beast: Annotated[
        str, typer.Option("--beast", help="Decoder Beast TCP address HOST:PORT")
    ] = "127.0.0.1:30005",
    dsn: DsnOpt = None,
    site: SiteOpt = "default",
    receiver: ReceiverOpt = "default",
    antenna: AntennaOpt = "default",
    decoder: DecoderOpt = "readsb",
    batch_size: Annotated[int, typer.Option(help="Max messages per COPY batch")] = 500,
    flush_interval: Annotated[float, typer.Option(help="Max seconds between flushes")] = 0.5,
    spool_dir: Annotated[
        Path | None,
        typer.Option("--spool-dir", help="Where batches wait on disk if the database is down"),
    ] = Path("data/db-spool"),
    duration: Annotated[
        float | None, typer.Option(help="Stop after N seconds (default: run until Ctrl-C)")
    ] = None,
    surface_ref: SurfaceOpt = None,
    match_window_ms: Annotated[
        float,
        typer.Option(min=0, help="Same bytes on two antennas this close are one transmission"),
    ] = 1000 * DEFAULT_MATCH_WINDOW_S,
) -> None:
    """Stream decoded Beast frames into PostgreSQL continuously in micro-batches."""
    host, _, port_str = beast.rpartition(":")
    if not host or not port_str.isdigit():
        typer.echo(f"error: --beast must be HOST:PORT, got {beast!r}", err=True)
        raise typer.Exit(2)
    target = LoadTarget(
        site_name=site,
        receiver_name=receiver,
        antenna_name=antenna,
        decoder_name=decoder,
        source_kind="beast-live",
    )
    cfg = LiveWriterConfig(
        host=host,
        port=int(port_str),
        dsn=dsn,
        target=target,
        batch_size=batch_size,
        flush_interval_s=flush_interval,
        # one folder per writer, so none loads another antenna's batches as its own
        spool_dir=None if spool_dir is None else spool_dir / _spool_name(target),
        surface_ref=_surface(surface_ref),
        match_window_s=match_window_ms / 1000,
    )
    writer = LiveBeastWriter(cfg)
    typer.echo(
        f"streaming Beast {beast} -> PostgreSQL (receiver={receiver}, antenna={antenna}; "
        "Ctrl-C to stop)"
    )

    def _report(h: object) -> None:
        typer.echo(
            f"status: received={getattr(h, 'msgs_received', 0)}, "
            f"written={getattr(h, 'msgs_written', 0)}, "
            f"batches={getattr(h, 'batches_written', 0)}, "
            f"db_errors={getattr(h, 'db_errors', 0)}, "
            f"tcp_reconnects={getattr(h, 'tcp_reconnects', 0)}"
        )

    # `kill` (SIGTERM) stops like Ctrl-C: what is in memory is stored or spooled, not dropped
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, lambda _sig, _frame: writer.stop())
    health = writer.run(duration_s=duration, on_status=_report)
    typer.echo(
        f"writer stopped: received={health.msgs_received}, written={health.msgs_written}, "
        f"batches={health.batches_written}, db_errors={health.db_errors}, "
        f"gaps={health.gaps_recorded}"
    )


@app.command("import-aircraft-db")
def import_aircraft_db_cmd(
    path: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="tar1090-db aircraft.csv.gz")
    ] = Path("data/aircraft-db/aircraft.csv.gz"),
    dsn: DsnOpt = None,
) -> None:
    """Load registration and type of every known aircraft (scripts/fetch-aircraft-db.sh)."""
    version = path.parent / "VERSION"
    source = version.read_text("utf-8").strip() if version.exists() else path.name
    try:
        with psycopg.connect(resolve_dsn(dsn)) as conn:
            n, types = import_registry(conn, path, source, datetime.now(UTC))
    except psycopg.OperationalError as e:
        typer.echo(f"error: could not connect to PostgreSQL ({e})", err=True)
        raise typer.Exit(2) from e
    except psycopg.errors.UndefinedTable as e:
        typer.echo("error: run `adsbt db migrate` first (no aircraft_registry table)", err=True)
        raise typer.Exit(2) from e
    typer.echo(f"imported {n} aircraft ({types} new types) from {source}")


@app.command("health")
def health_cmd(
    dsn: DsnOpt = None,
    json_dir: Annotated[
        Path | None,
        typer.Option("--json-dir", help="readsb's --write-json folder, for dropped samples"),
    ] = None,
    window: Annotated[float, typer.Option(min=1, help="Seconds for messages per second")] = 60.0,
    as_json: Annotated[bool, typer.Option("--json", help="Print JSON instead of a table")] = False,
    watch: Annotated[
        float | None, typer.Option(min=0.5, help="Refresh every N seconds until Ctrl-C")
    ] = None,
) -> None:
    """Per antenna and decoder: writer running, feed up, msg/s, database lag, errors, gaps."""
    try:
        with psycopg.connect(resolve_dsn(dsn), autocommit=True) as conn:
            while True:
                rows = writer_health(conn, datetime.now(UTC), window_s=window)
                samples = readsb_samples(json_dir) if json_dir is not None else None
                text = report_json(rows, samples) if as_json else format_report(rows, samples)
                if watch is not None and not as_json:
                    typer.echo("\x1b[2J\x1b[H" + datetime.now(UTC).strftime("%H:%M:%S UTC"))
                typer.echo(text)
                if watch is None:
                    break
                time.sleep(watch)
    except psycopg.OperationalError as e:
        typer.echo(f"error: could not connect to PostgreSQL ({e})", err=True)
        raise typer.Exit(2) from e
    except psycopg.errors.UndefinedTable as e:
        typer.echo("error: run `adsbt db migrate` first (no writer_status table)", err=True)
        raise typer.Exit(2) from e
    except KeyboardInterrupt:
        pass
