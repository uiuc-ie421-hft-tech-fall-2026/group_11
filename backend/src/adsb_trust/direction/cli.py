"""``adsbt direction ...``: check that signals come from where aircraft claim to be (Phase 17).

Sources: none needed (command line only).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any

import typer

if TYPE_CHECKING:
    from adsb_trust.direction.model import Antennas, Track

app = typer.Typer(help="Signal direction and strength checks.", no_args_is_help=True)

Measured = Annotated[
    Path, typer.Argument(exists=True, dir_okay=False, help="geometry measure output")
]
FitFile = Annotated[
    Path, typer.Option("--fit", exists=True, dir_okay=False, help="geometry fit --out")
]


@app.callback()
def main() -> None:
    """Signal direction (Phase 17)."""


def _load(measured: Path, fit: Path, min_coherence: float) -> tuple[Antennas, Track]:
    import json

    from adsb_trust.direction.model import Antennas, track

    ant = Antennas.from_fit(fit)
    with measured.open(encoding="utf-8") as f:
        tr = track((json.loads(line) for line in f), ant, min_coherence)
    return ant, tr


@app.command("evaluate")
def evaluate_command(
    measured: Measured,
    fit: FitFile,
    min_coherence: float = 0.8,
    window_s: float = 60.0,
    max_false_alarm: float = 0.01,
    correct: Annotated[
        bool, typer.Option(help="Learn a direction-dependent phase correction (on odd addresses)")
    ] = True,
    out: Annotated[Path | None, typer.Option(help="Write the result as JSON")] = None,
) -> None:
    """False alarms on honest aircraft and fakes caught, settings chosen on odd addresses."""
    import json

    from adsb_trust.direction.check import Settings
    from adsb_trust.direction.evaluate import CAUGHT_BY_S, evaluate

    ant, tr = _load(measured, fit, min_coherence)
    try:
        got = evaluate(
            ant, tr, Settings(window_s=window_s), max_false_alarm=max_false_alarm, correct=correct
        )
    except ValueError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    if out is not None:
        out.write_text(json.dumps(got, indent=2) + "\n", encoding="utf-8")

    def pct(x: float | None) -> str:
        return "-" if x is None else f"{100 * x:.0f}%"

    def table(title: str, part: dict[str, Any]) -> None:
        head = "".join(f"{f'by {e:g} s':>10}" for e in CAUGHT_BY_S)
        typer.echo(f"\n{title}\n{'':34}{'checks':>8}{head}   (aircraft flagged at least once)")
        for name, v in [("honest aircraft (false alarms)", part["honest"]), *part["fakes"].items()]:
            cells = "".join(f"{pct(v[f'aircraft_flagged_by_{e:g}s']):>10}" for e in CAUGHT_BY_S)
            typer.echo(f"{name:34}{pct(v['flagged']):>8}{cells}")

    d = got["direction"]["settings"]
    typer.echo(
        f"chosen on {got['aircraft']['chosen_on']} aircraft, reported on "
        f"{got['aircraft']['reported_on']}; direction: score at least {d['min_score']:.2f} over "
        f"the last {d['window_s']:g} s, claims nearer than {d['min_range_km']:g} km not judged; "
        f"false alarms at most {d['max_false_alarm']:.0%} per check on the aircraft it was "
        f"chosen on"
    )
    m = got["direction"]["median_abs_residual_deg"]
    typer.echo(
        f"median phase error (reported aircraft): {m['plain_model']} deg with the plain model, "
        f"{m['used']} deg as used"
    )
    table("Direction: share flagged", got["direction"])
    if "strength" in got:
        st = got["strength"]
        pl = st["path_loss"]
        typer.echo(
            f"\nstrength: level = {pl['p0_db_at_1km']} dB - {10 * pl['exponent']:.1f} log10(km), "
            f"spread {pl['spread_db']} dB; flagged above {st['max_excess_db']} dB"
        )
        table("Strength: share flagged", st)


@app.command("check")
def check_command(
    measured: Measured,
    fit: FitFile,
    min_coherence: float = 0.8,
    window_s: float = 60.0,
    min_score: float = 0.3,
    min_range_km: float = 20.0,
    every_s: float = 10.0,
    chosen: Annotated[
        Path | None,
        typer.Option(
            "--settings",
            exists=True,
            dir_okay=False,
            help="direction evaluate --out: use its chosen settings and correction",
        ),
    ] = None,
    out: Annotated[Path, typer.Option(help="One JSON line per aircraft and check")] = Path(
        "direction.jsonl"
    ),
) -> None:
    """Verdict for every aircraft every ``every_s`` seconds, from its past ``window_s``."""
    import json
    from dataclasses import replace

    import numpy as np

    from adsb_trust.direction.check import Settings, verdict, window
    from adsb_trust.direction.evaluate import residuals
    from adsb_trust.direction.model import Correction

    ant, tr = _load(measured, fit, min_coherence)
    s = Settings(window_s, min_score, min_range_km=min_range_km)
    if chosen is not None:
        d = json.loads(chosen.read_text(encoding="utf-8"))["direction"]
        c = d["settings"]
        s = Settings(c["window_s"], c["min_score"], c["min_messages"], c["min_range_km"])
        if d.get("correction"):
            ant = replace(ant, correction=Correction.from_json(d["correction"]))
    res = residuals(ant, tr)
    counts: dict[str, int] = {}
    with out.open("w", encoding="utf-8") as f:
        for icao, sl in tr.aircraft():
            t, r, rng = tr.t[sl], res[sl], tr.range_km[sl]
            at = t[0] + every_s
            while at <= t[-1]:
                w = window(t, at, s.window_s)
                v = verdict(r[w], rng[w], s)
                row: dict[str, Any] = {
                    "t": round(at, 3),
                    "icao": icao,
                    "state": v.state,
                    "messages": v.messages,
                }
                if v.score is not None:
                    row["score"] = round(v.score, 4)
                if v.luck is not None:
                    row["luck"] = float(f"{v.luck:.3g}")
                f.write(json.dumps(row) + "\n")
                counts[v.state] = counts.get(v.state, 0) + 1
                at += every_s
    typer.echo(
        f"{len(tr.aircraft())} aircraft, median residual "
        f"{float(np.median(np.abs(res))) if len(res) else 0:.1f} deg; checks: "
        + ", ".join(f"{k} {v}" for k, v in sorted(counts.items()))
    )
