"""Shared test helpers (importable because pytest adds tests/ to sys.path)."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]  # SpoofingTestSuite/
MAIN = Path(__file__).resolve().parents[3]  # repository root (core pipeline)
PROFILE = REPO / "fixtures" / "profiles" / "hesperus_testtxt.profile.json"
TESTTXT_REC = MAIN / "fixtures" / "recordings" / "hesperus_testtxt"


def small_config(
    tmp_path: Path, events: list[str] | None = None, duration: int = 300, mean: int = 15
) -> Path:
    """A shorter, smaller copy of configs/synth/chicago-20min.toml."""
    text = (REPO / "configs/synth/chicago-20min.toml").read_text()
    text = text.replace("duration_s = 1200", f"duration_s = {duration}")
    text = text.replace("mean_aircraft = 80", f"mean_aircraft = {mean}")
    text = text.replace('profile = "../../fixtures', f'profile = "{REPO}/fixtures')
    text = text.replace("types = []", f"types = {events or []}")
    p = tmp_path / f"small-{duration}-{mean}.toml"
    p.write_text(text)
    return p
