# IQ source (Phase 2)

The first stage of the pipeline: raw radio samples ("IQ") from a recorded file, a TCP stream or
a live Pluto+, delivered at the radio's real rate to an off-the-shelf decoder.

```
 adsbt iq replay FILE ─┐
 adsbt iq read HOST:PORT ├──► stdout or FIFO ──► readsb --device-type ifile --ifile - --iformat SC16Q11
 adsbt iq source CONFIG ─┘
```

## In plain words

A software-defined radio turns the radio band around 1090 MHz into pairs of numbers, I and Q,
2.4 million pairs per second. A file of those numbers is a recording of the raw radio signal.
Playing the file back at the same rate makes it look exactly like the live radio to the
decoder, so everything after this stage (decoder, globe, database) can be built and tested
before we have live access. Switching to the live radio later only changes
`configs/iq-source.toml`.

## Sample formats

IQ files have no header, so the format has to be known. We use readsb's names and scaling, so
what we write is exactly what readsb reads ([formats.py](../backend/src/adsb_trust/iq/formats.py)):

| Name | Layout | Full scale | readsb `--iformat` |
|------|--------|-----------|--------------------|
| `sc16q11` | int16 I, int16 Q, little-endian | 2048 (12-bit ADC, Pluto) | `SC16Q11` |
| `sc16` | int16 I, int16 Q, little-endian | 32768 | `SC16` |
| `uc8` | uint8 I, uint8 Q, centred on 127.5 | 127.5 | `UC8` |
| `cf32` | float32 I, float32 Q | 1.0 | not readable: convert first |

At 2.4 MS/s, `sc16q11` is 9.6 MB per second (the professor's 13-minute recording is about 7.5 GB).

## IQ recordings

An IQ recording is a folder with `samples.<format>` and `manifest.json`
([schema](schema/iq-manifest.v1.json)): format, sample rate, centre frequency (left out when
unknown), length, sha256, whether the signal is synthetic, and where it came from. Commands
also accept a SigMF pair (`x.sigmf-data` + `x.sigmf-meta`) or a bare file with `--format`
(or a known extension such as `.cu8`, `.cs16`, `.cf32`) and `--rate`.

## Commands

All are `uv run --project backend adsbt iq ...` from the repository root.

```bash
# 2 s of synthetic ADS-B with a known answer (truth.jsonl lists every burst)
adsbt iq synth data/iq/synth --seconds 2 --seed 0
# wrote data/iq/synth: 4800000 samples (2 s), 576 bursts

# Six made-up aircraft (SYN001-SYN006, addresses DE0001-DE0006) flying straight lines around
# Chicago: position, velocity and identification messages, with true positions in truth.jsonl
# (adsb_trust/iq/traffic.py). This is what the globe demo uses.
adsbt iq synth data/iq/synth --traffic --seconds 300 --lead-in 2

# What is in a file: format, rate, length, level in dBFS, clipping, DC offset
adsbt iq inspect data/iq/synth

# Convert a GNU Radio complex-float capture to readsb's format, with a manifest
adsbt iq convert capture.cf32 data/iq/capture --rate 2.4e6 --center-freq 1.09e9 --to sc16q11

# Real-time replay into readsb (prints every decoded frame)
adsbt iq replay data/iq/synth | readsb --device-type ifile --ifile - --iformat SC16Q11 --raw
# --speed 4 plays four times faster, --speed 0 as fast as possible, --loop repeats

# Through a FIFO instead of a pipe
mkfifo /tmp/iq.fifo
readsb --device-type ifile --ifile /tmp/iq.fifo --iformat SC16Q11 --raw &
adsbt iq replay data/iq/synth --out /tmp/iq.fifo

# The "mock socket stream": serve the file over TCP like a networked radio
adsbt iq serve data/iq/synth --port 31001 --loop          # terminal 1
adsbt iq read 127.0.0.1:31001 | readsb --device-type ifile --ifile - --iformat SC16Q11 --raw

# Whatever configs/iq-source.toml says (file, tcp or pluto)
adsbt iq source configs/iq-source.toml --dry-run           # shows what would run
adsbt iq source configs/iq-source.toml | readsb --device-type ifile --ifile - --iformat SC16Q11 --net
```

## Behaviour worth knowing

- **Pacing.** The replayer waits until each chunk is due (`start + samples_sent / rate`), so
  delays never add up. Measured 2026-12-10: a 60 s file took 60.28 s including program start-up;
  a 1 s file is checked in the tests to take 0.98-1.10 s.
- **TCP server.** Every client gets the stream from the moment it connects, like a radio (no
  history). A client that cannot keep up is disconnected and counted, so it never slows the
  others. `--wait-for-client` starts the clock at the first connection, which is handy for demos
  and tests. Without `--loop` the server closes all clients when the file ends.
- **TCP client.** Writes only whole samples, so I and Q never swap after a reconnect; reconnects
  with backoff from 0.5 s to 8 s.
- **readsb exits at the end of its input.** Use `--loop` (or restart readsb) for continuous demos.
- **Wall clock.** The replayer and server are the only parts of the project that use the wall
  clock on purpose; the bytes they send never depend on it.

## Live Pluto+ (not yet tested on the hardware)

`kind = "pluto"` tunes the radio with `iio_attr` (RX LO 1090 MHz, 2.4 MS/s, automatic gain
`slow_attack`) and streams both RX channels with `iio_readdev ... cf-ad9361-lpc voltage0
voltage1` from the radio's `iiod` server. Before first use, check the sample type on the real
board with `iio_attr -u ip:HOST -c cf-ad9361-lpc voltage0`: 12 bits LSB-aligned is `sc16q11`,
MSB-aligned is `sc16`. readsb's own Pluto driver (`make PLUTOSDR=yes`, `--device-type plutosdr`)
is the fallback if piping drops samples.

## Checked end to end (2026-12-10, readsb wiedehopf 3.16.22, commit 5a43f40)

| Path | Bursts written | Decoded by readsb | Wall time for 3 s of samples |
|------|---------------|-------------------|------------------------------|
| `iq replay \| readsb` | 832 | 832 | 3.30 s |
| `iq serve` → `iq read \| readsb` | 832 | 832 | 3.27 s |

The test `test_readsb_decodes_every_synthetic_burst` repeats this check whenever `readsb` is on
the PATH (Phase 3 builds it in CI).

## Sources

- J. Sun, *The 1090 Megahertz Riddle*, 2nd ed., 2021, https://mode-s.org/decode/ (waveform, example frames).
- readsb (wiedehopf), https://github.com/wiedehopf/readsb , `convert.c`, `sdr_ifile.c` at 5a43f40.
- Analog Devices libiio / libiio-utils 0.25 (`iio_attr`, `iio_readdev`), https://github.com/analogdevicesinc/libiio .
- Analog Devices AD9361 driver documentation, https://analogdevicesinc.github.io/linux/drivers/iio-transceiver/ad9361.html .
- SigMF specification, https://github.com/sigmf/SigMF/blob/main/sigmf-spec.md .
- More in `.planning/research/PIPELINE.md`.
