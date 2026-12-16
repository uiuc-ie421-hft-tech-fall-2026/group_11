"""Choose the IQ source by config: a replayed file, a TCP stream, or a live Pluto+.

Every kind ends the same way: interleaved samples on stdout (or a FIFO), ready for
``readsb --device-type ifile --ifile - --iformat ...``. That is what makes file replay and a
live radio interchangeable: the decoder cannot tell them apart, and switching is a change to
``configs/iq-source.toml`` only.

The Pluto+ path uses Analog Devices' command-line tools: ``iio_attr`` tunes the receiver
(1090 MHz, 2.4 MS/s, automatic gain) and ``iio_readdev`` streams the two RX channels to stdout
over the network from the radio's ``iiod`` server. It has not yet been run against the
professor's hardware; the exact sample type (``le:s12/16>>4``, 12 bits LSB-aligned, which is
readsb's SC16Q11, or MSB-aligned, which is SC16) must be checked on the real board
(``iio_attr -u URI -c cf-ad9361-lpc voltage0``) and set in ``format``.

Sources:
    Analog Devices libiio and libiio-utils 0.25 (iio_attr, iio_readdev; options read from
    --help on 2026-12-10), https://github.com/analogdevicesinc/libiio ;
    Analog Devices AD9361 Linux driver documentation,
    https://analogdevicesinc.github.io/linux/drivers/iio-transceiver/ad9361.html
    (out_altvoltage0_RX_LO_frequency, in_voltage_sampling_frequency,
    in_voltage0_gain_control_mode with manual / fast_attack / slow_attack / hybrid),
    checked 2026-12-10.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from adsb_trust.iq.formats import IqFormat, parse_format

Kind = Literal["file", "tcp", "pluto"]
GainMode = Literal["manual", "fast_attack", "slow_attack", "hybrid"]


@dataclass(frozen=True)
class FileSource:
    path: Path
    format: IqFormat | None = None
    rate: float | None = None
    speed: float = 1.0
    loop: bool = False
    member: str | None = None  # one file inside the .tar.gz at ``path``


@dataclass(frozen=True)
class TcpSource:
    host: str
    port: int
    format: IqFormat = "sc16q11"
    reconnect: bool = True
    channels: int = 1  # receive channels interleaved in the stream
    rate: float = 2.4e6  # samples/s the stream carries (readsb needs 2.4 MS/s)


@dataclass(frozen=True)
class PlutoSource:
    uri: str = "ip:pluto.local"
    center_freq_hz: int = 1_090_000_000
    sample_rate_hz: int = 2_400_000
    gain_mode: GainMode = "slow_attack"
    gain_db: float | None = None  # only with gain_mode = "manual"
    buffer_samples: int = 65536
    format: IqFormat = "sc16q11"
    channels: int = 1  # 2 = both receive inputs, sample by sample (RX1 IQ, RX2 IQ, ...)

    def setup_commands(self) -> list[list[str]]:
        """iio_attr calls that tune the radio before streaming."""
        phy = ["iio_attr", "-u", self.uri]
        cmds = [
            [*phy, "-o", "-c", "ad9361-phy", "altvoltage0", "frequency", str(self.center_freq_hz)],
            [*phy, "-i", "-c", "ad9361-phy", "voltage0", "sampling_frequency",
             str(self.sample_rate_hz)],
            [*phy, "-i", "-c", "ad9361-phy", "voltage0", "gain_control_mode", self.gain_mode],
        ]  # fmt: skip
        if self.channels == 2:
            cmds.append(
                [*phy, "-i", "-c", "ad9361-phy", "voltage1", "gain_control_mode", self.gain_mode]
            )
        if self.gain_mode == "manual":
            if self.gain_db is None:
                raise ValueError("gain_db is required when gain_mode is manual")
            for rx in range(self.channels):
                cmds.append(
                    [*phy, "-i", "-c", "ad9361-phy", f"voltage{rx}", "hardwaregain",
                     f"{self.gain_db:g}"]
                )  # fmt: skip
        return cmds

    def stream_command(self) -> list[str]:
        return [
            "iio_readdev",
            "-u",
            self.uri,
            "-b",
            str(self.buffer_samples),
            "cf-ad9361-lpc",
            *(f"voltage{i}" for i in range(2 * self.channels)),
        ]


Source = FileSource | TcpSource | PlutoSource


def load_source(path: Path) -> Source:
    """Read ``[source] kind`` and the matching table from a TOML file (paths relative to it)."""
    data = tomllib.loads(path.read_text("utf-8"))
    kind = data.get("source", {}).get("kind")
    if kind not in ("file", "tcp", "pluto"):
        raise ValueError(f"{path}: [source] kind must be file, tcp or pluto, not {kind!r}")
    t = data.get(kind, {})

    def fmt(default: IqFormat | None) -> IqFormat | None:
        return parse_format(t["format"]) if "format" in t else default

    if kind == "file":
        if "path" not in t:
            raise ValueError(f"{path}: [file] path is required")
        p = Path(t["path"])
        return FileSource(
            path=p if p.is_absolute() else (path.parent / p),
            format=fmt(None),
            rate=float(t["rate"]) if "rate" in t else None,
            speed=float(t.get("speed", 1.0)),
            loop=bool(t.get("loop", False)),
            member=t.get("member"),
        )
    channels = int(t.get("channels", 1))
    if channels not in (1, 2):
        raise ValueError(f"{path}: channels must be 1 or 2")
    if kind == "tcp":
        return TcpSource(
            host=str(t.get("host", "127.0.0.1")),
            port=int(t["port"]),
            format=fmt("sc16q11") or "sc16q11",
            reconnect=bool(t.get("reconnect", True)),
            channels=channels,
            rate=float(t.get("rate", 2.4e6)),
        )
    gain_mode = t.get("gain_mode", "slow_attack")
    if gain_mode not in ("manual", "fast_attack", "slow_attack", "hybrid"):
        raise ValueError(f"{path}: unknown gain_mode {gain_mode!r}")
    return PlutoSource(
        uri=str(t.get("uri", "ip:pluto.local")),
        center_freq_hz=int(t.get("center_freq_hz", 1_090_000_000)),
        sample_rate_hz=int(t.get("sample_rate_hz", 2_400_000)),
        gain_mode=gain_mode,
        gain_db=float(t["gain_db"]) if "gain_db" in t else None,
        buffer_samples=int(t.get("buffer_samples", 65536)),
        format=fmt("sc16q11") or "sc16q11",
        channels=channels,
    )


def decoder_format(src: Source, file_format: IqFormat | None = None) -> IqFormat:
    """The sample format the decoder will see from this source."""
    if isinstance(src, FileSource):
        f = src.format or file_format
        if f is None:
            raise ValueError("file source format unknown")
        return f
    return src.format
