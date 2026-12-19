"""``adsbt api ...``: serve the read-only database API for the globe."""

from __future__ import annotations

from typing import Annotated

import typer

app = typer.Typer(help="Read-only database API for the globe (trails, aircraft details).")


@app.command("serve")
def serve_cmd(
    host: Annotated[str, typer.Option(help="127.0.0.1 = this computer only")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="web/server.js expects 8002 (API_URL)")] = 8002,
    dsn: Annotated[
        str | None,
        typer.Option(
            "--dsn", help="PostgreSQL connection string (default: $DATABASE_URL or local)"
        ),
    ] = None,
) -> None:
    """Serve /api/* until Ctrl-C (the globe reaches it through web/server.js)."""
    import uvicorn

    from adsb_trust.api.app import create_app

    typer.echo(f"database API on http://{host}:{port}/api/ (docs: /api/docs)")
    uvicorn.run(create_app(dsn), host=host, port=port, log_level="warning")
