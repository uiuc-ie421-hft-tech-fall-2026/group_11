# Phase 5: Live Pipeline and Globe - Research

**Researched:** 2026-12-10
**Domain:** TCP feed replay, asyncio relay, WebSocket fan-out, CesiumJS globe performance and testing
**Confidence:** HIGH for library APIs and versions (verified by running them), MEDIUM for performance targets (laptop GPU not measured yet)

> Paths: `legacy/` is renamed to `group_10_project-main/` by Phase 1 (01-01 Task 1). Line numbers below refer to the files as they are on `main` today, which are identical in either folder.

Every external fact below has a source in § Sources (numbered [S1]...). "Measured" means we ran it in this planning session on 2026-12-10. "Judgment" marks our own design reasoning with no outside source.

## 1. What we are reusing: Group 10's Hesperus globe

The globe is Group 10's Hesperus project (UIUC, Spring 2025; Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan), MIT licensed, (c) 2025 Derek Warner [S1][S2]. Their final report credits Vani Ramesh with the Vite frontend and Cesium aircraft display, Swetha Yegappan with the uncertainty cone and statistics panel, and Sirihaasa Nallamothu with aircraft switching and models [S2]. MIT requires the copyright and permission notice to travel with copies, so `web/LICENSE` is mandatory (D-01a) [S1].

Measured facts from reading their code (file:line on `main`):

| Finding | Where | Consequence for Phase 5 |
|---------|-------|-------------------------|
| Cesium is loaded twice: a 1.120 `<script>` from cesium.com in `index.html` and the npm `cesium` import in `app.js`, whose asset base URL is set to `https://unpkg.com/cesium/Build/Cesium/` (unversioned) | `index.html:7-8`, `app.js:9` | Remove the CDN tag and serve assets locally with the version pinned (D-02); unversioned unpkg means the assets can silently differ from the JS. |
| Samples are stamped with wall-clock `Cesium.JulianDate.now()` and updates within 1 s are dropped | `app.js:142`, `app.js:284`, `app.js:295-301` | Use the snapshot's event time `t` and `seen_pos` (D-23). |
| Stale aircraft fade after 10 s and are removed after 30 s of wall-clock | `app.js:55-56`, `app.js:100-116` | Replace with `seen` from the data plus "missing from 5 snapshots" (D-23). |
| Entities keyed by `hex.toUpperCase()` | `app.js:439-440`, `app.js:186` (`id: this.hex`) | Key by `track_id` (D-22, VIZ-03). |
| Cone entity declares `orientation` twice; the second is a `CallbackProperty` that reads undefined `planeData`, `key`, `rec`, so it always throws and returns identity | `app.js:236-266` (`planeData` at 252) | Delete the cone; do not copy (D-27; also flagged in ROADMAP Execution Notes). |
| Each aircraft = glTF model from Cesium Ion asset 3387697 + label + 120 s path + ellipsoid + cone | `app.js:19-20`, `app.js:183-266` | Too heavy at scale; model and path only for the focused aircraft (D-27). |
| `requestRenderMode: true`, `maximumRenderTimeChange: Infinity` | `app.js:31-32` | Every data change must call `scene.requestRender()` [S9]. |
| `services/ws.js` hardcodes `ws://localhost:8080/ws`, pings on open, forwards only `topic: "aircraft"` records, never reconnects | `services/ws.js:5-27` | Keep URL and envelope (Phase 1 ws-v1), add dispatch of `session`/`alerts` and reconnect. |
| `dummy-dump1090-server.js` gives each client its own cursor, 20 records per 750 ms, and loops forever | `dummy-dump1090-server.js:12-13, 42-55` | Replaced by the Python fake feed + relay; looping is handled by dropping connections (D-07). |
| `types.ts` declares `data.now`, which the dummy server never sends | `types.ts:14-18`, `dummy-dump1090-server.js:51-54` | Phase 1's ws-v1 uses `t`; update `types.ts` as documentation. |

## 2. Data we can replay, and on which protocol

| Recording (from Phase 1) | Has `raw` frames? | Beast feed | SBS feed | `obs` feed |
|--------------------------|-------------------|------------|----------|------------|
| `fixtures/recordings/hesperus_testtxt` (Group 10's `test.txt`, ~9 s of real traffic, inferred time) | No | Not possible | Yes (positions, velocity, ident) | Yes (all fields incl. RSSI, NIC/NACp) |
| `fixtures/captures/sample.beast` converted (textbook frames, synthetic) | Yes | Yes | Yes | Yes |
| Phase 2 scenarios (decoded-level injection) | No (raw injection is v2, RAW-01) | Not possible | Yes | Yes |
| A future capture of the professor's feed (`adsbt capture`) | Yes | Yes | Yes | Yes |

So Beast output only works for recordings that already contain raw frames, because building raw DF17 frames from decoded fields needs an encoder (STACK.md §1: pyModeS has no encoder [S5]). SBS carries no RSSI, NIC/NACp or raw fields and dump1090 only emits it for "reliable" aircraft [S3]. This is why D-05 adds the test-only `obs` protocol: without it, the RSSI and integrity detectors could never be shown live on our own scenarios. Judgment: labelling it a test protocol in the UI and in `session.test_feed` keeps it from being mistaken for real receiver output.

## 3. Feed protocols (for the fake feed server and relay adapters)

- **Beast (port 30005):** frame = `0x1A`, type (`'1'` Mode A/C 2 B, `'2'` short 7 B, `'3'` long 14 B, `'4'` status), 6-byte MLAT counter, 1 signal byte, payload; every literal `0x1A` after the type byte is doubled; idle heartbeat is an all-zero type `'1'` frame [S3][S4]. Phase 1 already implements this in `wire/beast.py` (`encode_frame`, `BeastReader.feed`) with split-read property tests.
- **Signal byte:** dump1090-fa writes `round(sqrt(power) * 255)`, so `rssi_dbfs = 20*log10(byte/255)` and the inverse for the feed server is `byte = round(255 * 10^(dBFS/20))`, clamped to 1..255 (0 means "no level") [S3]. Phase 1's `signal_to_dbfs` is the forward direction.
- **MLAT counter:** 12 MHz free-running in dump1090-fa/readsb, wraps after 2^48 ticks (~271 days at 12 MHz; Phase 1 handles wrap) [S3]. The feed server writes `round((t - t0) * 12e6) & (2^48 - 1)`.
- **SBS (port 30003):** 22 comma-separated fields, `MSG,<type>,1,1,<ICAO>,1,<date>,<time>,<date>,<time>,<callsign>,<alt>,<gs>,<track>,<lat>,<lon>,<vrate>,<squawk>,<alert>,<emerg>,<spi>,<onground>`, CRLF, local time without zone [S3][S6]. Phase 1 has `parse_line`; Phase 5 adds the writer.
- **dump1090 connection semantics:** new clients get only data from the moment they connect, no history [S3]. The fake feed copies this (D-06).
- **Cooked vs verbatim:** dump1090-fa's default Beast output drops some frames; `--net-verbatim` sends all [S3]. Still an open question for the professor (STATE.md todos).

## 4. Relay and WebSocket server (Python)

- `asyncio.open_connection` / `asyncio.start_server` give stream reader/writer pairs; enough for both the feed server and TCP sources with no extra library [S7]. UDP uses `loop.create_datagram_endpoint` with a `DatagramProtocol` [S7].
- **websockets 17.4** (measured): `from websockets.asyncio.server import serve, broadcast`; `broadcast(connections, message, *, text=None, raise_exceptions=False)`; a `process_request(connection, request)` hook returning `connection.respond(404, ...)` for any path other than `/ws` works, and the client sees `InvalidStatus ... HTTP 404`; `max_size=65536` is accepted; ping → pong round-trip works on `127.0.0.1` port 0 [S8]. `broadcast` writes to every connection without waiting, and slow clients are skipped rather than blocking the loop [S8].
- **pytest-asyncio 1.5.0** installs alongside pytest 9.2.0 (measured); `asyncio_mode = "auto"` lets plain `async def test_...` run [S10].
- One process, one event loop, engine as a pure library: ARCHITECTURE.md Pattern 1 and Anti-Pattern 1 (project research, judgment backed by measured decode throughput in STACK.md §8).

## 5. Tracker: splitting duplicate ICAO addresses (VIZ-03)

- Two transmitters using one ICAO address is the "masquerade"/identity-spoofing attack described in the ADS-B security surveys [S11]; our DET-02 detector (Phase 4) checks it; the tracker only has to keep the two apart so the globe can show both.
- dump1090-fa itself rejects a new position if it implies a speed above a generous limit (about 4/3 of max(known speed, 200 kt) plus a 500 m base) [S3, `track.c` speed check, summarised in PITFALLS.md Pitfall 7]. We do **not** reject: we open a second track instead, so the anomaly stays visible.
- Split threshold: implied speed above 1500 kt, the same envelope pyModeS 3's `PipeDecoder` uses to reject positions [S5, measured in STACK.md §1], with a 2 s minimum gap so CPR rounding between close messages cannot trigger it (the gap is judgment). It is one constant and Phase 4 may tune it if DET-02's tests need it.

## 6. Globe (CesiumJS) performance and testing

- **Versions (checked on the npm registry 2026-12-10)** [S12]: `cesium` 1.148.1 (requires Node >= 22), `vite` 8.4.2 (Node ^20.19 or >= 22.12), `vite-plugin-static-copy` 4.1.1 (peer vite 6-8), `vitest` 5.1.2 (Node ^22.12 or >= 24), `happy-dom` 21.0.4, `@playwright/test` 1.65.2. Node 22.23.5 is in this container.
- **Serving Cesium assets with Vite:** Cesium's own guide for Vite copies `Build/Cesium/{Workers,ThirdParty,Assets,Widgets}` with `vite-plugin-static-copy` and sets `CESIUM_BASE_URL` [S13].
- **Offline globe (measured):** Cesium 1.148.1 ships `Build/Cesium/Assets/Textures/NaturalEarthII`. A `Viewer` with `TileMapServiceImageryProvider.fromUrl(buildModuleUrl("Assets/Textures/NaturalEarthII"))`, `EllipsoidTerrainProvider`, and no Ion token rendered 1000 colored points plus 1000 labels with no console errors in headless Chromium (Playwright 1.65 bundled browser, WebGL 2 available without flags). Screenshot reviewed. This is what D-28 and the e2e test rely on.
- **Frame rate cannot be measured in CI:** the same headless run reached only 3.4 fps, because headless Chromium renders WebGL on the CPU (SwiftShader) [S14]. So the 1000-aircraft >= 30 fps target (D-27) is a manual check on a real laptop GPU (plan 05-04 Task 1); CI only checks behaviour.
- **Entity API cost:** Cesium's own "Entity API performance" post describes the entity visualizers iterating all graphics on every update and the speed-ups they made; primitives (`PointPrimitiveCollection`, `BillboardCollection`, `LabelCollection`) avoid that layer [S15][S16]. Adding or removing a primitive rewrites the collection's buffers, so batch changes and update properties in place [S16]. PITFALLS.md Pitfall 21 summarises the same sources.
- **Explicit rendering:** with `requestRenderMode` the scene redraws only on `requestRender()` or a change Cesium detects itself; time-dynamic properties need `maximumRenderTimeChange` or explicit requests [S9].
- **Unit tests without WebGL:** vitest runs modules in a happy-dom DOM environment [S17]; Cesium is kept out of unit-tested modules (D-03, D-31).
- **E2E:** Playwright's own CI guide runs its bundled browsers headless on GitHub Actions [S18]; our measured run above confirms WebGL works there.

## 7. Trust display

- Discrete bands with grey for "no data", never green-for-unknown, hysteresis, alerts independent of entity lifetime: PITFALLS.md Pitfall 22 and UX table (project research).
- Color must not be the only cue (WCAG 2.2 SC 1.4.1 Use of Color) [S19], hence a different marker shape per band (D-21).
- Blue `#2b83ba` / orange `#fdae61` / red `#d7191c` are the end and middle classes of ColorBrewer's diverging RdYlBu scheme, which ColorBrewer marks colorblind-safe [S20]; grey `#9e9e9e` for unknown is judgment.
- Band cut points 0.8 and 0.5 are judgment, placed in one constant and shown in the legend; Phase 4 may tie them to each method's `default_threshold`.

## 8. Risks and how the plans handle them

| Risk | Plan |
|------|------|
| Phase 3 and Phase 5 both build a tracker or alert policy | D-15, D-17: whichever runs first builds it in the shared module; the other imports it. Flagged to the coordinator. |
| Professor's feed turns out to be UDP or SBS | Adapters for TCP and UDP, Beast and SBS from the start; switching is `receiver.toml` only (LIVE-04 test). |
| Cesium Ion token missing on demo machine | Offline mode (D-28), measured to work. |
| 1000 aircraft too slow | Load test is the first task of 05-04, before the panels are built. |
| Phase 4 `live.toml` format not yet defined | 05-06 defines the reader as a pydantic model with only `method` required and the run id optional; Phase 4 writes to it. |

## Sources

Checked 2026-12-10 unless noted. [S1]-[S2] are previous-group work, credited in `CREDITS.md`.

- [S1] Group 10, Hesperus, `LICENSE` (MIT, (c) 2025 Derek Warner), in `group_10_project-main/` (currently `legacy/`) on `main`.
- [S2] Group 10, Hesperus, `README.md` (team) and `final_report.md` (§ Contributions, § Frontend Visualization), same folder.
- [S3] FlightAware, dump1090-fa source: `net_io.c` (Beast and SBS writers, signal byte, heartbeat, verbatim), `track.c` (position speed check), https://github.com/flightaware/dump1090 . Facts as recorded in `.planning/research/STACK.md` §2-3 and PITFALLS.md Pitfalls 5, 7, 17 (read 2026-12-10 by the project research step; not re-fetched here because GitHub web pages are blocked from this container).
- [S4] Jetvision, "Mode-S Beast: Data Output Formats", https://wiki.jetvision.de/wiki/Mode-S_Beast:Data_Output_Formats (via STACK.md; cross-check only).
- [S5] pyModeS 3.7.0, Junzi Sun et al., https://github.com/junzis/pyModeS (via STACK.md §1 and Phase 1 01-RESEARCH.md).
- [S6] "SBS-1 BaseStation port 30003 socket data", woodair.net, http://woodair.net/sbs/article/barebones42_socket_data.htm (field order cross-check, via ARCHITECTURE.md Integration Points).
- [S7] Python 3.12 documentation, "Streams" and "Transports and Protocols", https://docs.python.org/3/library/asyncio-stream.html , https://docs.python.org/3/library/asyncio-protocol.html .
- [S8] websockets 17.4, Aymeric Augustin et al., https://websockets.readthedocs.io/en/stable/reference/asyncio/server.html ; API measured by installing `websockets==17.4` from PyPI and running a server/client pair.
- [S9] Cesium, "Improving Performance with Explicit Rendering" (2018-01-24), https://cesium.com/blog/2018/01/24/cesium-scene-rendering-performance/ .
- [S10] pytest-asyncio 1.5.0 documentation, https://pytest-asyncio.readthedocs.io/en/stable/ ; installed from PyPI with pytest 9.2.0.
- [S11] M. Strohmeier, V. Lenders, I. Martinovic, "On the Security of the Automatic Dependent Surveillance-Broadcast Protocol", IEEE Communications Surveys & Tutorials 17(2), 2015, arXiv:1307.3664, https://arxiv.org/abs/1307.3664 (already cited for DET-02 in REQUIREMENTS.md).
- [S12] npm registry, `https://registry.npmjs.org/<package>/latest` for cesium, vite, vite-plugin-static-copy, vitest, happy-dom, @playwright/test, eslint; PyPI JSON API for websockets and pytest-asyncio.
- [S13] Cesium, "Configuring Vite or Webpack for CesiumJS" (2024-02-13), https://cesium.com/blog/2024/02/13/configuring-vite-or-webpack-for-cesiumjs ; example repo https://github.com/CesiumGS/cesium-vite-example .
- [S14] Chromium, "Using Chromium with SwiftShader", https://chromium.googlesource.com/chromium/src/+/da170c2267b2201954efe1c8fa5d2d89ab09f7bf/docs/gpu/swiftshader.md .
- [S15] Cesium, "Entity API Performance" (2018-06-21), https://cesium.com/blog/2018/06/21/entity-api-performance/ .
- [S16] CesiumJS API reference, `PointPrimitiveCollection` and `BillboardCollection`, https://cesium.com/learn/cesiumjs/ref-doc/PointPrimitiveCollection.html , https://cesium.com/learn/cesiumjs/ref-doc/BillboardCollection.html .
- [S17] Vitest documentation, "Test Environment", https://vitest.dev/guide/environment .
- [S18] Playwright documentation, "Continuous Integration", https://playwright.dev/docs/ci .
- [S19] W3C, "Understanding SC 1.4.1: Use of Color" (WCAG 2.2), https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html .
- [S20] C. Brewer, M. Harrower, ColorBrewer 2.0, https://colorbrewer2.org/ (RdYlBu, 5-class, colorblind-safe flag).
- Project research (internal): `.planning/research/ARCHITECTURE.md`, `PITFALLS.md`, `STACK.md`; Phase 1 `01-CONTEXT.md`, `docs/protocol/ws-v1.md`, `CREDITS.md`, `.planning/CONVENTIONS.md` on branch `claude/project-thread-qbc9p8`.

Note on access: cesium.com, vitest.dev, playwright.dev, w3.org, arxiv.org and GitHub pages are blocked from this planning container, so [S9], [S13]-[S15] were located by web search on 2026-12-10, [S7], [S16]-[S20] are the standard documentation pages for those topics (URL not opened from here), and their content is as summarised in the search results and the project research; the measured items ([S8], [S10], [S12], the offline Cesium render) were verified directly.
