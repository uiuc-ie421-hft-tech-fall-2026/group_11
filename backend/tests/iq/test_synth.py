from pathlib import Path

import numpy as np
import pytest

from adsb_trust.iq.formats import to_complex
from adsb_trust.iq.synth import (
    TEXTBOOK_FRAMES,
    SynthConfig,
    burst_envelope,
    check_frames,
    generate,
    write_synth,
)


def _bytes(cfg: SynthConfig) -> bytes:
    _, chunks = generate(cfg, chunk_samples=50_000)
    return b"".join(chunks)


def test_same_seed_same_bytes_and_chunking_does_not_matter() -> None:
    cfg = SynthConfig(seconds=0.1, seed=5)
    a = _bytes(cfg)
    _, chunks = generate(cfg, chunk_samples=1 << 20)
    assert a == b"".join(chunks)
    assert a != _bytes(SynthConfig(seconds=0.1, seed=6))
    assert len(a) == 240_000 * 4


def test_ppm_pattern_matches_bits() -> None:
    """Each bit's pulse is in the first half for 1 and the second half for 0."""
    fs = 2.4e6 * 10  # finer grid so half-bits are resolved
    hexmsg = TEXTBOOK_FRAMES[0]
    k0, env = burst_envelope(hexmsg, 0.0, fs)
    assert k0 == 0
    bits = np.unpackbits(np.frombuffer(bytes.fromhex(hexmsg), np.uint8))
    per_us = int(fs / 1e6)
    for i, bit in enumerate(bits):
        a = (8 + i) * per_us
        first, second = env[a : a + per_us // 2].sum(), env[a + per_us // 2 : a + per_us].sum()
        assert (first > second) == bool(bit), i
    # preamble pulses at 0, 1.0, 3.5, 4.5 us, nothing at 2 us
    assert env[0] > 0.9 and env[per_us] > 0.9 and env[2 * per_us] == 0
    # pulse energy is preserved by the box filter: (4 + 112) pulses x 0.5 us
    assert env.sum() / per_us == pytest.approx(116 * 0.5, rel=1e-6)


def test_noise_and_amplitude_levels() -> None:
    cfg = SynthConfig(seconds=0.05, seed=1, rate_per_s=1e-9, noise_rms=0.01)
    bursts, chunks = generate(cfg)
    z = to_complex(b"".join(chunks), "sc16q11")
    quiet = z[int(0.003 * 2.4e6) :]  # after the single burst at 1 ms
    assert np.std(quiet.real) == pytest.approx(0.01, rel=0.1)
    assert len(bursts) <= 1


def test_write_synth(tmp_path: Path) -> None:
    m = write_synth(SynthConfig(seconds=0.2, seed=2, fmt="uc8"), tmp_path / "s")
    truth = (tmp_path / "s" / "truth.jsonl").read_text().splitlines()
    assert m.synth is not None and m.synth.bursts == len(truth) > 0
    assert m.synthetic and m.format == "uc8" and m.samples == 480_000
    assert m.synth.frames == sorted(TEXTBOOK_FRAMES)


def test_check_frames() -> None:
    assert check_frames([TEXTBOOK_FRAMES[0].lower()]) == [TEXTBOOK_FRAMES[0]]
    with pytest.raises(ValueError, match="CRC"):
        check_frames(["8D485020994409940838175B284E"])
    with pytest.raises(ValueError, match="112-bit"):
        check_frames(["5D4840D6202CC3"])
    with pytest.raises(ValueError, match="no frames"):
        check_frames([])


def test_lead_in_delays_first_burst() -> None:
    bursts, _ = generate(SynthConfig(seconds=0.1, seed=5, lead_in_s=0.05))
    assert bursts[0].t == 0.05 and all(b.t >= 0.05 for b in bursts)
