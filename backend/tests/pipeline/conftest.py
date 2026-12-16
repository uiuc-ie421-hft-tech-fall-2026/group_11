from __future__ import annotations

import contextlib
import shutil
import socket
from pathlib import Path

import pytest

from adsb_trust.iq.synth import SynthConfig, write_synth

FIXTURES = Path(__file__).parent / "fixtures"


def output_ports() -> tuple[int, int, int]:
    """Free (beast, raw, sbs) ports. The SBS port must not end in 5: readsb then also opens the
    ports ending in 6 to 9 (net_io.c), which may be taken."""
    for base in range(20000, 30000, 10):
        with contextlib.ExitStack() as held, contextlib.suppress(OSError):
            for port in range(base, base + 3):
                held.enter_context(socket.create_server(("127.0.0.1", port)))
            return base, base + 1, base + 2
    raise RuntimeError("no free ports")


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
    beast, raw, sbs = output_ports()
    lines.append(
        f"[output]\nbeast_port = {beast}\nsbs_port = {sbs}\nraw_port = {raw}"
        + ('\njson_dir = "json"' if json_dir else "")
        + (f'\ndb_file = "{FIXTURES / "aircraft-mini.csv.gz"}"' if db else "")
    )
    lines.append(f'[split]\nenabled = {"true" if split else "false"}\ndir = "caps"')
    cfg = tmp / "pipeline.toml"
    cfg.write_text("\n".join(lines) + "\n", "utf-8")
    return cfg
