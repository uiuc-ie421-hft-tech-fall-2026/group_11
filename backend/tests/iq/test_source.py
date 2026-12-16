from pathlib import Path

import pytest

from adsb_trust.iq.source import (
    FileSource,
    PlutoSource,
    TcpSource,
    decoder_format,
    load_source,
)


def _cfg(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "src.toml"
    p.write_text(text)
    return p


def test_file_source_relative_path(tmp_path: Path) -> None:
    s = load_source(
        _cfg(tmp_path, '[source]\nkind="file"\n[file]\npath="iq/x"\nspeed=2\nloop=true\n')
    )
    assert isinstance(s, FileSource)
    assert s.path == tmp_path / "iq/x" and s.speed == 2 and s.loop and s.format is None
    s = load_source(
        _cfg(tmp_path, '[source]\nkind="file"\n[file]\npath="/a/b"\nformat="uc8"\nrate=1e6\n')
    )
    assert s == FileSource(Path("/a/b"), "uc8", 1e6)
    assert decoder_format(s) == "uc8"
    assert decoder_format(FileSource(Path("x")), "sc16") == "sc16"
    with pytest.raises(ValueError):
        decoder_format(FileSource(Path("x")))


def test_tcp_source(tmp_path: Path) -> None:
    s = load_source(_cfg(tmp_path, '[source]\nkind="tcp"\n[tcp]\nport=31001\n'))
    assert s == TcpSource("127.0.0.1", 31001)
    assert decoder_format(s) == "sc16q11"
    s = load_source(_cfg(tmp_path, '[source]\nkind="tcp"\n[tcp]\nport=1\nrate=2e6\n'))
    assert isinstance(s, TcpSource) and s.rate == 2e6


def test_pluto_source_commands(tmp_path: Path) -> None:
    s = load_source(_cfg(tmp_path, '[source]\nkind="pluto"\n[pluto]\nuri="ip:192.168.2.1"\n'))
    assert isinstance(s, PlutoSource)
    cmds = s.setup_commands()
    assert cmds[0][-3:] == ["altvoltage0", "frequency", "1090000000"]
    assert cmds[1][-3:] == ["voltage0", "sampling_frequency", "2400000"]
    assert cmds[2][-1] == "slow_attack" and len(cmds) == 3
    assert s.stream_command() == [
        "iio_readdev", "-u", "ip:192.168.2.1", "-b", "65536",
        "cf-ad9361-lpc", "voltage0", "voltage1",
    ]  # fmt: skip
    m = PlutoSource(gain_mode="manual", gain_db=40)
    assert m.setup_commands()[-1][-2:] == ["hardwaregain", "40"]
    with pytest.raises(ValueError):
        PlutoSource(gain_mode="manual").setup_commands()


def test_bad_configs(tmp_path: Path) -> None:
    for text in (
        '[source]\nkind="sdr"\n',
        '[source]\nkind="file"\n[file]\n',
        '[source]\nkind="pluto"\n[pluto]\ngain_mode="max"\n',
    ):
        with pytest.raises(ValueError):
            load_source(_cfg(tmp_path, text))


def test_committed_example_config_loads(repo: Path) -> None:
    s = load_source(repo / "configs" / "iq-source.toml")
    assert isinstance(s, FileSource)


def test_two_receive_channels(tmp_path: Path) -> None:
    s = load_source(_cfg(tmp_path, '[source]\nkind="pluto"\n[pluto]\nchannels=2\n'))
    assert isinstance(s, PlutoSource) and s.channels == 2
    assert s.stream_command()[-4:] == ["voltage0", "voltage1", "voltage2", "voltage3"]
    manual = PlutoSource(gain_mode="manual", gain_db=40, channels=2).setup_commands()
    assert [c[-3] for c in manual[-2:]] == ["voltage0", "voltage1"]
    with pytest.raises(ValueError, match="channels"):
        load_source(_cfg(tmp_path, '[source]\nkind="tcp"\n[tcp]\nport=1\nchannels=3\n'))


def test_pipeline_refuses_two_channels(tmp_path: Path) -> None:
    from adsb_trust.pipeline.run import describe_source

    with pytest.raises(ValueError, match="one channel"):
        describe_source(_cfg(tmp_path, '[source]\nkind="tcp"\n[tcp]\nport=1\nchannels=2\n'))
