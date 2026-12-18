from __future__ import annotations

import sys
from pathlib import Path

import pytest

from adsb_trust.pipeline.commands import (
    Ports,
    build_plan,
    decoder_argv,
    internal_ports,
    mbuffer_argv,
    merger_argv,
)
from adsb_trust.pipeline.config import (
    DecoderConfig,
    OutputConfig,
    PipelineConfig,
    SplitConfig,
)

P = Ports(1, 2, 3)


def test_readsb_argv() -> None:
    out = OutputConfig(json_dir=Path("j"), json_every_s=0.5, db_file=Path("db.csv.gz"))
    argv = decoder_argv(DecoderConfig(), "sc16q11", "-", P, out)
    assert argv[:5] == ["readsb", "--device-type", "ifile", "--ifile", "-"]
    assert argv[argv.index("--iformat") + 1] == "SC16Q11"
    assert argv[argv.index("--net-bo-port") + 1] == "1"
    assert argv[argv.index("--net-sbs-port") + 1] == "2"
    assert argv[argv.index("--net-ro-port") + 1] == "3"
    assert argv[argv.index("--net-bind-address") + 1] == "127.0.0.1"
    assert argv[-6:] == ["--write-json", "j", "--write-json-every", "0.5", "--db-file", "db.csv.gz"]
    assert "--net-verbatim" not in argv


def test_dump1090_argv() -> None:
    out = OutputConfig(host="0.0.0.0", db_file=Path("db"), verbatim=True)
    argv = decoder_argv(DecoderConfig("dump1090-fa", "d"), "uc8", "/f", P, out)
    assert argv[:3] == ["d", "--ifile", "/f"] and "--device-type" not in argv
    assert argv[argv.index("--iformat") + 1] == "UC8"
    assert argv[argv.index("--net-bind-address") + 1] == "0.0.0.0"
    assert "--net-ri-port" in argv and "--net-bi-port" in argv
    assert "--db-file" not in argv  # dump1090-fa has no aircraft database option
    assert argv[-1] == "--net-verbatim"


def test_internal_decoder_has_no_outputs() -> None:
    argv = decoder_argv(DecoderConfig(), "sc16", "f", P, None)
    assert argv[-1] == "--quiet" and "--write-json" not in argv


def test_cf32_rejected() -> None:
    with pytest.raises(ValueError, match="convert"):
        decoder_argv(DecoderConfig(), "cf32", "-", P, None)


def test_merger_and_mbuffer() -> None:
    m = merger_argv(OutputConfig(json_dir=Path("j")), [101, 102])
    assert m[0] == "readsb" and "--device-type" not in m
    assert m.count("--net-connector") == 2 and "127.0.0.1,102,beast_in" in m
    assert m[m.index("--net-bo-port") + 1] == "30005" and "--write-json" in m
    assert mbuffer_argv("mb", "1M", ["a", "-"]) == [
        "mb", "-q", "-v", "1", "-m", "1M", "-f", "-o", "a", "-f", "-o", "-",
    ]  # fmt: skip


def test_single_plan(tmp_path: Path) -> None:
    plan = build_plan(PipelineConfig(Path("s")), "sc16q11", run_dir=tmp_path)
    assert plan.split is None and plan.recorder is None and plan.capture is None
    assert plan.source == [sys.executable, "-m", "adsb_trust", "iq", "source", "s"]
    assert plan.shell().count(" | ") == 1 and "mkfifo" not in plan.shell()


def test_single_plan_saving(tmp_path: Path) -> None:
    cfg = PipelineConfig(Path("src.toml"), split=SplitConfig(True, tmp_path, buffer="1G"))
    plan = build_plan(cfg, "sc16q11", run_dir=tmp_path, capture_name="c1")
    cap_fifo = str(tmp_path / "capture.fifo")
    assert plan.capture == tmp_path / "c1" / "samples.sc16q11"
    assert plan.merger is None and plan.fifos == [tmp_path / "capture.fifo"]
    assert plan.split == mbuffer_argv("mbuffer", "16M", [cap_fifo, "-"])
    assert plan.recorder == [
        "mbuffer", "-q", "-v", "1", "-m", "1G", "-i", cap_fifo, "-f", "-o", str(plan.capture),
    ]  # fmt: skip
    sh = plan.shell().splitlines()
    assert sh[0].startswith("mkfifo") and sh[1].startswith("mbuffer") and sh[1].endswith("&")
    assert sh[2].count(" | ") == 2 and "readsb" in sh[2]


def test_merged_plan(tmp_path: Path) -> None:
    cfg = PipelineConfig(
        Path("s"),
        decoders=(DecoderConfig(), DecoderConfig("dump1090-fa", "dump1090-fa", 40005)),
    )
    assert internal_ports(cfg) == [Ports(30105, 30103, 30102), Ports(40005, 30203, 30202)]
    plan = build_plan(cfg, "sc16q11", run_dir=tmp_path)
    assert plan.fifos == [tmp_path / "iq-0.fifo", tmp_path / "iq-1.fifo"]
    assert plan.capture is None and plan.recorder is None and plan.merger is not None
    assert plan.split is not None and plan.split[-1] == str(tmp_path / "iq-1.fifo")
    assert plan.decoders[1][2] == str(tmp_path / "iq-1.fifo")
    sh = plan.shell().splitlines()
    assert sh[0].startswith("mkfifo") and sh[1].endswith(" &") and sh[3].endswith(" &")
    assert sh[-1].count(" | ") == 1


def test_location_goes_to_the_serving_decoder_and_merger() -> None:
    out = OutputConfig(lat=41.98, lon=-87.9)
    argv = decoder_argv(DecoderConfig(), "sc16q11", "-", P, out)
    assert argv[-4:] == ["--lat", "41.98", "--lon", "-87.9"]
    assert "--lat" not in decoder_argv(DecoderConfig(), "sc16q11", "-", P, None)
    assert "--lat" in merger_argv(out, [4000])
