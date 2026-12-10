from pathlib import Path

import pytest
from _support import REPO, small_config

ATTACKS = REPO / "configs" / "attacks"


def write_suite(d: Path, *, recording: Path | None = None, seeds: tuple[int, ...] = (1,)) -> Path:
    """A tiny suite: 7-minute synthetic bases (long enough for events), ghost and dup_icao."""
    synth = small_config(d, events=None, duration=420, mean=12)
    extra = ""
    if recording is not None:
        extra = f'''
[[bases]]
id = "rec"
split = "dev"
recording = "{recording}"

[[groups]]
kind = "attack"
bases = ["rec"]
specs = ["{ATTACKS}/ghost-t2.toml", "{ATTACKS}/dup-icao-30km-t2.toml"]
seeds = [7]
'''
    text = f'''
name = "tiny"
[test_rf]
power_offset_db = 3.0

[[bases]]
id = "dev-a"
split = "dev"
synth = "{synth}"
seed = 1

[[bases]]
id = "dev-ev"
split = "dev"
synth = "{synth}"
seed = 2
events = ["dropout"]

[[bases]]
id = "dev-c"
split = "dev"
synth = "{synth}"
seed = 3
events = []

[[bases]]
id = "test-a"
split = "test"
synth = "{synth}"
seed = 4

[[groups]]
kind = "attack"
bases = ["dev-a"]
specs = ["{ATTACKS}/ghost-t2.toml", "{ATTACKS}/dup-icao-30km-t2.toml"]
seeds = {list(seeds)}

[[groups]]
kind = "attack"
bases = ["test-a"]
specs = ["{ATTACKS}/ghost-t2.toml"]
seeds = [100]

[[groups]]
kind = "clean"
bases = ["dev-c"]

[[groups]]
kind = "hard_negative"
bases = ["dev-ev"]
{extra}'''
    p = d / "suite.toml"
    p.write_text(text)
    return p


@pytest.fixture(scope="session")
def tiny_suite(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A built tiny suite with 6 ghost seeds (enough positive groups for the probe)."""
    from spoof_suite.scenarios.build import build_suite

    d = tmp_path_factory.mktemp("suite")
    build_suite(write_suite(d, seeds=(1, 2)), d / "out")
    return d / "out"
