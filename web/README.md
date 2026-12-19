> **Credit.** Everything in `web/` was written by UIUC IE 421 Spring 2025 **Group 5**:
> **Kaan Yigit** (lead), **Jonathan Wang**, **Maison Wu**, **Bartu Koksal**
> ("Real-time ADS-B Tracking and Collision Warning System"). Group 11 copied it here on
> 2026-12-10 with Matthew's approval, leaving out `node_modules/`, any `.env`, and the
> 2.5 GB demo video `IE421ProductDemo.mov`. Model origins and licenses are listed in
> [`MODELS.md`](MODELS.md). `.base.env` is their placeholder template and holds no token;
> put your own Cesium Ion token in a local `.env`, which is git-ignored.
> Group 11's changes (Phase 4, 2026-12-11) are listed below and marked "Group 11" in each
> file. See also the repository's [`CREDITS.md`](../CREDITS.md).


## Running it with the decoder (Group 11)

```bash
cd web && npm ci                           # Express, dotenv and Cesium 1.129 (Group 5's choice)
node server.js                             # http://localhost:8001
```

In another terminal, run the pipeline from the repository root (see `docs/pipeline.md`):

```bash
uv run --project backend adsbt iq synth data/iq/synth --traffic --seconds 300 --lead-in 2
uv run --project backend adsbt pipeline up configs/pipeline.toml   # reads data/iq/synth
```

readsb rewrites `data/live/json/aircraft.json` every second; `server.js` serves it at
`/data/aircraft.json` (another folder: `AIRCRAFT_JSON_DIR=...`), and the page reads it every
second. `--traffic` makes six made-up aircraft (callsigns `SYN001` to `SYN006`) fly around
Chicago, so there is something to watch before the professor's recording arrives. Group 5's
original random-planes demo is at `http://localhost:8001/?demo=random`.

### Trails and the click panel (Phases 11 and 12)

With the database filled by `adsbt db write` (see `docs/database.md`), start the database API in a
third terminal:

```bash
uv run --project backend adsbt db import-aircraft-db   # once: registration and type (scripts/fetch-aircraft-db.sh)
uv run --project backend adsbt api serve               # http://127.0.0.1:8002/api/ ; server.js passes /api/* to it
```

Each aircraft then gets a cyan trail of its last 5 minutes (2, 5 or 15 under "Show trails" in the
settings panel), and one click on an aircraft opens a panel with its registration, type, operator,
callsigns, latest state, messages and signal strength per antenna, integrity, and its altitude over
the last 30 minutes. Its trail turns yellow. A double click still follows it. Without the API the
globe works as before and the bottom line says the API is not running (another address:
`API_URL=...` for `server.js`).

Without a Cesium Ion token the page uses OpenStreetMap tiles (offline: the low-resolution Natural
Earth II imagery that ships with Cesium) and hides the search box. With a token in `web/.env` (`CESIUM_ION_TOKEN=...`) it
uses Cesium's default imagery as before.

## What Group 11 changed

| Change | Files | Why |
|--------|-------|-----|
| Aircraft come from the decoder's aircraft.json every second; the random planes only with `?demo=random`. Positions are shown as the decoder reported them (no movement on the browser clock); the status line shows the time in the data. | `public/live_feed.js` (new), `public/atc_collision_tracker.js`, `public/config-fetch.js`, `public/index.html`, `server.js` | VIZ-02, VIZ-03 |
| Aircraft whose speed or track is unknown are drawn but left out of the collision check. Records without a position or altitude, or with a position older than 60 s, are not drawn. | `public/live_feed.js`, `public/atc_collision_tracker.js` | Real data has gaps that the random planes never had |
| "Antenna calibration" panel: the newest drift report per antenna (OK, DRIFT, UNSURE, NO DATA), from `adsbt drift run`. | `public/drift_status.js` (new), `public/index.html`, `server.js` | `docs/drift.md` |
| Clicking a name in the conflict panel, or double-clicking an aircraft or its cone, follows the aircraft from behind and above (the camera used to fly inside the model). Aircraft are tinted and labels sit below them. | `public/atc_collision_tracker.js` | VIZ-05 |
| Runs without a Cesium Ion token (OpenStreetMap, offline Natural Earth II; no search box). Starts 150 km up instead of 15 km. | `public/atc_collision_tracker.js` | VIZ-05 |
| An aircraft whose model file is missing is drawn as an orange point instead of failing to load (all of Group 5's models are in the repo now, so this only matters if one is taken out; see `MODELS.md`). | `public/atc_collision_tracker.js` | Licensing (VIZ-01) |
| Bug: the collision panel showed the closest-approach distance in metres but labelled it NM. Now NM. | `public/atc_collision_tracker.js` | VIZ-04 |
| Bug: "Max Horizontal Sep (NM)" was read but never used. Now pairs farther apart are skipped; default 10 NM (the value Group 5 had before they changed it to 2000). | `public/atc_collision_tracker.js`, `public/index.html` | VIZ-04 |
| Bug: the grid that limits which pairs are compared only paired aircraft in the same 20 NM cell, so two aircraft a few NM apart across a cell edge were never checked. Neighbouring cells are now compared too. | `public/atc_collision_tracker.js` | Found by our browser test |
| Aircraft of a type outside Group 5's lists ("Unknown") were never collision-checked because the type filter had no option for them. Added "Other / unknown". | `public/atc_collision_tracker.js`, `public/index.html` | Most real types are not in the lists |
| Trails of the last 2, 5 or 15 minutes behind every aircraft, cut where a point jumps further than an aircraft can fly (a replayed recording that starts again, or a bad position). | `public/history.js` (new), `public/index.html`, `public/config-fetch.js` | Phase 12 (VIZ-06) |
| One click on an aircraft, its cone or its trail opens a history panel from the database (Cesium's own, empty info box is hidden). Text that came over the air is shown as text, never as HTML. | `public/history.js`, `public/index.html` | Phase 12 (VIZ-07) |
| While the panel is open, the clicked aircraft's predicted path for the next 2 minutes is drawn as an orange dashed line with points at +30, +60 and +120 s, and the panel shows the predicted positions, their typical error and the autopilot's selected altitude and heading. The collision cones are unchanged. | `public/history.js` | Phase 15 (PRED-04) |
| `/api/*` is passed to the database API (`adsbt api serve`), GET only. | `server.js` | Phase 11 (API-03) |
| The spoofing warning printed `${ac.flight}` literally (plain quotes instead of a template string). | `public/atc_collision_tracker.js` | Small fix |

Not changed, but worth knowing: Group 5's `cpa()` treats pairs whose tracks differ by more than
135 degrees as diverging, so head-on encounters never raise a warning. We left their method as
it is; changing it is a decision for whoever owns the collision logic. The Python files in
`public/` (Group 5's isolation-forest experiment) are not used.

Tests: `backend/tests/web/test_globe.py` opens the page in headless Chromium against a fixture
aircraft.json (CI runs it).
