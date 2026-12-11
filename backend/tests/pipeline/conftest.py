from __future__ import annotations

import shutil
import socket
from pathlib import Path

import pytest

from adsb_trust.iq.synth import SynthConfig, write_synth

FIXTURES = Path(__file__).parent / "fixtures"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def need(*binaries: str) -> None:
    missing = [b for b in binaries if shutil.which(b) is None]
    if missing:
        pytest.skip(f"not on PATH: {', '.join(missing)} (scripts/build-decoders.sh)")


@pytest.fixture(scope="session")
def synth_rec(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """1 s of synthetic IQ, first burst after 0.2 s (so a client can connect first)."""
    out = tmp_path_factory.mktemp("pipe") / "syn"
    write_synth(SynthConfig(seconds=1.0, seed=5, lead_in_s=0.2), out)
    return out


def write_configs(
    tmp: Path,
    rec: Path,
    *,
    decoders: list[str],
    speed: float = 0,
    split: bool = True,
    json_dir: bool = False,
    db: bool = False,
) -> Path:
    (tmp / "src.toml").write_text(
        f'[source]\nkind = "file"\n[file]\npath = "{rec}"\nspeed = {speed}\n', "utf-8"
    )
    lines = ['[iq]\nsource = "src.toml"']
    for d in decoders:
        lines.append(f'[[decoder]]\nkind = "{d}"')
    lines.append(
        f"[output]\nbeast_port = {free_port()}\nsbs_port = {free_port()}\n"
        f"raw_port = {free_port()}"
        + ('\njson_dir = "json"' if json_dir else "")
        + (f'\ndb_file = "{FIXTURES / "aircraft-mini.csv.gz"}"' if db else "")
    )
    lines.append(f'[split]\nenabled = {"true" if split else "false"}\ndir = "caps"')
    cfg = tmp / "pipeline.toml"
    cfg.write_text("\n".join(lines) + "\n", "utf-8")
    return cfg
