import json
import math
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from typer.testing import CliRunner

from adsb_trust.cli import app
from adsb_trust.drift.config import load_config
from adsb_trust.geometry.fit import fit, grid, residuals, samples, weight
from adsb_trust.geometry.frame import FT, enu, moved, phase_deg, unit
from adsb_trust.geometry.measure import measure
from adsb_trust.geometry.simulate import GeoSimConfig, write_geo_sim

SITE = (41.8789, -87.6359, 180.0)
B = (1.9, -3.2, 0.05)  # made up, about the size of the real pair
OFFSET = 120.0


def rows(
    n: int = 1500, site: tuple[float, float, float] = SITE, noise_deg: float = 5.0, seed: int = 0
) -> list[dict[str, Any]]:
    """Messages of made-up aircraft (DE03xx), phases from the model plus noise."""
    rng = np.random.default_rng(seed)
    out = []
    for i in range(n):
        r, az = rng.uniform(5e3, 80e3), rng.uniform(0, 2 * math.pi)
        lat, lon, _ = moved(site, r * math.sin(az), r * math.cos(az))
        alt = float(rng.uniform(1000, 35000))
        u = unit(enu(site, lat, lon, alt * FT))
        ph = phase_deg(B, u, OFFSET + rng.normal(0, noise_deg))
        out.append(
            {
                "t": i * 0.1,
                "icao": f"de03{i % 40:02x}",
                "stream": "rx2",
                "phase_deg": ph,
                "coherence": 0.95,
                "lat": lat,
                "lon": lon,
                "alt_ft": alt,
                "position": "own",
            }
        )
    return out


def test_fits_the_baseline_and_offset() -> None:
    s = samples(rows(), SITE)
    f = fit(s, radius_m=4.0, up_m=0.2, max_grid_samples=600)
    assert f.baseline_m == pytest.approx(B, abs=0.01)
    assert abs((f.offset_deg - OFFSET + 180) % 360 - 180) < 2.0
    assert f.r > 0.98 and f.runner_up_r is not None and f.runner_up_r < 0.9
    assert f.length_m == pytest.approx(math.dist(B, (0, 0, 0)), abs=0.01)
    assert f.bearing_deg == pytest.approx(math.degrees(math.atan2(B[0], B[1])) % 360, abs=0.5)
    assert max(f.stderr_m) < 0.01 and f.site_shift_m == (0.0, 0.0)
    res = np.degrees(residuals(s, f.baseline_m, f.offset_deg))
    assert np.std(res) == pytest.approx(5.0, abs=1.0)


def test_finds_the_site_from_a_wrong_guess() -> None:
    guess = moved(SITE, 250.0, -150.0)  # the real site is 250 m west, 150 m north of the guess
    s = samples(rows(3000), guess)
    plain = fit(s, radius_m=4.0, up_m=0.2, max_grid_samples=600)
    f = fit(s, radius_m=4.0, up_m=0.2, max_grid_samples=600, site=True)
    assert f.site_shift_m == pytest.approx((-250.0, 150.0), abs=15.0)
    assert f.baseline_m == pytest.approx(B, abs=0.02)
    assert f.r > 0.97 > plain.r


def test_samples_keep_only_usable_rows() -> None:
    good = rows(3)
    other = dict(good[0], stream="rx3")
    weak = dict(good[0], coherence=0.5)
    nowhere = {k: v for k, v in good[0].items() if k not in ("lat", "lon")}
    no_alt = {k: v for k, v in good[0].items() if k != "alt_ft"}
    parked = dict(no_alt, ground=True)
    at_site = dict(good[0], lat=SITE[0], lon=SITE[1], alt_ft=SITE[2] / FT)
    data = [*good, other, weak, nowhere, no_alt, parked, at_site]
    assert len(samples(data, SITE)) == 3
    assert len(samples(data, SITE, ground=True)) == 4
    assert len(samples(data, SITE, stream="rx3")) == 1
    assert len(samples(data, SITE, min_coherence=0.4)) == 4


def test_small_pieces() -> None:
    assert weight(0.0) == 0.0 and weight(0.9) == pytest.approx(0.81 / 0.19)
    assert weight(1.0) == 50.0
    flat = grid(1.0, 0.5)
    assert len(flat) == 13 and set(flat[:, 2]) == {0.0}
    assert set(np.round(grid(1.0, 0.5, up_m=0.2, up_step_m=0.1)[:, 2], 6)) == {
        -0.2,
        -0.1,
        0.0,
        0.1,
        0.2,
    }
    with pytest.raises(ValueError, match="only 3 usable"):
        fit(samples(rows(3), SITE))
    lat, lon, h = moved(SITE, 1000.0, 1000.0)
    e, n, _ = enu(SITE, lat, lon, h)
    assert (e, n) == pytest.approx((1000.0, 1000.0), abs=0.5)


def test_simulated_antennas_end_to_end(tmp_path: Path) -> None:
    """IQ from antennas at known places, through readsb, back to where they are."""
    if shutil.which("readsb") is None:
        pytest.skip("readsb not on PATH (scripts/build-decoders.sh)")
    sim = GeoSimConfig(planes=20, seconds=10.0, seed=2)
    write_geo_sim(sim, tmp_path)
    s = samples(list(measure(load_config(tmp_path / "drift.toml"))), sim.site)
    f = fit(s, radius_m=4.0, up_m=0.4, max_grid_samples=800)
    a, b = sim.antennas
    want = tuple(x - y for x, y in zip(b.offset_m, a.offset_m, strict=True))
    assert f.baseline_m == pytest.approx(want, abs=0.01)
    assert abs((f.offset_deg - (b.phase_deg - a.phase_deg) + 180) % 360 - 180) < 2.0


def test_cli(tmp_path: Path) -> None:
    measured = tmp_path / "m.jsonl"
    measured.write_text("".join(json.dumps(r) + "\n" for r in rows(500)))
    out = tmp_path / "fit.json"
    args = ["geometry", "fit", str(measured), "--site", "41.8789,-87.6359,180", "--radius-m", "4"]
    res = CliRunner().invoke(app, [*args, "--fit-site", "--out", str(out)])
    assert res.exit_code == 0, res.output
    assert "site: [41.8789" in res.output and "checked on even" in res.output
    got = json.loads(out.read_text())
    assert got["all"]["baseline_m"] == pytest.approx(B, abs=0.02)
    rx1, rx2 = got["all"]["positions"]["rx1"], got["all"]["positions"]["rx2"]
    assert enu(tuple(rx1), *rx2) == pytest.approx(got["all"]["baseline_m"], abs=1e-3)
    assert 'name = "rx2"  position = [' in res.output
    assert got["checked_on_even_addresses"]["within_20_deg"] > 0.9
    res = CliRunner().invoke(app, args)
    assert res.exit_code == 0 and "next best peak" in res.output and "site:" not in res.output
    res = CliRunner().invoke(app, [*args[:3], "--site", "nowhere"])
    assert res.exit_code == 2
    res = CliRunner().invoke(app, [*args[:3], "--site", "95,0"])
    assert res.exit_code == 2
    few = tmp_path / "few.jsonl"
    few.write_text("".join(json.dumps(r) + "\n" for r in rows(5)))
    res = CliRunner().invoke(app, ["geometry", "fit", str(few), "--site", "41.8789,-87.6359"])
    assert res.exit_code == 2 and "usable messages" in res.output
