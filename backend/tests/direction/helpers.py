import json
import math
from pathlib import Path
from typing import Any

import numpy as np

from adsb_trust.direction.model import Antennas
from adsb_trust.geometry.frame import FT, moved

SITE = (41.881, -87.643, 180.0)
ANT = Antennas(SITE, (2.0, -3.3, -0.07), 270.0)


def rows(
    planes: int = 12, seconds: float = 120.0, noise_deg: float = 15.0, seed: int = 0
) -> list[dict[str, Any]]:
    """Made-up aircraft (DE04xx) on straight lines; phase from the model plus noise."""
    rng = np.random.default_rng(seed)
    out = []
    for k in range(planes):
        r0, az = rng.uniform(10e3, 60e3), rng.uniform(0, 2 * math.pi)
        e0, n0 = r0 * math.sin(az), r0 * math.cos(az)
        heading, speed = rng.uniform(0, 2 * math.pi), rng.uniform(100, 230)  # m/s
        alt = float(rng.uniform(3000, 35000))
        for t in np.arange(rng.uniform(0, 1), seconds, 0.5):
            e, n = e0 + speed * t * math.sin(heading), n0 + speed * t * math.cos(heading)
            lat, lon, _ = moved(SITE, e, n)
            p = np.array([[e, n, alt * FT - SITE[2]]])
            ph = float(ANT.expected_deg(p)[0]) + rng.normal(0, noise_deg)
            level = -10.0 - 20 * math.log10(math.hypot(e, n) / 1000) + rng.normal(0, 3)
            out.append(
                {
                    "t": round(float(t), 3),
                    "icao": f"de04{k:02x}",
                    "stream": "rx2",
                    "phase_deg": (ph + 180) % 360 - 180,
                    "coherence": 0.95,
                    "lat": lat,
                    "lon": lon,
                    "alt_ft": alt,
                    "position": "own",
                    "level_db": level,
                }
            )
    return out


def write(tmp: Path, data: list[dict[str, Any]]) -> tuple[Path, Path]:
    measured, fit = tmp / "m.jsonl", tmp / "fit.json"
    measured.write_text("".join(json.dumps(r) + "\n" for r in data))
    fit.write_text(
        json.dumps(
            {
                "stream": "rx2",
                "assumed_site": [41.0, -87.0, SITE[2]],
                "all": {
                    "site": [SITE[0], SITE[1]],
                    "baseline_m": list(ANT.baseline_m),
                    "offset_deg": ANT.offset_deg,
                },
            }
        )
    )
    return measured, fit
