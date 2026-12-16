"""Find out what an IQ input is (format, rate, centre frequency) and write IQ manifests.

An input can be:

* an IQ recording folder (``samples.<format>`` + ``manifest.json``, see schema/iq.py);
* a SigMF pair (``x.sigmf-data`` + ``x.sigmf-meta``), whose metadata gives the datatype,
  sample rate and centre frequency;
* one file inside a ``.tar.gz`` (``member``), read without unpacking the archive;
* a bare file, whose format comes from ``--format`` or its extension and whose rate must be
  given with ``--rate``.

Explicit options always win over what a file says about itself.

Sources:
    SigMF specification, https://github.com/sigmf/SigMF/blob/main/sigmf-spec.md
    (``global.core:datatype``, ``global.core:sample_rate``, ``captures[].core:frequency``).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import tarfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from adsb_trust.iq.formats import EXTENSIONS, SIGMF_DATATYPES, IqFormat, bytes_per_sample
from adsb_trust.schema.iq import IqManifest, IqOrigin, SynthInfo

MANIFEST_FILE = "manifest.json"


def samples_file(fmt: IqFormat) -> str:
    return f"samples.{fmt}"


@dataclass(frozen=True)
class IqInput:
    path: Path
    format: IqFormat
    sample_rate_hz: float
    center_freq_hz: float | None = None
    manifest: IqManifest | None = None
    member: str | None = None  # name inside the archive ``path``

    @contextlib.contextmanager
    def open(self) -> Iterator[IO[bytes]]:
        if self.member is None:
            with self.path.open("rb") as f:
                yield f
            return
        # "r|*" reads straight through, so nothing is unpacked to disk
        with tarfile.open(self.path, "r|*") as tar:
            for info in tar:
                if info.name == self.member and (inner := tar.extractfile(info)) is not None:
                    yield inner
                    return
        raise IqInputError(f"{self.path.name} has no file {self.member!r}")

    @property
    def samples(self) -> int:
        if self.member is not None:
            raise IqInputError("length unknown: reading from an archive")
        return self.path.stat().st_size // bytes_per_sample(self.format)

    @property
    def duration_s(self) -> float:
        return self.samples / self.sample_rate_hz


class IqInputError(ValueError):
    pass


def _sigmf_meta(path: Path) -> Path | None:
    if path.suffix == ".sigmf-data":
        meta = path.with_suffix(".sigmf-meta")
        return meta if meta.exists() else None
    if path.suffix == ".sigmf-meta":
        return path
    return None


def resolve(
    path: Path,
    *,
    fmt: IqFormat | None = None,
    rate: float | None = None,
    center_freq: float | None = None,
    member: str | None = None,
) -> IqInput:
    """Work out format, rate and centre frequency for ``path`` (see module docstring)."""
    manifest: IqManifest | None = None
    file_fmt: IqFormat | None = None
    file_rate: float | None = None
    file_cf: float | None = None
    data = path
    if member is not None:
        file_fmt = EXTENSIONS.get(Path(member).suffix.lower())
    elif path.is_dir():
        mpath = path / MANIFEST_FILE
        if not mpath.exists():
            raise IqInputError(f"{path} is a folder without {MANIFEST_FILE}")
        manifest = IqManifest.model_validate_json(mpath.read_text("utf-8"))
        data = path / manifest.data_file
        file_fmt, file_rate, file_cf = (
            manifest.format,
            manifest.sample_rate_hz,
            manifest.center_freq_hz,
        )
    elif (meta := _sigmf_meta(path)) is not None:
        doc = json.loads(meta.read_text("utf-8"))
        glob = doc.get("global", {})
        dtype = glob.get("core:datatype")
        if dtype not in SIGMF_DATATYPES and fmt is None:
            raise IqInputError(f"SigMF datatype {dtype!r} not supported; pass --format")
        file_fmt = SIGMF_DATATYPES.get(dtype)
        file_rate = glob.get("core:sample_rate")
        captures = doc.get("captures") or [{}]
        file_cf = captures[0].get("core:frequency")
        data = meta.with_suffix(".sigmf-data")
    else:
        file_fmt = EXTENSIONS.get(path.suffix.lower())
    final_fmt = fmt or file_fmt
    final_rate = rate if rate is not None else file_rate
    if final_fmt is None:
        raise IqInputError(f"cannot tell the sample format of {path.name}; pass --format")
    if final_rate is None:
        raise IqInputError(f"cannot tell the sample rate of {path.name}; pass --rate")
    if not data.exists():
        raise IqInputError(f"{data} does not exist")
    cf = center_freq if center_freq is not None else file_cf
    return IqInput(data, final_fmt, float(final_rate), cf, manifest, member)


def sha256_file(path: Path, block: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(block):
            h.update(chunk)
    return h.hexdigest()


def manifest_json(m: IqManifest) -> str:
    return json.dumps(m.model_dump(mode="json", exclude_none=True), indent=2, sort_keys=True) + "\n"


def write_manifest(
    out_dir: Path,
    *,
    name: str,
    fmt: IqFormat,
    sample_rate_hz: float,
    center_freq_hz: float | None,
    synthetic: bool,
    origin: IqOrigin,
    synth: SynthInfo | None = None,
    clipped_values: int | None = None,
    data_file: str | None = None,
) -> IqManifest:
    """Describe ``out_dir/<data_file>`` (default ``samples.<fmt>``, already written) in
    ``out_dir/manifest.json``."""
    data = out_dir / (data_file or samples_file(fmt))
    size = data.stat().st_size
    n = size // bytes_per_sample(fmt)
    m = IqManifest(
        name=name,
        data_file=data.name,
        format=fmt,
        sample_rate_hz=sample_rate_hz,
        center_freq_hz=center_freq_hz,
        samples=n,
        duration_s=n / sample_rate_hz,
        size_bytes=size,
        sha256=sha256_file(data),
        synthetic=synthetic,
        origin=origin,
        synth=synth,
        clipped_values=clipped_values,
    )
    (out_dir / MANIFEST_FILE).write_text(manifest_json(m), encoding="utf-8")
    return m
