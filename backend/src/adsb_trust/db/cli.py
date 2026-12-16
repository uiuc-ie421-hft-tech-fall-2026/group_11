"""``adsbt db ...``: PostgreSQL migrations, batch loading, live streaming, and pruning."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Annotated

import psycopg
import typer

from adsb_trust.db.live_writer import LiveBeastWriter, LiveWriterConfig
from adsb_trust.db.loader import LoadTarget, load_beast_file, load_recording
from adsb_trust.db.migrate import (
    ensure_partitions,
    migrate,
    migration_status,
    prune_partitions,
    resolve_dsn,
)

app = typer.Typer(help="Normalized PostgreSQL database tools (migrations, load, write, prune).")

DsnOpt = Annotated[
    str | None,
    typer.Option("--dsn", help="PostgreSQL connection string (default: $DATABASE_URL or local)"),
]
SiteOpt = Annotated[str, typer.Option("--site", help="Site name")]
ReceiverOpt = Annotated[str, typer.Option("--receiver", help="Receiver name")]
AntennaOpt = Annotated[str, typer.Option("--antenna", help="Antenna name")]
DecoderOpt = Annotated[str, typer.Option("--decoder", help="Decoder name")]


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
        str | None, typer.Option("--start", help="Start UTC date YYYY-MM-DD (default: today)")
    ] = None,
    days: Annotated[int, typer.Option(help="Number of daily partitions to ensure")] = 7,
) -> None:
    """Pre-create daily partitions for all event tables."""
    start_day = date.fromisoformat(start) if start is not None else None
    try:
        created = ensure_partitions(resolve_dsn(dsn), start_day=start_day, days=days)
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
    """Drop daily partitions older than ``--keep-days`` days."""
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
) -> None:
    """Bulk-load a canonical recording or Beast capture into PostgreSQL via COPY."""
    target = LoadTarget(
        site_name=site,
        receiver_name=receiver,
        antenna_name=antenna,
        decoder_name=decoder,
    )
    try:
        with psycopg.connect(resolve_dsn(dsn)) as conn:
            if beast or path.is_file():
                stats = load_beast_file(conn, path, target, t0=t0, batch_size=batch_size)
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
        Path | None, typer.Option("--spool-dir", help="Disk spool dir if DB is down")
    ] = Path("data/db-spool"),
    duration: Annotated[
        float | None, typer.Option(help="Stop after N seconds (default: run until Ctrl-C)")
    ] = None,
) -> None:
    """Stream decoded Beast frames into PostgreSQL continuously in micro-batches."""
    host, _, port_str = beast.rpartition(":")
    if not host or not port_str.isdigit():
        typer.echo(f"error: --beast must be HOST:PORT, got {beast!r}", err=True)
        raise typer.Exit(2)
    cfg = LiveWriterConfig(
        host=host,
        port=int(port_str),
        dsn=dsn,
        target=LoadTarget(
            site_name=site,
            receiver_name=receiver,
            antenna_name=antenna,
            decoder_name=decoder,
            source_kind="beast-live",
        ),
        batch_size=batch_size,
        flush_interval_s=flush_interval,
        spool_dir=spool_dir,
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

    health = writer.run(duration_s=duration, on_status=_report)
    typer.echo(
        f"writer stopped: received={health.msgs_received}, written={health.msgs_written}, "
        f"batches={health.batches_written}, db_errors={health.db_errors}"
    )
