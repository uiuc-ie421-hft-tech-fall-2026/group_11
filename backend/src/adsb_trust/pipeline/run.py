"""Start, watch and stop the pipeline processes built by :mod:`adsb_trust.pipeline.commands`.

The processes are joined with ordinary OS pipes (``os.pipe``) and, for several decoders,
named pipes (FIFOs), exactly like the shell form that :meth:`Plan.shell` prints. Start order
is consumers first: decoders (and the merger) open their ports before any sample flows, so a
client that connects as soon as :meth:`Pipeline.start_decoders` returns sees every message.

When raw IQ is saved (``[split] enabled``), a manifest (kind ``captured``) is written next to
the samples once the stream ends, so the capture replays exactly like any other IQ file.

Sources:
    POSIX pipes and FIFOs: The Open Group Base Specifications Issue 8, ``pipe()`` and
    ``mkfifo()``, https://pubs.opengroup.org/onlinepubs/9799919799/ ;
    readsb fixed 2.4 MS/s demodulator rate: wiedehopf/readsb README ("--ifile" section),
    https://github.com/wiedehopf/readsb , read 2026-12-11.
"""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO

from adsb_trust.iq.files import resolve, write_manifest
from adsb_trust.iq.formats import IqFormat
from adsb_trust.iq.source import FileSource, PlutoSource, TcpSource, load_source
from adsb_trust.pipeline.commands import Plan, build_plan, internal_ports
from adsb_trust.pipeline.config import PipelineConfig
from adsb_trust.schema.iq import IqOrigin

DECODER_RATE_HZ = 2.4e6


@dataclass(frozen=True)
class SourceInfo:
    """What the decoder will receive, as far as the source config tells us."""

    fmt: IqFormat
    rate_hz: float
    center_freq_hz: float | None
    synthetic: bool
    description: str


def describe_source(path: Path) -> SourceInfo:
    src = load_source(path)
    if not isinstance(src, FileSource) and src.channels != 1:
        raise ValueError("the decoder pipeline takes one channel; use adsbt drift for several")
    if isinstance(src, FileSource):
        inp = resolve(src.path, fmt=src.format, rate=src.rate, member=src.member)
        synthetic = bool(inp.manifest and inp.manifest.synthetic)
        info = SourceInfo(
            inp.format, inp.sample_rate_hz, inp.center_freq_hz, synthetic,
            f"file {inp.path.name}",
        )  # fmt: skip
    elif isinstance(src, TcpSource):
        info = SourceInfo(src.format, src.rate, None, False, f"tcp {src.host}:{src.port}")
    else:
        assert isinstance(src, PlutoSource)
        info = SourceInfo(
            src.format, float(src.sample_rate_hz), float(src.center_freq_hz), False,
            f"pluto {src.uri}",
        )  # fmt: skip
    if abs(info.rate_hz - DECODER_RATE_HZ) > 1:
        raise ValueError(
            f"{info.description} is {info.rate_hz:g} S/s; the decoders need 2.4 MS/s "
            "(resample first)"
        )
    return info


def missing_binaries(plan: Plan) -> list[str]:
    """Programs the plan needs that are not on PATH (the source is this Python)."""
    argvs = [*plan.decoders, *(a for a in (plan.merger, plan.split, plan.recorder) if a)]
    names = sorted({a[0] for a in argvs})
    return [n for n in names if shutil.which(n) is None]


def wait_for_port(host: str, port: int, timeout_s: float = 10.0) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            with socket.create_connection((host, port), timeout=0.5):
                return
        except OSError:
            if time.monotonic() > deadline:
                raise TimeoutError(f"nothing listening on {host}:{port}") from None
            time.sleep(0.05)


@dataclass
class Pipeline:
    cfg: PipelineConfig
    info: SourceInfo
    capture_name: str = "capture"
    log: IO[str] | None = None
    procs: dict[str, subprocess.Popen[bytes]] = field(default_factory=dict)
    _tmp: tempfile.TemporaryDirectory[str] | None = None
    _source_fd: int | None = None
    _fifo_fds: list[int] = field(default_factory=list)
    plan: Plan | None = None

    def __post_init__(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="adsbt-pipeline-")
        self.plan = build_plan(
            self.cfg, self.info.fmt, run_dir=Path(self._tmp.name), capture_name=self.capture_name
        )

    def _spawn(self, name: str, argv: list[str], stdin: int | None, stdout: int | None) -> None:
        self.procs[name] = subprocess.Popen(
            argv,
            stdin=stdin if stdin is not None else subprocess.DEVNULL,
            stdout=stdout if stdout is not None else subprocess.DEVNULL,
            stderr=self.log if self.log is not None else None,
        )

    def start_decoders(self, ready_timeout_s: float = 10.0) -> None:
        """Start decoder(s), merger and recorder; wait until the output ports accept clients."""
        plan = self.plan
        assert plan is not None
        out = self.cfg.output
        if out.json_dir is not None:
            out.json_dir.mkdir(parents=True, exist_ok=True)
        if plan.capture is not None:
            plan.capture.parent.mkdir(parents=True, exist_ok=True)
        for f in plan.fifos:
            os.mkfifo(f)
            # Hold each FIFO open (read+write, so this never blocks) until the stream ends:
            # a reader's open() returns at once (so a decoder opens its ports), and no reader
            # sees end-of-file before mbuffer has started writing.
            self._fifo_fds.append(os.open(f, os.O_RDWR))
        if plan.merger is None:
            r, w = os.pipe()
            self._spawn("decoder", plan.decoders[0], r, None)
            os.close(r)
            self._source_fd = w
            wait_for_port("127.0.0.1", out.beast_port, ready_timeout_s)
        else:
            for i, argv in enumerate(plan.decoders):
                self._spawn(f"decoder{i}", argv, None, None)
            for p in internal_ports(self.cfg):
                wait_for_port("127.0.0.1", p.beast, ready_timeout_s)
            self._spawn("merger", plan.merger, None, None)
            wait_for_port("127.0.0.1", out.beast_port, ready_timeout_s)
            time.sleep(1.0)  # let the merger's --net-connector links come up
        if plan.recorder is not None:
            self._spawn("recorder", plan.recorder, None, None)

    def start_source(self) -> None:
        """Start the IQ source (and the split mbuffer): samples begin to flow."""
        plan = self.plan
        assert plan is not None
        to_decoder = self._source_fd  # stdin of the single decoder, None when merged
        self._source_fd = None
        if plan.split is None:
            assert to_decoder is not None
            self._spawn("source", plan.source, None, to_decoder)
            os.close(to_decoder)
            return
        r, w = os.pipe()
        self._spawn("split", plan.split, r, to_decoder)
        os.close(r)
        if to_decoder is not None:
            os.close(to_decoder)
        self._spawn("source", plan.source, None, w)
        os.close(w)

    def start(self, ready_timeout_s: float = 10.0) -> None:
        self.start_decoders(ready_timeout_s)
        self.start_source()

    def wait_stream_end(self, timeout_s: float | None = None) -> int:
        """Wait for the source, then for every stage after it to drain and exit."""
        rc = self.procs["source"].wait(timeout_s)
        if "split" in self.procs:
            self.procs["split"].wait(timeout_s)
        self._close_fifos()
        for name, p in self.procs.items():
            if name.startswith("decoder") or name == "recorder":
                p.wait(timeout_s)
        return rc

    def _close_fifos(self) -> None:
        for fd in self._fifo_fds:
            os.close(fd)
        self._fifo_fds.clear()

    def stop(self, grace_s: float = 3.0) -> None:
        """Stop everything, upstream first, so downstream stages see a clean end of stream.
        The recorder is given time to write out its buffer before it is stopped."""
        if self._source_fd is not None:
            os.close(self._source_fd)
            self._source_fd = None
        decoders = sorted(n for n in self.procs if n.startswith("decoder"))
        for name in ["source", "split", *decoders, "merger", "recorder"]:
            if name == "recorder":
                self._close_fifos()
            p = self.procs.get(name)
            if p is None or p.poll() is not None:
                continue
            if name != "recorder":
                p.terminate()
            try:
                p.wait(grace_s if name != "recorder" else 30.0)
            except subprocess.TimeoutExpired:
                p.terminate()
                try:
                    p.wait(grace_s)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
        self._close_fifos()
        if self._tmp is not None:
            self._tmp.cleanup()
            self._tmp = None

    def write_capture_manifest(self) -> Path | None:
        """Describe the saved IQ (if any); call after the stream has ended."""
        plan = self.plan
        assert plan is not None
        if plan.capture is None or not plan.capture.exists():
            return None
        write_manifest(
            plan.capture.parent,
            name=self.capture_name,
            fmt=self.info.fmt,
            sample_rate_hz=self.info.rate_hz,
            center_freq_hz=self.info.center_freq_hz,
            synthetic=self.info.synthetic,
            origin=IqOrigin(
                kind="captured", note=f"saved by adsbt pipeline from {self.info.description}"
            ),
            data_file=plan.capture.name,
        )
        return plan.capture.parent


def run(
    cfg: PipelineConfig,
    info: SourceInfo,
    *,
    capture_name: str,
    linger_s: float = 0.0,
    on_ready: Callable[[], None] | None = None,
    log: IO[str] | None = None,
) -> int:
    """Run until the stream ends (or Ctrl-C), then keep serving ``linger_s`` seconds."""
    pipe = Pipeline(cfg, info, capture_name=capture_name, log=log)
    rc = 0
    try:
        pipe.start_decoders()
        if on_ready is not None:
            on_ready()
        pipe.start_source()
        rc = pipe.wait_stream_end()
        if linger_s > 0 and "merger" in pipe.procs:
            time.sleep(linger_s)
    except KeyboardInterrupt:
        rc = 130
    finally:
        pipe.stop()
        pipe.write_capture_manifest()
    return rc
