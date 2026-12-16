import io
import tarfile
import time
from pathlib import Path

import numpy as np
import pytest

from adsb_trust.drift.config import DriftConfigError, StreamConfig, load_config
from adsb_trust.drift.streams import StreamSet

GOOD = """
reference = "rx1"
[location]
lat = 41.98
lon = -87.9
[drift]
window_s = 10
[[stream]]
name = "rx1"
source = "a.toml"
[[stream]]
name = "rx2"
source = "b.toml"
offset_samples = 3
[stream.test_drift]
phase_deg_per_min = 2
"""


def write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "drift.toml"
    p.write_text(text)
    return p


def test_load_config(tmp_path: Path) -> None:
    c = load_config(write(tmp_path, GOOD))
    assert c.settings.window_s == 10.0 and c.settings.method == "stopped_planes"
    (other,) = c.others
    assert other.source == tmp_path / "b.toml" and other.offset_samples == 3
    assert other.test_drift is not None and other.test_drift.phase_deg_per_min == 2.0


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('reference = "rx1"', 'reference = "rx9"', "not one of the streams"),
        ('name = "rx2"', 'name = "rx1"', "different names"),
        ("lat = 41.98\n", "", "lat and lon"),
        ("window_s = 10", "windw_s = 10", "unknown setting"),
        ("window_s = 10", 'window_s = "10"', "must be a float"),
        ("window_s = 10", "window_s = 0", "must be positive"),
        ("window_s = 10", "min_planes = 1.5", "must be a int"),
        ("offset_samples = 3", "offset_samples = -1", "not be negative"),
        ("offset_samples = 3", 'sync_group = "box2"', "do not share a clock"),
        ('source = "b.toml"', "", "source is missing"),
        ('name = "rx2"', "", "needs a name"),
    ],
)
def test_config_mistakes_are_explained(tmp_path: Path, old: str, new: str, message: str) -> None:
    with pytest.raises(DriftConfigError, match=message):
        load_config(write(tmp_path, GOOD.replace(old, new)))


def iq(n: int, first: int = 0) -> bytes:
    return np.arange(first, first + 2 * n, dtype="<i2").tobytes()


def source(folder: Path, name: str, data: bytes, rate: float = 2.4e6) -> Path:
    (folder / f"{name}.sc16q11").write_bytes(data)
    p = folder / f"{name}.toml"
    p.write_text(
        f'[source]\nkind = "file"\n[file]\npath = "{name}.sc16q11"\nrate = {rate}\nspeed = 0\n'
    )
    return p


def test_streams_are_read_in_step(tmp_path: Path) -> None:
    a = source(tmp_path, "a", iq(1000))
    b = source(tmp_path, "b", iq(905, first=-10))  # starts 5 samples earlier, ends sooner
    with StreamSet([StreamConfig("a", a), StreamConfig("b", b, offset_samples=5)]) as s:
        got = list(s.chunks(256))
    joined = [b"".join(c[i] for c in got) for i in (0, 1)]
    assert joined[0] == joined[1] == iq(900)
    assert [len(c[0]) // 4 for c in got] == [256, 256, 256, 132]


def test_archive_member_is_read_without_unpacking(tmp_path: Path) -> None:
    with tarfile.open(tmp_path / "x.tar.gz", "w:gz") as tar:
        for name, data in (("rx1.dat", iq(500)), ("rx2.dat", iq(500, 7))):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    streams = []
    for n in ("rx1", "rx2", "rx3"):
        p = tmp_path / f"{n}.toml"
        p.write_text(
            f'[source]\nkind = "file"\n[file]\npath = "x.tar.gz"\nmember = "{n}.dat"\n'
            'format = "sc16q11"\nrate = 2.4e6\nspeed = 0\n'
        )
        streams.append(StreamConfig(n, p))
    with StreamSet(streams[:2]) as s:
        got = list(s.chunks(400))
    assert b"".join(c[1] for c in got) == iq(500, 7)
    with StreamSet(streams[1:]) as s:  # rx3.dat does not exist
        assert list(s.chunks(400)) == []
    assert sorted(p.name for p in tmp_path.glob("*.dat")) == []


def test_two_channels_of_one_source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """As a Pluto+ sends them: RX1 I, RX1 Q, RX2 I, RX2 Q, ..."""
    p = tmp_path / "live.toml"
    p.write_text('[source]\nkind = "tcp"\n[tcp]\nport = 1\nchannels = 2\n')
    both = [StreamConfig("rx1", p, 0), StreamConfig("rx2", p, 1)]
    s = StreamSet(both)
    data = io.BytesIO(np.arange(4 * 100, dtype="<i2").tobytes())
    (src,) = s.sources.values()
    monkeypatch.setattr(src, "read", lambda n: data.read(n * 8))
    got = list(s.chunks(64))
    assert [len(c[0]) // 4 for c in got] == [64, 36]
    assert np.frombuffer(got[0][0], "<i2")[:4].tolist() == [0, 1, 4, 5]
    assert np.frombuffer(got[0][1], "<i2")[:4].tolist() == [2, 3, 6, 7]
    with pytest.raises(DriftConfigError, match="same source and channel"):
        StreamSet([both[0], both[0]])
    with pytest.raises(DriftConfigError, match="has 2 channel"):
        StreamSet([both[0], StreamConfig("rx3", p, 2)])
    with pytest.raises(DriftConfigError, match="share offset_samples"):
        StreamSet([both[0], StreamConfig("rx2", p, 1, offset_samples=1)])


def test_wrong_rate_is_refused(tmp_path: Path) -> None:
    a, b = source(tmp_path, "a", iq(10)), source(tmp_path, "b", iq(10), rate=2e6)
    with pytest.raises(DriftConfigError, match=r"need 2\.4 MS/s"):
        StreamSet([StreamConfig("a", a), StreamConfig("b", b)])


def test_speed_can_be_set_for_files(tmp_path: Path) -> None:
    """At real speed 0.5 s of samples take at least 0.5 s; the source file says 0 (fastest)."""
    a = source(tmp_path, "a", iq(1_200_000 // 1000) * 1000)
    b = source(tmp_path, "b", iq(1_200_000 // 1000) * 1000)
    with StreamSet([StreamConfig("a", a), StreamConfig("b", b)], speed=1) as s:
        chunks = s.chunks(12_000)
        next(chunks)
        start = time.monotonic()
        assert sum(1 for _ in chunks) == 99
    assert time.monotonic() - start > 0.4
