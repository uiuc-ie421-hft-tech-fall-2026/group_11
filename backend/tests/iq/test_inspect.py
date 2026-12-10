from pathlib import Path

import numpy as np
import pytest

from adsb_trust.iq.files import IqInput
from adsb_trust.iq.formats import from_complex
from adsb_trust.iq.inspect import summarize


def _file(tmp_path: Path, z: np.ndarray, fmt: str = "sc16q11") -> IqInput:
    data, _ = from_complex(z, fmt)  # type: ignore[arg-type]
    p = tmp_path / f"x.{fmt}"
    p.write_bytes(data)
    return IqInput(p, fmt, 1000.0)  # type: ignore[arg-type]


def test_tone_level(tmp_path: Path) -> None:
    z = 0.5 * np.exp(2j * np.pi * np.arange(1000) / 10)
    s = summarize(_file(tmp_path, z))
    assert s.mean_power_dbfs == pytest.approx(-6.02, abs=0.05)
    assert s.clipped_fraction == 0 and s.duration_s == 1.0
    assert abs(s.dc_offset_i) < 1e-3 and "center_freq_hz" not in s.as_dict()


def test_clipping_dc_and_limit(tmp_path: Path) -> None:
    z = np.full(100, 2.0 + 0.1j)
    s = summarize(_file(tmp_path, z, "uc8"))
    assert s.clipped_fraction == 0.5
    s = summarize(_file(tmp_path, np.zeros(10)), max_samples=4)
    assert s.mean_power_dbfs is None and s.samples == 10
    s = summarize(_file(tmp_path, np.full(10, 0.25)), max_samples=4)
    assert s.dc_offset_i == pytest.approx(0.25, abs=1e-3)


def test_empty(tmp_path: Path) -> None:
    p = tmp_path / "e.sc16"
    p.write_bytes(b"")
    s = summarize(IqInput(p, "sc16", 1.0))
    assert s.samples == 0 and s.mean_power_dbfs is None and s.clipped_fraction == 0
