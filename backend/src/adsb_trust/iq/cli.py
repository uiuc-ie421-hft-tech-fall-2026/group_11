"""``adsbt iq ...``: make, inspect, convert, replay, serve and read IQ streams."""

from __future__ import annotations

import asyncio
import contextlib
import json
import subprocess
import sys
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Annotated, BinaryIO

import typer

from adsb_trust.iq.files import IqInput
from adsb_trust.iq.formats import DECODER_FORMATS, FORMATS, IqFormat, parse_format
from adsb_trust.iq.source import PlutoSource

app = typer.Typer(help="IQ (raw radio samples): synth, inspect, convert, replay, serve, read.")

FmtOpt = Annotated[
    str | None, typer.Option("--format", help=f"Sample format: {', '.join(FORMATS)}")
]
RateOpt = Annotated[float | None, typer.Option("--rate", help="Sample rate in samples/s")]
CfOpt = Annotated[float | None, typer.Option("--center-freq", help="Centre frequency in Hz")]
OutStream = Annotated[
    str, typer.Option("--out", help="Where samples go: - for stdout, or a file or FIFO path")
]
SpeedOpt = Annotated[
    float, typer.Option(help="1 = real time, 4 = four times faster, 0 = as fast as possible")
]
LoopOpt = Annotated[bool, typer.Option("--loop", help="Start again at the end of the file")]


def _fmt(name: str | None) -> IqFormat | None:
    return parse_format(name) if name is not None else None


def _input(
    path: Path,
    fmt: str | None,
    rate: float | None,
    cf: float | None = None,
    member: str | None = None,
) -> IqInput:
    from adsb_trust.iq.files import IqInputError, resolve

    try:
        return resolve(path, fmt=_fmt(fmt), rate=rate, center_freq=cf, member=member)
    except IqInputError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e


@contextlib.contextmanager
def _sink(out: str) -> Iterator[BinaryIO]:
    if out == "-":
        yield sys.stdout.buffer
    else:
        with open(out, "wb") as f:  # a FIFO blocks here until the decoder opens it
            yield f


def _decoder_hint(fmt: IqFormat) -> str:
    if fmt in DECODER_FORMATS:
        return f"readsb --device-type ifile --ifile - --iformat {DECODER_FORMATS[fmt]}"
    return "convert first: adsbt iq convert ... --to sc16q11"


@app.command("synth")
def synth_cmd(
    out: Annotated[Path, typer.Argument(help="Output folder")],
    seconds: Annotated[float, typer.Option(help="Length")] = 2.0,
    seed: Annotated[int, typer.Option(help="Random seed")] = 0,
    rate_per_s: Annotated[float, typer.Option(help="Mean bursts per second")] = 300.0,
    amplitude: Annotated[float, typer.Option(help="Pulse amplitude, fraction of full scale")] = 0.3,
    noise: Annotated[float, typer.Option(help="Noise RMS per I/Q, fraction of full scale")] = 0.007,
    lead_in: Annotated[float, typer.Option(help="Seconds of noise before the first burst")] = 1e-3,
    fmt: FmtOpt = "sc16q11",
    traffic: Annotated[
        bool,
        typer.Option(
            "--traffic", help="Moving made-up aircraft around Chicago instead of fixed frames"
        ),
    ] = False,
    frame: Annotated[
        list[str], typer.Option("--frame", help="112-bit frame hex (repeatable; default: textbook)")
    ] = [],  # noqa: B006
) -> None:
    """Write synthetic ADS-B IQ with a known answer (truth.jsonl) for testing."""
    from adsb_trust.iq.synth import TEXTBOOK_FRAMES, SynthConfig, write_synth
    from adsb_trust.iq.traffic import DEMO_FLEET

    cfg = SynthConfig(
        seconds=seconds,
        seed=seed,
        rate_per_s=rate_per_s,
        amplitude=amplitude,
        noise_rms=noise,
        lead_in_s=lead_in,
        fmt=_fmt(fmt) or "sc16q11",
        frames=tuple(frame) or TEXTBOOK_FRAMES,
        traffic=DEMO_FLEET if traffic else (),
    )
    try:
        m = write_synth(cfg, out)
    except ValueError as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    bursts = m.synth.bursts if m.synth else 0
    typer.echo(f"wrote {out}: {m.samples} samples ({m.duration_s:g} s), {bursts} bursts")


@app.command("inspect")
def inspect_cmd(
    path: Annotated[Path, typer.Argument(exists=True)],
    fmt: FmtOpt = None,
    rate: RateOpt = None,
    center_freq: CfOpt = None,
    max_seconds: Annotated[
        float | None, typer.Option(help="Only measure levels over the first N seconds")
    ] = None,
) -> None:
    """Report format, rate, length, signal level, clipping and DC offset (JSON)."""
    from adsb_trust.iq.inspect import summarize

    src = _input(path, fmt, rate, center_freq)
    limit = int(max_seconds * src.sample_rate_hz) if max_seconds is not None else None
    s = summarize(src, max_samples=limit)
    d = s.as_dict()
    d["decoder_input"] = _decoder_hint(src.format)
    typer.echo(json.dumps(d, indent=2))


@app.command("convert")
def convert_cmd(
    path: Annotated[Path, typer.Argument(exists=True)],
    out: Annotated[Path, typer.Argument(help="Output IQ recording folder")],
    fmt: FmtOpt = None,
    rate: RateOpt = None,
    center_freq: CfOpt = None,
    to: Annotated[str, typer.Option("--to", help="Target format")] = "sc16q11",
    gain: Annotated[float, typer.Option(help="Multiply samples by this first")] = 1.0,
    name: Annotated[str | None, typer.Option(help="Recording name")] = None,
) -> None:
    """Convert an IQ file to another format and write an IQ recording folder with a manifest."""
    from adsb_trust.iq.files import samples_file, sha256_file, write_manifest
    from adsb_trust.iq.formats import convert_stream
    from adsb_trust.schema.iq import IqOrigin

    src = _input(path, fmt, rate, center_freq)
    dst = parse_format(to)
    out.mkdir(parents=True, exist_ok=True)
    with src.path.open("rb") as fi, (out / samples_file(dst)).open("wb") as fo:
        st = convert_stream(fi, src.format, fo, dst, gain=gain)
    synthetic = src.manifest.synthetic if src.manifest else False
    m = write_manifest(
        out,
        name=name or out.name,
        fmt=dst,
        sample_rate_hz=src.sample_rate_hz,
        center_freq_hz=src.center_freq_hz,
        synthetic=synthetic,
        origin=IqOrigin(
            kind="converted",
            file=src.path.name,
            format=src.format,
            sha256=sha256_file(src.path),
            note=f"gain={gain:g}" if gain != 1.0 else None,
        ),
        synth=src.manifest.synth if src.manifest else None,
        clipped_values=st.clipped_values,
    )
    if src.manifest and (src.path.parent / "truth.jsonl").exists():
        (out / "truth.jsonl").write_bytes((src.path.parent / "truth.jsonl").read_bytes())
    typer.echo(f"wrote {out}: {m.samples} samples, {st.clipped_values} clipped values")


@app.command("replay")
def replay_cmd(
    path: Annotated[Path, typer.Argument(exists=True)],
    fmt: FmtOpt = None,
    rate: RateOpt = None,
    speed: SpeedOpt = 1.0,
    loop: LoopOpt = False,
    chunk_ms: Annotated[float, typer.Option(help="Chunk length in ms")] = 10.0,
    out: OutStream = "-",
) -> None:
    """Play an IQ file at its sample rate to stdout or a FIFO, like a live radio."""
    from adsb_trust.iq.replay import replay_to

    src = _input(path, fmt, rate)
    with _sink(out) as sink:
        st = replay_to(sink, src, speed=speed, chunk_ms=chunk_ms, loop=loop)
    typer.echo(
        f"replayed {st.samples} samples in {st.loops} pass(es); worst lag {st.max_lag_s:.3f} s",
        err=True,
    )


@app.command("serve")
def serve_cmd(
    path: Annotated[Path, typer.Argument(exists=True)],
    fmt: FmtOpt = None,
    rate: RateOpt = None,
    host: Annotated[str, typer.Option(help="Listen address")] = "127.0.0.1",
    port: Annotated[int, typer.Option(help="Listen port")] = 31001,
    speed: SpeedOpt = 1.0,
    loop: LoopOpt = False,
    wait_for_client: Annotated[
        bool, typer.Option("--wait-for-client", help="Start the clock when the first client joins")
    ] = False,
) -> None:
    """Serve an IQ file over TCP at its sample rate, like a networked SDR."""
    from adsb_trust.iq.net import IqServer

    src = _input(path, fmt, rate)

    async def main() -> None:
        server = IqServer(src, speed=speed, loop=loop, wait_for_client=wait_for_client)
        await server.start(host, port)
        typer.echo(f"serving {src.path.name} ({src.format}) on {host}:{server.port}", err=True)
        st = await server.run()
        typer.echo(
            f"done: {st.replay.samples} samples, {st.clients_served} clients, "
            f"{st.clients_dropped_slow} dropped as too slow",
            err=True,
        )

    asyncio.run(main())


@app.command("read")
def read_cmd(
    address: Annotated[str, typer.Argument(help="HOST:PORT of an IQ stream")],
    fmt: FmtOpt = "sc16q11",
    out: OutStream = "-",
    reconnect: Annotated[bool, typer.Option(help="Reconnect when the stream drops")] = True,
) -> None:
    """Copy a TCP IQ stream to stdout or a FIFO in whole samples (for the decoder)."""
    from adsb_trust.iq.net import read_stream

    host, _, port = address.rpartition(":")
    if not host or not port.isdigit():
        typer.echo("error: address must be HOST:PORT", err=True)
        raise typer.Exit(2)
    with _sink(out) as sink:
        st = read_stream(host, int(port), sink, _fmt(fmt) or "sc16q11", reconnect=reconnect)
    typer.echo(f"read {st.bytes} bytes over {st.connections} connection(s)", err=True)


@app.command("source")
def source_cmd(
    config: Annotated[Path, typer.Argument(exists=True, dir_okay=False)],
    out: OutStream = "-",
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Print what would run, and the decoder command")
    ] = False,
    speed: Annotated[
        float | None, typer.Option(min=0, help="For a file: use this speed, not the config's")
    ] = None,
) -> None:
    """Run the IQ source named in a config file (file, tcp or pluto); samples go to --out."""
    from adsb_trust.iq.net import read_stream
    from adsb_trust.iq.replay import replay_to
    from adsb_trust.iq.source import FileSource, TcpSource, load_source

    try:
        src = load_source(config)
    except (ValueError, KeyError) as e:
        typer.echo(f"error: {e}", err=True)
        raise typer.Exit(2) from e
    if isinstance(src, FileSource):
        if speed is not None:
            src = replace(src, speed=speed)
        inp = _input(src.path, src.format, src.rate, member=src.member)
        plan = [
            f"replay {inp.path} ({inp.format}, {inp.sample_rate_hz:g} S/s, speed {src.speed:g})"
        ]
        fmt = inp.format
    elif isinstance(src, TcpSource):
        plan = [f"read tcp {src.host}:{src.port} ({src.format})"]
        fmt = src.format
    else:
        plan = [" ".join(c) for c in [*src.setup_commands(), src.stream_command()]]
        fmt = src.format
    if dry_run:
        for line in plan:
            typer.echo(line)
        typer.echo("decoder: " + _decoder_hint(fmt))
        return
    with _sink(out) as sink:
        if isinstance(src, FileSource):
            replay_to(sink, inp, speed=src.speed, loop=src.loop)
        elif isinstance(src, TcpSource):
            read_stream(src.host, src.port, sink, src.format, reconnect=src.reconnect)
        else:
            _run_pluto(src, sink)


def _run_pluto(src: PlutoSource, sink: BinaryIO) -> None:  # pragma: no cover - needs hardware
    for cmd in src.setup_commands():
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    with subprocess.Popen(src.stream_command(), stdout=subprocess.PIPE) as proc:
        assert proc.stdout is not None
        try:
            while data := proc.stdout.read(1 << 16):
                sink.write(data)
                sink.flush()
        except BrokenPipeError:
            proc.terminate()


if __name__ == "__main__":  # pragma: no cover
    app()
