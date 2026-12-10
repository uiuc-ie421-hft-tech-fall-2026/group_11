"""Write a recording directory: obs.jsonl[.gz] + manifest.json."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path

from adsb_trust import __version__
from adsb_trust.recording.jsonl import encode_lines
from adsb_trust.schema.capability import Capability
from adsb_trust.schema.manifest import (
    ConverterInfo,
    Counts,
    OutputInfo,
    ReceiverInfo,
    RecordingManifest,
    SourceInfo,
    TimeInfo,
)
from adsb_trust.schema.observation import Observation, validate

OBS_FILE = "obs.jsonl"
MANIFEST_FILE = "manifest.json"


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def manifest_json(manifest: RecordingManifest) -> str:
    return json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def write_recording(
    out_dir: Path,
    observations: Sequence[Observation],
    *,
    name: str,
    source: SourceInfo,
    converter_name: str,
    converter_options: dict[str, str | int | float | bool | None],
    pymodes_version: str | None,
    receiver: ReceiverInfo,
    synthetic: bool,
    time: TimeInfo,
    capabilities: set[Capability],
    skipped: dict[str, int] | None = None,
    gz: bool = False,
) -> RecordingManifest:
    """Validate, write and describe a recording. Same inputs always give the same bytes."""
    t_backwards = 0
    prev_t: float | None = None
    for i, obs in enumerate(observations):
        validate(obs)
        if obs.id != i:
            raise ValueError(f"observation ids must be 0..n-1 in order; line {i} has id {obs.id}")
        if prev_t is not None and obs.t < prev_t:
            t_backwards += 1
        prev_t = obs.t

    data = encode_lines((o.to_json_dict() for o in observations), gz=gz)
    out_dir.mkdir(parents=True, exist_ok=True)
    obs_name = OBS_FILE + (".gz" if gz else "")
    (out_dir / obs_name).write_bytes(data)

    counts = Counts(
        observations=len(observations),
        aircraft=len({o.icao for o in observations}),
        positions=sum(1 for o in observations if o.lat is not None),
        by_kind=dict(sorted(Counter(o.kind for o in observations).items())),
        by_src=dict(sorted(Counter(o.src for o in observations).items())),
        t_backwards=t_backwards,
        skipped=dict(sorted((skipped or {}).items())),
    )
    manifest = RecordingManifest(
        name=name,
        source=source,
        output=OutputInfo(file=obs_name, sha256=sha256_bytes(data)),
        converter=ConverterInfo(
            name=converter_name,
            version=__version__,
            pymodes_version=pymodes_version,
            options=dict(sorted(converter_options.items())),
        ),
        receiver=receiver,
        synthetic=synthetic,
        time=time,
        capabilities=sorted(capabilities, key=lambda c: c.value),
        counts=counts,
        t_min=min((o.t for o in observations), default=None),
        t_max=max((o.t for o in observations), default=None),
    )
    (out_dir / MANIFEST_FILE).write_text(manifest_json(manifest), encoding="utf-8")
    return manifest


def read_manifest(rec_dir: Path) -> RecordingManifest:
    return RecordingManifest.model_validate_json((rec_dir / MANIFEST_FILE).read_text("utf-8"))


def obs_path(rec_dir: Path) -> Path:
    for candidate in (OBS_FILE, OBS_FILE + ".gz"):
        if (rec_dir / candidate).exists():
            return rec_dir / candidate
    raise FileNotFoundError(f"no {OBS_FILE} in {rec_dir}")
