# Phase 5: Live Pipeline and Globe - Context

**Gathered:** 2026-12-10
**Status:** Ready for planning (decisions below were made by Claude at its discretion; Matthew can override any of them in PR review)

> Paths: Phase 1 (plan 01-01, Task 1) renames `legacy/` to `group_10_project-main/`. These docs use the new path. Until Phase 1 lands, read `group_10_project-main/` as `legacy/`.

<domain>
## Phase Boundary

The live track of the project: data comes in over TCP the way a real receiver sends it, runs through detectors, and shows up on the 3D globe colored by trust.

```
fake feed server ──TCP──► relay: source adapter ─► tracker ─► detectors ─► alert policy ─► 1 Hz snapshot ──WS──► globe
(replays a recording       (Beast / SBS / obs)    (track_id)  (mock now,   (threshold +                         (trust colors,
 or scenario; later the                                        real later)  hysteresis)                           alerts, details,
 professor's receiver)                                                                                            method switcher)
```

In scope:
1. A fake dump1090 feed server that replays a canonical recording or scenario over TCP with its original timing (LIVE-01).
2. A relay that connects to a feed (fake now, the professor's later), turns bytes into `Observation`s, runs detectors, and serves results over WebSocket (LIVE-02, LIVE-03, LIVE-04).
3. The Hesperus Cesium globe, extended (not rewritten) to color aircraft by trust, key them by track id, switch methods, and show alerts and per-detector reasons (VIZ-01..05).

Out of this phase: replay controls, seek, and the ground-truth overlay (Phase 6); scoring and the leaderboard (Phases 3-4); raw-frame spoof injection and the CPR method (v2). No RF transmission and no injected data ever goes to the professor's receiver or any shared port.

**In plain words:** we build a pretend radio receiver that plays back recorded data, a middleman program that grades every aircraft as it arrives, and the map that shows the grades. When the professor sends his connection details, we point the middleman at his receiver instead of the pretend one by editing one config file.

**Starts after Phase 1.** Plans 05-01 to 05-05 need only the Phase 1 contracts, which are implemented on PR #2's branch (`claude/project-thread-qbc9p8`, checked 2026-12-10): `schema/observation.py`, `schema/verdict.py`, `schema/capability.py`, `plugin_api/{detector,track,mock}.py`, `wire/beast.py` (`BeastFrame`, `encode_frame`, `BeastReader.feed`), `wire/sbs.py` (`parse_line` only; no writer yet), `config.py` (`load_receiver_config`), `docs/protocol/ws-v1.md`, `CREDITS.md`, `.planning/CONVENTIONS.md`. Plan 05-06 waits for Phase 3 (plugin host) and Phase 4 (`live.toml`).

</domain>

<decisions>
## Implementation Decisions

### Where the globe code lives
- **D-01:** Copy `group_10_project-main/cesium_app/` to a new top-level `web/` in one commit with no edits (so the diff of every later change is readable), then change only `web/`. `group_10_project-main/` stays a read-only reference, as Phase 1 decided. **Decided by Matthew on 2026-12-10 (decision card: "Copy into a new web/ folder").**
- **D-01a (credit, Matthew's cite-everything rule):** The copied globe is Group 10's Hesperus work (UIUC, Spring 2025; Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT, (c) 2025 Derek Warner). The copy commit also adds `web/LICENSE` (their MIT text, unchanged, which the MIT license requires) and `web/README.md` opening with a "Based on Hesperus by Group 10" section that says which files came from them and links `CREDITS.md`. Every JS module split out of their `app.js` keeps a header comment `// Adapted from Group 10 Hesperus, cesium_app/src/app.js (MIT). See CREDITS.md.` and lists what we changed. `CREDITS.md`'s Hesperus table gets rows for `web/` and the relay's reuse of their `/ws` protocol. A test (extending Phase 1's `test_citations.py`) checks the header on every `web/src/**/*.js` file derived from theirs, and that `web/LICENSE` exists.
- **D-02:** Keep vanilla JS + Vite + Cesium (no React, no TypeScript migration; `types.ts` is updated as documentation only). Upgrade pins to current releases at the copy: `cesium@1.148.1`, `vite@8.4.2`, add `vite-plugin-static-copy@4.1.1` to serve Cesium's Workers/Assets locally instead of from unpkg, and drop the duplicate Cesium 1.120 CDN `<script>` from `index.html` (the app loads Cesium twice today). Node 22 LTS (Cesium 1.148 requires Node >= 22).
- **D-03:** Split `app.js` into small modules so the logic can be unit-tested without WebGL: `ws/client.js` (connect, reconnect, ping, topic dispatch), `state/store.js` (aircraft by `track_id`, pure data), `state/trust.js` (score/status → band), `state/alerts.js` (alert list, independent of entity lifecycle), `globe/entities.js` (the only module that touches Cesium entities), `ui/*.js` (panels, method switcher). `app.js` becomes the wiring file.

### Fake feed server (LIVE-01)
- **D-04:** `adsbt feed-server RECORDING_DIR --protocol beast|sbs|obs --host 127.0.0.1 --port N --speed 1.0 [--loop]`. Defaults match dump1090: Beast 30005, SBS 30003; the `obs` protocol defaults to 30047. It binds `127.0.0.1` unless `--host` says otherwise.
- **D-05:** Three output protocols, because our data is not all raw frames:
  - `beast`: only for recordings whose observations carry `raw` (Beast captures). Re-frames them with Phase 1's `encode_frame`, signal byte from `rssi_dbfs`, 12 MHz MLAT counter from `t`, heartbeat frame every second when idle. Refuses with a clear message if the recording has no raw frames (the encoder needed to make raw frames from decoded data is v2, RAW-01).
  - `sbs`: any recording. A new `wire/sbs.py` `format_line()` (inverse of Phase 1's `parse_line`, round-trip tested) writes dump1090-style `MSG,1/3/4` CRLF lines from decoded fields, local time in the configured time zone. Carries no RSSI or integrity fields, exactly like real SBS.
  - `obs`: any recording. One canonical `Observation` JSON per line (the Phase 1 obs.jsonl row). This is a **test-only protocol** that keeps every field (RSSI, NIC/NACp), so scenarios built by Phase 2 (decoded-level, no raw frames) can be shown live with the full detector set. It is labeled as non-dump1090 in the docs, in `adsbt feed-server --help`, and in the WS `session.source`.
- **D-06:** Timing: frames are sent at their recorded `t` offsets divided by `--speed`, using a monotonic clock in the feed server only (never in detectors). Every connected client gets the same live stream from "now" (no per-client history), like real dump1090.
- **D-07:** `--loop` never rewinds time silently. At the end of a recording the server closes all client connections, waits 2 s, and starts again. The relay sees a feed reset, reconnects, and clears tracker and detector state (avoids the "every aircraft teleports" false-alarm storm, Anti-Pattern 8).

### Relay sources (LIVE-02, LIVE-04)
- **D-08:** One `Source` interface (`async def observations() -> AsyncIterator[Observation | FeedReset]`) with adapters `BeastTcpSource`, `SbsTcpSource`, `ObsTcpSource`, `BeastUdpSource`, and `FileSource` (reads obs.jsonl at recorded pace, for tests and demos without sockets). Each adapter declares its capability set from Phase 1's `Capability` enum (Beast: all incl. `rssi_per_message`, `integrity`, `raw_frames`, `per_message`; SBS: `position`, `velocity`, `identity`, `per_message` only; obs: copied from the recording's manifest).
- **D-09:** Which feed to use lives only in `configs/receiver.toml` `[feed]` (`protocol`, `transport` tcp|udp, `host`, `port`), created by Phase 1 with placeholders. `adsbt relay` reads it; `--feed beast://host:port` style flags override it for one run. Switching to the professor's receiver = editing `[feed]` (LIVE-04). A test proves the relay builds the right adapter from each config shape with no code change.
- **D-10:** TCP client: capped exponential backoff reconnect (0.5 s → 30 s), bounded `asyncio.Queue` (10k observations) between socket and pipeline with drop-oldest and a dropped counter shown in `session.stats`. Malformed input is counted and skipped, never raised.
- **D-11:** Live time base: `t` = host receive time (`time.time()` at read, in the adapter only) for Beast/SBS; the Beast MLAT counter is used only to order frames within one read (STACK.md §2). For the `obs` protocol, `t` = receive time too, and the recording's original `t` is kept as `t_src` in the session log. Detectors still never read a clock: the adapter stamps time, the engine passes it in.
- **D-12:** Decoding reuses Phase 1 ingest code (stateless pyModeS `decode()`, own CPR pairing, no reasonableness filter). If Phase 1 exposes only file converters, plan 05-02 refactors the per-frame decode into a function both the converter and the live adapter call, without changing converter output (Phase 1 byte-identity tests guard this).
- **D-13:** `adsbt capture --out DIR` tees the professor's raw Beast bytes plus receive times into a `.beast` + `.recv.jsonl` pair that Phase 1's converter can read. This is how we get the real capture the roadmap keeps waiting on.

### Relay engine (LIVE-02, LIVE-03, VIZ-03 server side)
- **D-14:** One engine library, no I/O, driven by the asyncio relay (Architecture Pattern 1): `LiveEngine.feed(obs) -> list[Event]` = tracker → verdict source → alert policy. The same class can be driven from a file in tests, which is what Phase 6's parity test will need.
- **D-15:** **Tracker** (`adsb_trust/tracking/`), implementing Phase 1's `TrackView` Protocol. One ICAO normally has one track whose `track_id` is the bare hex (as in Phase 1's ws-v1 example). A new track `hex#1` (then `#2`, ...) is opened when a position from that ICAO cannot be the same aircraft as every existing track (implied speed > 1500 kt from the last position of each, the envelope pyModeS's `PipeDecoder` uses, after a 2 s minimum gap; see 05-RESEARCH.md §5). A position is assigned to the nearest physically plausible track. Tracks with no message for 60 s of event time are dropped. Non-position messages go to the most recently updated track of that ICAO. *Coordination:* Phase 3 also needs a tracker for the plugin host. Whichever phase executes first builds `adsb_trust/tracking/`; the other reuses it. This plan owns the duplicate-ICAO split rule because VIZ-03 is here.
- **D-16:** **Verdict source** interface `VerdictSource.on_obs(obs, track) -> list[Verdict]` and `reset()`. Plans 05-03 to 05-05 use `MockVerdictSource` (wraps Phase 1's `MockDetector`, plus a second seeded instance named `mock_b` so the method switcher has two methods to switch between). Plan 05-06 adds `HostVerdictSource` (Phase 3 plugin host). Capability gating (LIVE-03): before calling a detector, the source compares `meta.requires` with the feed's capabilities and emits `status: "na"` verdicts itself; this check is in the engine, so a detector that forgets it still cannot score on SBS.
- **D-17:** **Alert policy**: EVAL-08 (Phase 3) defines the shared threshold-plus-hysteresis policy. If Phase 3's policy exists when 05-03 runs, import it. If not, 05-03 builds it at `adsb_trust/policy/alert.py` with this default: raise when `score < threshold` (detector's `default_threshold`), clear when `score >= threshold + 0.1` held for 10 s of event time; `warming`/`na`/`error` never raise or clear. Phase 3 then adopts it. One policy, never per-detector logic (Anti-Pattern 7).

### WebSocket protocol (finishes Phase 1's ws-v1)
- **D-18:** Phase 1 wrote `docs/protocol/ws-v1.md`: `aircraft` snapshots carry `t` (event time), `track_id` and `verdicts: {detector: {score, status, reasons:[{code, message, severity}]}}`; `alerts` and `session` are marked "sketch, finalised in Phase 5". Phase 5 finalises those two sketches without changing anything Phase 1 fixed, and owns the server. Server: `websockets` 17.4 asyncio API (`websockets.asyncio.server.serve`, `broadcast`), path `/ws` only (others 404 via `process_request`), `127.0.0.1:8080` by default, max message size 64 KiB inbound.
- **D-19:** Topics, all `{"topic": ..., "data": {"v": 1, ...}}`:
  - `session` (on connect and on change; keeps the sketch's keys `source`, `capabilities` (list), `detectors` (`name`, `version`, `requires`), `selected`): `source` is `live` in this phase (`replay` is Phase 6); added keys `feed` (e.g. `beast://127.0.0.1:30005`), `test_feed` (true for the fake feed and always for the `obs` protocol), `receiver` (location or null), each detector's `threshold` and `reason_codes`, and `stats` (msgs/s, dropped, malformed, reconnects). `selected` is the server's default method (D-24).
  - `aircraft`: as Phase 1 defined it, a full snapshot every 1 s (every frame a keyframe), one record per **track**, legacy aircraft.json field names kept (`hex`, `lat`, `lon`, `alt_baro`, `alt_geom`, `track`, `gs`, `rssi`, `nac_p`, `seen`, `seen_pos`...). Additive keys: `seq` on the frame, and per verdict `alert` (bool, from the shared policy) and per reason `evidence`. Reasons are sent only when `score < 1` or `alert`. Aircraft without a position are included (for the alerts panel) with no `lat`/`lon`.
  - `alerts`: as sketched in Phase 1, the full list of currently open alerts (`alert_id`, `track_id`, `hex`, `detector`, `raised_at`, `score`, `reasons`) sent on every change and right after `session` on connect, plus `recent_cleared` (cleared in the last 5 minutes, with `cleared_at`). Sending the whole list keeps the "every frame is a keyframe" rule.
  - Client → server: `{"type":"ping"}` → `{"type":"pong"}` (unchanged); nothing else in v1.1. Method switching is client-side because every snapshot already carries every enabled detector's verdict.
- **D-20:** The relay writes the same events it broadcasts to `runs/live/<start>-<source>/session.jsonl.gz` (one line per WS frame). Phase 6 replays these; that is all Phase 5 does for replay.

### Globe behavior (VIZ-01..05)
- **D-21:** **Trust bands** (VIZ-02), from the selected detector's verdict: `ok` and `score >= 0.8` → trusted (blue `#2b83ba`, solid ring); `0.5 <= score < 0.8` → suspicious (orange `#fdae61`, dashed ring); `score < 0.5` or `alert: true` → likely spoofed (red `#d7191c`, warning icon); `warming`, `na`, `error`, or no verdict → unknown (grey `#9e9e9e`, hollow). Blue/orange/red is colorblind-safe (ColorBrewer RdYlBu endpoints), and each band also has its own marker shape so color is never the only cue. Thresholds live in one constant and are shown in a legend. Recolor only when the band changes (Pitfall 21).
- **D-22:** **Track identity** (VIZ-03): entities are keyed by `track_id`, never by `hex`. The label shows the hex plus `#1` when a track is not the first for that ICAO.
- **D-23:** **Event time**: position samples use `data.t - seen_pos`, not `JulianDate.now()`, and staleness uses `seen` from the data instead of wall-clock fade timers; an aircraft missing from 5 consecutive snapshots is removed. The 1 s per-aircraft throttle in legacy `update()` is removed (the server already sends 1 Hz).
- **D-24:** **Method switcher** (VIZ-01): a dropdown built from `session.detectors`, defaulting to `session.selected`, which the relay takes from `live.toml` (plan 05-06) or else the first configured detector. The choice is kept in `localStorage`. Switching recolors from the last snapshot immediately.
- **D-25:** **Alerts panel** (VIZ-04): a list of open alerts for the selected method, newest first, each with hex/track, band, onset time, and the top reason `message`; clicking focuses the aircraft. Cleared alerts move to a collapsed "recent" section for 5 minutes. The list is fed by the `alerts` topic, not by entity lifecycle, so an alert outlives the aircraft disappearing.
- **D-26:** **Details panel** (VIZ-05): clicking an aircraft extends the existing stats panel with a table of every detector: band, score, status, and each reason's message with its evidence values. `na` rows say which capability is missing (e.g. "needs RSSI, feed is SBS").
- **D-27:** **Performance**: the legacy per-aircraft glTF model, ellipsoid, cone and 120 s path cost too much at scale. Default view uses one `PointPrimitiveCollection`/billboard per band shape plus labels for all aircraft; the glTF model and path are shown only for the focused aircraft. The uncertainty ellipsoid stays behind the existing toggle. The legacy cone entity is deleted (it declares `orientation` twice and its callback reads undefined `planeData`, `key`, `rec`). Target: 1000 aircraft at >= 30 fps on a laptop with 1 Hz updates; this load test is the first task of 05-04.
- **D-28:** **Offline mode**: if `VITE_API_KEY` (Cesium Ion token) is not set, the globe uses the ellipsoid without terrain, Cesium's bundled Natural Earth imagery, and a built-in billboard in place of the Ion plane model, and shows a small "offline globe" note. This keeps CI and demos working without a token. The token stays in `web/.env.local` (git-ignored); `web/.env.example` documents it.
- **D-29:** A visible "TEST FEED" banner appears whenever `session.source` is not the configured real receiver, so a replayed scenario is never mistaken for live traffic (Security Mistakes table, PITFALLS.md).

### Testing and CI
- **D-30:** Python: pytest + pytest-asyncio 1.5.0 (`asyncio_mode = "auto"`), all sockets on `127.0.0.1` port 0, no sleeps on wall time in tests (feed server takes an injectable clock and runs with `--speed` large or a fake clock). Hypothesis for SBS writer/reader round-trips.
- **D-31:** JavaScript: vitest 5.1.2 with happy-dom 21.0.4 for every module except `globe/entities.js`; Cesium is not imported in unit tests. Playwright 1.65.2 end-to-end smoke test (offline mode, headless Chromium with SwiftShader WebGL) against a real relay fed by the feed server replaying the `test.txt` fixture with mock detectors: page loads, aircraft count > 0, switching methods changes at least one band, an alert appears, clicking it opens the details table.
- **D-32:** CI (extends Phase 1's `.github/workflows/ci.yml`, whose `backend` job already enforces 90% line coverage): new `web` job (Node 22, `npm ci`, `npm run lint`, `npm test -- --coverage` with an 80% line threshold on everything except `globe/entities.js`, `npm run build`), and an `e2e` job that needs both jobs, runs the Playwright smoke test, and uploads the trace only on failure. Every new Python and JS module gets unit tests (Matthew's convention).

### Citations (Matthew's rule, `.planning/CONVENTIONS.md`)
- **D-33:** Every new Python module that implements a format or protocol (`feed/`, `live/sources*`, `wire/sbs.py` writer, `ws/`) has a `Sources:` section in its docstring; Phase 1's `test_citations.py` glob is extended from `ingest/`, `wire/` to also cover `feed/` and `live/`. Every new dependency (websockets, pytest-asyncio, cesium, vite, vite-plugin-static-copy, vitest, happy-dom, Playwright, ESLint) is added to `CREDITS.md` with license and purpose. Design rules taken from research (1 Hz keyframes, band colors, perf limits) cite their source in code comments where they are applied. `05-RESEARCH.md` § Sources lists every source used to plan this phase, with the date checked; anything that is our own judgment says so.

### Claude's Discretion
- Internal module names under `adsb_trust/feed/`, `adsb_trust/live/`, `adsb_trust/tracking/`, `web/src/` beyond those named above.
- Exact panel styling (keep the legacy glassy look), console output, CLI flag spelling.
- The `obs` protocol default port (30047 is unused by dump1090).

</decisions>

<canonical_refs>
## Canonical References

**Downstream agents MUST read these before planning or implementing.**

### Project scope and requirements
- `.planning/ROADMAP.md` § Phase 5 and § Execution Notes — goal, five success criteria, the two-track schedule, the 1000-aircraft load-test flag
- `.planning/REQUIREMENTS.md` § LIVE and § VIZ — LIVE-01..04, VIZ-01..05; § SEL-03 (`live.toml`); § EVAL-08 (shared alert policy)
- `.planning/PROJECT.md` — constraints (reuse the globe, no RF, Python, Group 9 boundary)

### Contracts this phase consumes (Phase 1, PR #2)
- `.planning/phases/01-contracts-and-ingest/01-CONTEXT.md` — D-04..D-08 (Observation), D-12 (capabilities), D-16..D-19 (Detector, RunContext, TrackView), D-20..D-24 (Verdict, MockDetector, ws-v1)
- `docs/protocol/ws-v1.md`, `docs/schema/verdict.v1.json`, `fixtures/verdicts/hesperus_testtxt.mock.verdicts.jsonl`, `backend/src/adsb_trust/wire/beast.py` (after Phase 1 executes)

### Research
- `.planning/research/ARCHITECTURE.md` § What the Legacy Code Tells Us, § Pillar 5, Patterns 1-4, Anti-Patterns 6-9
- `.planning/research/PITFALLS.md` Pitfalls 5, 7, 8, 17, 18, 21, 22, 23; Security Mistakes; UX Pitfalls
- `.planning/research/STACK.md` §2-4 (Beast framing, SBS limits, asyncio/WebSocket)
- `.planning/phases/05-live-pipeline-and-globe/05-RESEARCH.md` — this phase's research

### Legacy inputs
- `group_10_project-main/cesium_app/src/app.js`, `src/services/ws.js`, `src/dummy-dump1090-server.js`, `src/types.ts`, `index.html`, `package.json` — Group 10 Hesperus (UIUC, Spring 2025; Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT). Credit per `CREDITS.md` and D-01a.
- `CREDITS.md`, `.planning/CONVENTIONS.md` (Phase 1 branch) — citation rules this phase follows

</canonical_refs>

<code_context>
## Existing Code Insights

### Reusable Assets
- Group 10 Hesperus `AircraftManager`/`AircraftState` classes in `app.js`: entity creation, sampled positions with linear interpolation, sample trimming (300), focus/fly-to, plane selector dropdown, stats panel. Kept, re-keyed by `track_id`, moved into `globe/entities.js` and `state/store.js`.
- `services/ws.js` (29 lines): already parses the `aircraft` envelope and sends ping on open. Extended to dispatch `session` and `alerts` and to reconnect.
- Phase 1 `encode_frame`/`BeastReader` (`wire/beast.py`), SBS `parse_line` (`wire/sbs.py`), `MockDetector`, `IcaoTrackView`, `load_receiver_config`.

### Established Patterns
- `ws://localhost:8080/ws`, `{"topic":"aircraft","data":{"aircraft":[...]}}`, ping/pong. The relay serves the same URL so the legacy client keeps working until the new modules land.
- `requestRenderMode: true`: every data change must call `viewer.scene.requestRender()`.

### Integration Points
- Phase 3 plugin host replaces `MockVerdictSource` in 05-06; Phase 4 writes `configs/live.toml`; Phase 6 reads `session.jsonl.gz` and reuses `LiveEngine` from a file source for its parity test.

</code_context>

<specifics>
## Specific Ideas

- Matthew is new to spoofing detection: the details panel shows each reason as a plain sentence ("Position jumped 38 km in 1 s, faster than any airliner can fly"), with the raw evidence numbers underneath.
- A one-command demo, `scripts/demo-live.sh`, starts the feed server on the `test.txt` fixture, the relay with mock detectors, and the Vite dev server, so the professor can see it without reading docs.

</specifics>

<deferred>
## Deferred Ideas

- Replay controls, seek, speed, and the ground-truth overlay — Phase 6 (they read `session.jsonl.gz`).
- Side-by-side comparison of two methods on the globe — v2 (VZX).
- Raw Beast output from decoded scenarios (needs a DF17 encoder) — v2 with RAW-01.
- Running heavy detectors in a process pool — only if profiling the real feed shows the event loop falling behind.
- Authentication on the WebSocket — not needed while it binds to localhost.

</deferred>

<questions_for_matthew>
## Open Questions (non-blocking; defaults above apply until answered)

1. ~~Globe location~~ Answered 2026-12-10: copy into `web/` (D-01).
2. Professor's feed (same list as Phase 1): protocol, host/port, TCP or UDP, verbatim mode, receiver lat/lon. 05-06 only needs these filled into `configs/receiver.toml`.
3. Does the demo machine have a Cesium Ion token? Without one the globe runs in offline mode (D-28): it works, but has no terrain and no 3D plane model.

</questions_for_matthew>

---

*Phase: 05-live-pipeline-and-globe*
*Context gathered: 2026-12-10*
