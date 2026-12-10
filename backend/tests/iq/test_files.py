import json
from pathlib import Path

import numpy as np
import pytest

from adsb_trust.iq.files import IqInputError, resolve, samples_file, write_manifest
from adsb_trust.schema.iq import IqManifest, IqOrigin


def test_recording_folder(synth_dir: Path) -> None:
    src = resolve(synth_dir)
    assert src.format == "sc16q11" and src.sample_rate_hz == 2.4e6
    assert src.center_freq_hz == 1090e6 and src.manifest is not None
    assert src.samples == src.manifest.samples
    assert src.duration_s == pytest.approx(0.25)
    # explicit options win
    assert resolve(synth_dir, rate=1.2e6).sample_rate_hz == 1.2e6


def test_sigmf(tmp_path: Path) -> None:
    data = tmp_path / "cap.sigmf-data"
    data.write_bytes(np.zeros(8, "<f4").tobytes())
    meta = {
        "global": {"core:datatype": "cf32_le", "core:sample_rate": 2e6},
        "captures": [{"core:sample_start": 0, "core:frequency": 1.09e9}],
    }
    (tmp_path / "cap.sigmf-meta").write_text(json.dumps(meta))
    for p in (data, tmp_path / "cap.sigmf-meta"):
        src = resolve(p)
        assert (src.format, src.sample_rate_hz, src.center_freq_hz) == ("cf32", 2e6, 1.09e9)
        assert src.path == data and src.samples == 4
    meta["global"]["core:datatype"] = "ri8"
    (tmp_path / "cap.sigmf-meta").write_text(json.dumps(meta))
    with pytest.raises(IqInputError, match="datatype"):
        resolve(data)
    assert resolve(data, fmt="uc8").format == "uc8"


def test_bare_file(tmp_path: Path) -> None:
    f = tmp_path / "x.cu8"
    f.write_bytes(b"\x80" * 10)
    with pytest.raises(IqInputError, match="rate"):
        resolve(f)
    assert resolve(f, rate=2.4e6).format == "uc8"
    g = tmp_path / "x.bin"
    g.write_bytes(b"\x00" * 8)
    with pytest.raises(IqInputError, match="format"):
        resolve(g, rate=1e6)
    with pytest.raises(IqInputError, match="manifest"):
        resolve(tmp_path)
    with pytest.raises(IqInputError, match="does not exist"):
        resolve(tmp_path / "nope.sc16", rate=1e6)


def test_manifest_round_trip(tmp_path: Path) -> None:
    (tmp_path / samples_file("sc16")).write_bytes(b"\x00" * 40)
    m = write_manifest(
        tmp_path,
        name="t",
        fmt="sc16",
        sample_rate_hz=10.0,
        center_freq_hz=None,
        synthetic=False,
        origin=IqOrigin(kind="described"),
    )
    assert m.samples == 10 and m.duration_s == 1.0
    text = (tmp_path / "manifest.json").read_text()
    assert "center_freq_hz" not in text  # unknown values are omitted
    assert IqManifest.model_validate_json(text) == m
