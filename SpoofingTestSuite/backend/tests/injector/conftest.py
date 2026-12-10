from pathlib import Path

import pytest
from _support import small_config

from spoof_suite.sim.synth import write_synth


@pytest.fixture(scope="session")
def synth_rec(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A 10-minute synthetic recording with a known receiver."""
    d = tmp_path_factory.mktemp("synth")
    write_synth(small_config(d, duration=600, mean=20), 11, d / "rec")
    return d / "rec"
