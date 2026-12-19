"""``adsbt geometry ...``: measure the antennas against aircraft (Phase 16).

Sources: none needed (command line only).
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer

app = typer.Typer(help="Antenna geometry from aircraft signals.", no_args_is_help=True)


@app.callback()
def main() -> None:
    """Antenna geometry (Phase 16)."""


@app.command("sim")
def sim_command(
    out: Annotated[Path, typer.Argument(help="Folder for the recordings")],
    planes: int = 6,
    seconds: float = 30.0,
    seed: int = 0,
) -> None:
    """Write made-up IQ from two antennas 3 m apart hearing aircraft around them."""
    from adsb_trust.geometry.simulate import GeoSimConfig, write_geo_sim

    write_geo_sim(GeoSimConfig(planes=planes, seconds=seconds, seed=seed), out)
    typer.echo(f"wrote {out}; config {out / 'drift.toml'}, answer {out / 'truth.json'}")


@app.command("measure")
def measure_command(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False, help="drift.toml")],
    out: Annotated[Path, typer.Option(help="One JSON line per message and stream")] = Path(
        "geometry.jsonl"
    ),
) -> None:
    """Phase, gain and time differences of every message, with the aircraft's position."""
    import json
    import time

    from adsb_trust.drift.config import load_config
    from adsb_trust.drift.decode import DecoderError
    from adsb_trust.drift.measure import MeasureStats
    from adsb_trust.geometry.measure import GOOD_COHERENCE, Summary, measure

    stats, summary = MeasureStats(), Summary()
    started = time.monotonic()  # only for the speed in the summary; never in the output
    try:
        cfg = load_config(config)
        with out.open("w", encoding="utf-8") as f:
            for row in measure(cfg, stats):
                summary.add(row)
                f.write(json.dumps(row) + "\n")
    except (ValueError, KeyError, OSError, DecoderError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    took = max(time.monotonic() - started, 1e-9)

    def share(n: int) -> str:
        return f"{100 * n / summary.rows:.0f}%" if summary.rows else "-"

    typer.echo(
        f"{stats.seconds:.1f} s of IQ in {took:.1f} s ({stats.seconds / took:.2f}x real time); "
        f"{stats.messages} messages, {stats.measured} measured, {stats.too_late} came too late; "
        f"{summary.rows} rows from {len(summary.aircraft)} aircraft, {share(summary.located)} "
        f"with a position ({share(summary.own)} their own), {share(summary.coherent)} with "
        f"coherence >= {GOOD_COHERENCE}",
        err=True,
    )


def _site(text: str) -> tuple[float, float, float]:
    try:
        parts = [float(x) for x in text.split(",")]
    except ValueError as exc:
        raise typer.BadParameter(f"not LAT,LON[,HEIGHT_M]: {text}") from exc
    if len(parts) not in (2, 3) or not (-90 <= parts[0] <= 90 and -180 <= parts[1] <= 180):
        raise typer.BadParameter(f"not LAT,LON[,HEIGHT_M]: {text}")
    return (parts[0], parts[1], parts[2] if len(parts) == 3 else 0.0)


@app.command("fit")
def fit_command(
    measured: Annotated[
        Path, typer.Argument(exists=True, dir_okay=False, help="geometry measure output")
    ],
    site: Annotated[
        str, typer.Option(help="LAT,LON[,HEIGHT_M] of the reference antenna, or a guess")
    ],
    stream: str = "rx2",
    reference: Annotated[str, typer.Option(help="Name of the reference stream")] = "rx1",
    min_coherence: float = 0.8,
    fit_site: Annotated[bool, typer.Option(help="Also fit the site (east and north)")] = False,
    ground: Annotated[bool, typer.Option(help="Use aircraft on the ground too")] = False,
    radius_m: Annotated[float, typer.Option(help="Search the second antenna this far out")] = 5.0,
    out: Annotated[Path | None, typer.Option(help="Write the result as JSON")] = None,
) -> None:
    """Fit where the second antenna is (and its cable offset) from aircraft directions.

    Also fits on aircraft with odd addresses only and checks on the even ones it did not see.
    """
    import json

    import numpy as np

    from adsb_trust.drift.geometry import from_enu
    from adsb_trust.geometry.fit import Fit, fit, residuals, samples
    from adsb_trust.geometry.frame import moved

    where = _site(site)
    with measured.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    s = samples(rows, where, stream, min_coherence, ground)
    try:
        whole = fit(s, radius_m=radius_m, site=fit_site)
        odd = np.array([int(a, 16) % 2 == 1 for a in s.icao], dtype=bool)
        train, test = s.take(odd), s.take(~odd)
        half = fit(train, radius_m=radius_m, site=fit_site)
    except ValueError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e

    def check(f: Fit) -> dict[str, float]:
        signed = residuals(test, f.baseline_m, f.offset_deg, f.site_shift_m)
        res = np.degrees(np.abs(signed))
        z = test.w * np.exp(1j * signed)
        return {
            "r": round(float(abs(z.sum()) / test.w.sum()), 4),
            "within_20_deg": round(float(np.mean(res < 20)), 4),
            "median_abs_deg": round(float(np.median(res)), 2),
            "messages": len(test),
        }

    def describe(f: Fit) -> dict[str, object]:
        lat, lon, _ = moved(where, *f.site_shift_m)
        ref = (lat, lon, where[2])
        other = from_enu(f.baseline_m, ref)
        return {
            "positions": {
                # 9 decimals is 0.1 mm: the offset solver needs positions to about 1 cm
                reference: [round(ref[0], 9), round(ref[1], 9), round(ref[2], 4)],
                stream: [round(other[0], 9), round(other[1], 9), round(other[2], 4)],
            },
            "baseline_m": [round(x, 4) for x in f.baseline_m],
            "stderr_m": [round(x, 4) for x in f.stderr_m],
            "length_m": round(f.length_m, 4),
            "bearing_deg": round(f.bearing_deg, 1),
            "offset_deg": round(f.offset_deg, 1),
            "stderr_offset_deg": round(f.stderr_offset_deg, 2),
            "r": round(f.r, 4),
            **(
                {}
                if f.runner_up_r is None or f.runner_up_m is None
                else {
                    "runner_up_r": round(f.runner_up_r, 4),
                    "runner_up_m": [round(x, 3) for x in f.runner_up_m],
                }
            ),
            "site_shift_m": [round(x, 1) for x in f.site_shift_m],
            "stderr_site_m": [round(x, 1) for x in f.stderr_site_m],
            "site": [round(lat, 6), round(lon, 6)],
            "messages": f.samples,
        }

    a, held = describe(whole), check(half)
    result = {
        "stream": stream,
        "assumed_site": list(where),
        "fit_site": fit_site,
        "all": a,
        "odd_addresses": describe(half),
        "checked_on_even_addresses": held,
    }
    other = (
        f"next best peak {a['runner_up_r']}"
        if "runner_up_r" in a
        else "every start ended at this answer"
    )
    if out is not None:
        out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    typer.echo(
        f"{stream} relative to the reference: {a['baseline_m']} m east/north/up "
        f"(+/- {a['stderr_m']}), {a['length_m']} m at bearing {a['bearing_deg']} deg, cable offset "
        f"{a['offset_deg']} deg; fit R {a['r']} ({other}) from {a['messages']} messages"
    )
    if fit_site:
        typer.echo(
            f"site: {a['site']} (moved {a['site_shift_m']} m east/north, +/- {a['stderr_site_m']})"
        )
    pos = a["positions"]
    assert isinstance(pos, dict)
    typer.echo("for drift.toml (offset solver, docs/offset-solver.md):")
    for name, p in pos.items():
        typer.echo(f'  [[stream]] name = "{name}"  position = [{p[0]:.9f}, {p[1]:.9f}, {p[2]:.4f}]')
    typer.echo(
        f"fitted on odd addresses, checked on even: R {held['r']}, {held['within_20_deg']:.0%} "
        f"within 20 deg, median {held['median_abs_deg']} deg ({held['messages']} messages)"
    )
