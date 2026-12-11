from __future__ import annotations

from pathlib import Path

import pytest

from adsb_trust.pipeline.config import DecoderConfig, load_pipeline

REPO = Path(__file__).resolve().parents[3]


def test_repo_config_loads() -> None:
    cfg = load_pipeline(REPO / "configs" / "pipeline.toml")
    assert cfg.source == REPO / "configs" / "iq-source.toml"
    assert cfg.decoders == (DecoderConfig("readsb", "readsb"),)
    assert cfg.split.enabled and cfg.split.dir == REPO / "data/iq/captures"
    assert cfg.output.beast_port == 30005 and cfg.output.json_every_s == 1.0


def test_defaults_and_kinds(tmp_path: Path) -> None:
    p = tmp_path / "p.toml"
    p.write_text('[iq]\nsource = "/abs/src.toml"\n')
    cfg = load_pipeline(p)
    assert cfg.source == Path("/abs/src.toml")
    assert cfg.decoders[0].kind == "readsb" and not cfg.split.enabled
    assert cfg.split.dir == tmp_path / "data/iq/captures"
    assert cfg.output.json_dir is None and cfg.output.db_file is None
    p.write_text(
        '[iq]\nsource = "s.toml"\n[[decoder]]\nkind = "dump1090-fa"\nbeast_port = 4000\n'
        '[[decoder]]\nkind = "readsb"\nbinary = "/opt/readsb"\n'
    )
    cfg = load_pipeline(p)
    assert cfg.decoders == (
        DecoderConfig("dump1090-fa", "dump1090-fa", 4000),
        DecoderConfig("readsb", "/opt/readsb"),
    )


@pytest.mark.parametrize(
    ("text", "msg"),
    [
        ("[iq]\n", "source is required"),
        ('[iq]\nsource = "s"\n[[decoder]]\nkind = "rtl_adsb"\n', "unknown decoder"),
        ('decoder = []\n[iq]\nsource = "s"\n', "at least one"),
    ],
)
def test_errors(tmp_path: Path, text: str, msg: str) -> None:
    p = tmp_path / "p.toml"
    p.write_text(text)
    with pytest.raises(ValueError, match=msg):
        load_pipeline(p)
