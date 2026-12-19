"""Build the command lines for the pipeline: IQ source → mbuffer → decoder(s) → (merger).

Shapes, depending on the config:

    one decoder:            source | decoder
    one decoder, saving:    source | mbuffer(split) -o capture.fifo -o - | decoder
                            mbuffer(record) -i capture.fifo -o samples.<fmt>
    several decoders:       source | mbuffer(split) [-o capture.fifo] -o iq-0.fifo -o iq-1.fifo
                            decoder0 < iq-0.fifo, decoder1 < iq-1.fifo (each on its own port)
                            merger (readsb, network only) connects to both, serves the outputs

Why two mbuffers: one mbuffer with several ``-o`` outputs writes them in step, so a stalled
output (a slow disk) stalls the others (the decoder) after a few dozen KB. We measured this
with mbuffer R20230301 on 2026-12-11 (8 MB in; the fast output stopped at 96 KB). The split
mbuffer therefore feeds a second "record" mbuffer whose large memory buffer absorbs disk
stalls; the split side stays fast because the recorder always reads at once.

Every decoder reads IQ with ``--ifile`` from stdin or a FIFO. Ports are given explicitly:
readsb opens none by default, and dump1090-fa's defaults are switched off so two decoders can
run side by side.

Sources:
    readsb (wiedehopf) 3.16.22, ``readsb --help`` (--device-type ifile, --ifile, --iformat,
    --net, --net-bind-address, --net-bo-port, --net-sbs-port, --net-ro-port, --write-json,
    --write-json-every, --db-file, --net-verbatim, --net-connector IP,PORT,beast_in,
    --net-connector-delay; --lat, --lon read 2026-12-17),
    https://github.com/wiedehopf/readsb , read 2026-12-11;
    FlightAware dump1090-fa (master 465e063), ``dump1090 --help`` (--ifile, --iformat, --net,
    --net-*-port, --write-json; --lat, --lon read 2026-12-17),
    https://github.com/flightaware/dump1090 , read 2026-12-11;
    mbuffer R20230301 ``mbuffer -h`` (-m buffer memory, -o may be given several times, -f
    overwrite, -q quiet, -v 1 errors only), T. Maier-Komor,
    https://man.archlinux.org/man/mbuffer.1.en .
"""

from __future__ import annotations

import shlex
import sys
from dataclasses import dataclass
from pathlib import Path

from adsb_trust.iq.formats import DECODER_FORMATS, IqFormat
from adsb_trust.pipeline.config import DecoderConfig, OutputConfig, PipelineConfig


@dataclass(frozen=True)
class Ports:
    beast: int
    sbs: int
    raw: int


def source_argv(source_config: Path) -> list[str]:
    return [sys.executable, "-m", "adsb_trust", "iq", "source", str(source_config)]


def decoder_argv(
    dec: DecoderConfig,
    fmt: IqFormat,
    ifile: str,
    ports: Ports,
    out: OutputConfig | None,
) -> list[str]:
    """One decoder reading IQ from ``ifile`` ('-' is stdin). ``out`` adds JSON and database
    options (only for the decoder that serves the pipeline's outputs). Ports are bound to
    ``out.host`` (127.0.0.1 by default: this computer only); internal decoders always bind
    127.0.0.1."""
    if fmt not in DECODER_FORMATS:
        raise ValueError(f"decoders cannot read {fmt}; convert to sc16q11 first")
    if dec.kind == "readsb":
        argv = [dec.binary, "--device-type", "ifile", "--ifile", ifile]
    else:
        argv = [dec.binary, "--ifile", ifile]
    bind = out.host if out is not None else "127.0.0.1"
    argv += [
        "--iformat", DECODER_FORMATS[fmt], "--net", "--net-bind-address", bind,
        "--net-bo-port", str(ports.beast),
        "--net-sbs-port", str(ports.sbs),
        "--net-ro-port", str(ports.raw),
    ]  # fmt: skip
    if dec.kind == "dump1090-fa":
        argv += ["--net-ri-port", "0", "--net-bi-port", "0"]
    argv.append("--quiet")
    if out is not None:
        argv += _output_options(dec.kind, out)
    return argv


def _output_options(kind: str, out: OutputConfig) -> list[str]:
    argv: list[str] = []
    if out.json_dir is not None:
        argv += ["--write-json", str(out.json_dir), "--write-json-every", f"{out.json_every_s:g}"]
    if out.db_file is not None and kind == "readsb":
        argv += ["--db-file", str(out.db_file)]
    if out.verbatim:
        argv.append("--net-verbatim")
    if out.lat is not None and out.lon is not None:
        argv += ["--lat", f"{out.lat:g}", "--lon", f"{out.lon:g}"]
    return argv


def merger_argv(out: OutputConfig, inputs: list[int]) -> list[str]:
    """A network-only readsb that pulls Beast from each decoder and serves one stream."""
    argv = [out.merger_binary, "--net", "--net-bind-address", out.host]
    argv += ["--net-connector-delay", "1"]
    for port in inputs:
        argv += ["--net-connector", f"127.0.0.1,{port},beast_in"]
    argv += [
        "--net-bo-port", str(out.beast_port),
        "--net-sbs-port", str(out.sbs_port),
        "--net-ro-port", str(out.raw_port),
        "--quiet",
    ]  # fmt: skip
    return argv + _output_options("readsb", out)


def mbuffer_argv(binary: str, buffer: str, outputs: list[str]) -> list[str]:
    """``-f`` (open even if it exists: needed for FIFOs) applies only to the next ``-o``, so
    it is repeated for every output (checked with mbuffer R20230301)."""
    argv = [binary, "-q", "-v", "1", "-m", buffer]
    for o in outputs:
        argv += ["-f", "-o", o]
    return argv


SPLIT_BUFFER = "16M"  # the splitter only smooths scheduling; the recorder holds the big buffer


@dataclass(frozen=True)
class Plan:
    """Every process of the pipeline. Start order: decoders, merger, recorder, split, source."""

    decoders: list[list[str]]
    merger: list[str] | None
    split: list[str] | None
    recorder: list[str] | None
    source: list[str]
    fifos: list[Path]
    capture: Path | None

    def shell(self) -> str:
        """The same pipeline as shell commands, for the docs and for running by hand."""
        q = shlex.join
        if not self.fifos:
            return " | ".join(q(a) for a in (self.source, self.split, self.decoders[0]) if a)
        lines = ["mkfifo " + " ".join(shlex.quote(str(f)) for f in self.fifos)]
        lines += [q(d) + " &" for d in self.decoders if "-" not in d]
        if self.merger:
            lines.append(q(self.merger) + " &")
        if self.recorder:
            lines.append(q(self.recorder) + " &")
        stages = [self.source, self.split] + [d for d in self.decoders if "-" in d]
        lines.append(" | ".join(q(a) for a in stages if a))
        return "\n".join(lines)


def internal_ports(cfg: PipelineConfig) -> list[Ports]:
    """Ports for each decoder when merged: Beast from the config or output + 100 * (i + 1)."""
    o = cfg.output
    out = []
    for i, d in enumerate(cfg.decoders):
        step = 100 * (i + 1)
        out.append(Ports(d.beast_port or o.beast_port + step, o.sbs_port + step, o.raw_port + step))
    return out


def build_plan(
    cfg: PipelineConfig, fmt: IqFormat, *, run_dir: Path, capture_name: str = "capture"
) -> Plan:
    o = cfg.output
    src = source_argv(cfg.source)
    fifos: list[Path] = []
    split_outputs: list[str] = []
    capture: Path | None = None
    recorder: list[str] | None = None
    if cfg.split.enabled:
        capture = cfg.split.dir / capture_name / f"samples.{fmt}"
        cap_fifo = run_dir / "capture.fifo"
        fifos.append(cap_fifo)
        split_outputs.append(str(cap_fifo))
        recorder = [cfg.split.binary, "-q", "-v", "1", "-m", cfg.split.buffer, "-i", str(cap_fifo)]
        recorder += ["-f", "-o", str(capture)]
    if len(cfg.decoders) == 1:
        ports = Ports(o.beast_port, o.sbs_port, o.raw_port)
        decs = [decoder_argv(cfg.decoders[0], fmt, "-", ports, o)]
        merger = None
        split_outputs.append("-")
    else:
        inner = internal_ports(cfg)
        dec_fifos = [run_dir / f"iq-{i}.fifo" for i in range(len(cfg.decoders))]
        fifos += dec_fifos
        split_outputs += [str(f) for f in dec_fifos]
        decs = [
            decoder_argv(d, fmt, str(f), p, None)
            for d, f, p in zip(cfg.decoders, dec_fifos, inner, strict=True)
        ]
        merger = merger_argv(o, [p.beast for p in inner])
    split = None
    if split_outputs != ["-"]:
        split = mbuffer_argv(cfg.split.binary, SPLIT_BUFFER, split_outputs)
    return Plan(decs, merger, split, recorder, src, fifos, capture)
