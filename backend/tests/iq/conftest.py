from __future__ import annotations

from pathlib import Path

import pytest

from adsb_trust.iq.files import IqInput, resolve
from adsb_trust.iq.synth import SynthConfig, write_synth


@pytest.fixture(scope="session")
def synth_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("synth") / "s"
    write_synth(SynthConfig(seconds=0.25, seed=3), out)
    return out


@pytest.fixture
def synth_input(synth_dir: Path) -> IqInput:
    return resolve(synth_dir)
