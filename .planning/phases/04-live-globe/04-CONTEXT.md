# Phase 4: Live Globe (Group 5) - Context

**Gathered:** 2026-12-11
**Status:** Complete (PR #11 on top of the Group 5 copy in PR #9; on main since 2026-12-11, commit f1f8084)
**Requirements:** VIZ-01, VIZ-02, VIZ-03, VIZ-04, VIZ-05

## Goal

The decoder's aircraft appear and move on Group 5's 3D globe in real time, from a replayed
file now and from a live Pluto+ later. In plain words: replace Group 5's random planes with the
real decoded aircraft.

## Decisions (Claude's defaults; Matthew can veto)

- **D-01 Poll a file, no WebSocket.** readsb rewrites aircraft.json every second; `server.js`
  serves it at `/data/aircraft.json` and the page fetches it every second. Simplest thing that
  works, and readsb already does the merging and aging.
- **D-02 Extend, don't rewrite.** One new file (`public/live_feed.js`); every edit to Group 5's
  files is marked "Group 11" with a header naming Group 5. Their random demo stays at
  `?demo=random`.
- **D-03 Data time, not browser time.** In live mode the browser does not move aircraft on its
  own clock (Group 5's dead-reckoning loop runs only in the random demo); the status line shows
  readsb's `now`.
- **D-04 Missing data.** No position or altitude, or a position older than 60 s: not drawn.
  Unknown speed or track: drawn, but left out of the collision check. "ground" altitude: 0 ft.
- **D-05 Models.** All of Group 5's models are kept (Matthew, 2026-12-11). A missing model file
  falls back to a point, so models can be removed later without breaking the page.
- **D-06 Offline imagery** (Natural Earth II bundled with Cesium) when there is no Ion token.
- **D-07 Bug fixes in scope:** NM label on metres, unused horizontal separation (default 10 NM),
  grid pairs across cell edges, "Unknown" types never collision-checked, a broken template
  string. **Not changed:** Group 5's `cpa()` skips pairs more than 135 degrees apart (head-on),
  which is a method choice, flagged in `web/README.md`.
- **D-08 Moving synthetic aircraft** (`adsbt iq synth --traffic`): six made-up aircraft around
  Chicago, DF17 messages encoded from straight-line flights, addresses DE0001-DE0006 (no aircraft
  in the aircraft database uses the DE block; the first choice, A0A00x, were real US aircraft).
- **D-09 Browser tests in Python** (Playwright for Python, pytest), in line with "Python for our
  code"; CI installs Node, `npm ci` in web/ and Chromium.
