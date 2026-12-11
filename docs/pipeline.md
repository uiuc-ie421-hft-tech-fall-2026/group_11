# Pipeline: IQ source → saved raw IQ → decoder(s) (Phase 3)

Phase 3 puts an off-the-shelf decoder behind the IQ source from [Phase 2](iq.md) and, at the
same time, saves the raw IQ to disk. One config file, [`configs/pipeline.toml`](../configs/pipeline.toml),
says which IQ source, which decoder(s), which ports, and whether to save raw IQ.

```
                                 ┌──► FIFO ──► mbuffer (record, 512 MB) ──► data/iq/captures/<name>/
 adsbt iq source ──► mbuffer ────┤                                          samples.sc16q11 + manifest.json
 (file, TCP, Pluto+)  (split)    └──► readsb ──► Beast :30005, SBS :30003, AVR :30002,
                                                 aircraft.json (with type from the aircraft DB)
```

## In plain words

The decoder (readsb, written by wiedehopf; or FlightAware's dump1090-fa) turns raw radio
samples into aircraft messages. We do not write our own decoder (that is Group 9's project).
`mbuffer` is a standard Linux tool that copies one stream to several places and can hold a large
memory buffer. We use it twice: one copy "splits" the samples between the decoder and the
recorder, and a second one ("record") holds up to 512 MB in memory in front of the disk, so if
the disk is briefly slow, the decoder keeps getting samples on time.
The saved copy is a normal IQ recording: it can be replayed later and gives the same messages.

## Quick start

```bash
sudo apt-get install -y build-essential pkg-config libzstd-dev zlib1g-dev libncurses-dev mbuffer
scripts/build-decoders.sh            # readsb and dump1090-fa into .tools/bin (about 10 s)
export PATH="$PWD/.tools/bin:$PATH"
scripts/fetch-aircraft-db.sh         # optional: registration and type for aircraft.json
cd backend
uv run adsbt iq synth ../data/iq/synth --seconds 30 --lead-in 2   # test IQ with known answers
uv run adsbt pipeline plan ../configs/pipeline.toml   # print the shell commands, start nothing
uv run adsbt pipeline up ../configs/pipeline.toml     # run until the IQ ends (or Ctrl-C)
```

While it runs, any Beast client can connect to port 30005 (for example
`nc 127.0.0.1 30005 | xxd | head`), and `data/live/json/aircraft.json` is rewritten every
second. That file is what the globe (Phase 4) reads.

`adsbt pipeline plan` prints the exact commands, so the same pipeline can be run by hand in a
shell. For one decoder with saving on, it is:

```bash
mkfifo /tmp/capture.fifo
mbuffer -q -v 1 -m 512M -i /tmp/capture.fifo -f -o data/iq/captures/NAME/samples.sc16q11 &
python -m adsb_trust iq source configs/iq-source.toml \
  | mbuffer -q -v 1 -m 16M -f -o /tmp/capture.fifo -f -o - \
  | readsb --device-type ifile --ifile - --iformat SC16Q11 --net --net-bind-address 127.0.0.1 \
      --net-bo-port 30005 --net-sbs-port 30003 --net-ro-port 30002 --quiet \
      --write-json data/live/json --write-json-every 1 --db-file data/aircraft-db/aircraft.csv.gz
```

## Choosing the decoder

`[[decoder]] kind` is `readsb` (default) or `dump1090-fa`. Both read the IQ from stdin
(`--ifile -`), so nothing else changes. Differences we measured on synthetic IQ (1 s, 436
bursts, 2026-12-11):

| | readsb 3.16.22 (5a43f40) | dump1090-fa (465e063) |
|-|-|-|
| Bursts decoded | 436 / 436 | 384 to 395 / 436 |
| Aircraft database (`--db-file`, gives `r` and `t` in aircraft.json) | yes | no |
| Default network ports | none (we set them) | 30002, 30003, 30005, 30001, 30004, 30104 (we set or turn off) |

readsb is the default because it decodes more and because the globe uses the aircraft type
to pick a 3D model. Both programs end with "Abnormal exit" and exit code 1 when the IQ input
ends; that is how they report end of file, not an error.

## Two decoders merged (optional)

With two `[[decoder]]` tables, each decoder gets its own copy of the IQ through a named pipe
(FIFO), serves Beast on an internal port (output port + 100, + 200, ...), and a network-only
readsb (the "merger") connects to both and serves the normal outputs:

```
                    ┌──► FIFO ──► readsb       :30105 ──┐
 source ──► mbuffer ┼──► FIFO ──► dump1090-fa  :30205 ──┴──► readsb (merger) ──► :30005, aircraft.json
  (split)           └──► FIFO ──► mbuffer (record) ──► capture file
```

What "merged" means here: aircraft.json has one record per aircraft (readsb's tracker drops
duplicate positions), but the Beast output carries every copy of every message (in the test,
436 from readsb plus 395 from dump1090-fa). That is deliberate: the database (Phases 5-6)
stores each frame once and one reception row per decoder or antenna, which is how signal
strength and decode rate are compared between receivers.

## Saved raw IQ

`[split] enabled = true` saves the IQ to `<dir>/<name>/samples.<format>` and, when the stream
ends, writes `manifest.json` with `origin.kind = "captured"`. The name is `--name` or
`capture-<UTC start time>`. At 2.4 MS/s that is 9.6 MB per second, about 35 GB per hour, so
check free disk space before long live runs. The test suite checks that the saved file is
byte-identical to the input, and therefore replays to exactly the same messages.

Why two mbuffers and not one: a single mbuffer with two outputs (`-o file -o -`) writes both
in step, so when the disk stalls, the decoder output stops too. We measured it (mbuffer
R20230301, 2026-12-11): with the file side stalled, the decoder side stopped after 96 KB of an
8 MB stream. With the split + record arrangement, the decoder side received all 8 MB at once
while the disk took nothing; the disk then got the whole 8 MB when it caught up. That check is
a test (`test_stalled_disk_does_not_stall_decoder`).

The record buffer (`buffer = "512M"`) holds about 53 seconds of samples. If the disk is slower
than 9.6 MB/s for longer than that, the recorder blocks, then the splitter, then the decoder
falls behind; a live radio would then drop samples. With several decoders, a slow decoder holds
the others back in the same way (decoders are much faster than real time, so this has not
mattered in tests).

## How the pieces are started

`adsbt pipeline up` starts the consumers first: decoder(s), then the merger, and waits until
their ports accept connections before the first sample flows, so a client that is already
connected sees every message. Stopping (end of input or Ctrl-C) goes the other way: source
first, then mbuffer, decoders and merger, so each stage sees a clean end of stream.

## Sources

- readsb, wiedehopf, GPL-3.0: https://github.com/wiedehopf/readsb (options from `readsb --help`
  at commit 5a43f40; end-of-input behaviour and duplicate handling in `track.c` observed and
  read 2026-12-11).
- dump1090-fa, FlightAware, GPL-2.0-or-later: https://github.com/flightaware/dump1090 (commit 465e063).
- mbuffer R20230301, Thomas Maier-Komor: https://man.archlinux.org/man/mbuffer.1.en (`-o` may
  be repeated; `-f` applies to the next `-o` only, which we checked by running it).
- tar1090-db (csv branch), wiedehopf, from the Mictronics aircraft database:
  https://github.com/wiedehopf/tar1090-db/tree/csv , https://www.mictronics.de/aircraft-database/
- POSIX `pipe()` and `mkfifo()`: The Open Group Base Specifications Issue 8,
  https://pubs.opengroup.org/onlinepubs/9799919799/
