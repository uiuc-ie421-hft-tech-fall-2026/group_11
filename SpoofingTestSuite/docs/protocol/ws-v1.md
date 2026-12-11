# WebSocket protocol v1 (globe feed)

How the Python relay (Phase 5) will send aircraft and detector verdicts to the Cesium globe.
It extends what the existing globe already understands, so `app.js` keeps working.

## What exists today (Hesperus)

The globe and this protocol were built by **Group 10's Hesperus project** (UIUC, Spring 2025;
Derek Warner, Vani Ramesh, Sirihaasa Nallamothu, Swetha Yegappan; MIT license), in their
`cesium_app/` (removed from this repo on 2026-12-11; still in git history). See `CREDITS.md`.


* Server path `ws://localhost:8080/ws`.
* Client sends `{"type":"ping"}`; server answers `{"type":"pong"}`.
* Server sends `{"topic":"aircraft","data":{"aircraft":[ ...records... ]}}`.
* `services/ws.js` forwards each record of `data.aircraft` to the app; `app.js` reads `hex`
  (entity id), `lat ?? dlat`, `lon ?? dlon`, `alt_geom ?? alt_baro` (feet) and `track`
  (app.js lines 287-288, 313, 255-257). Unknown keys are ignored.

## v1 additions (all additive)

### `aircraft` topic

Sent as a **full snapshot about once per second** (not per message, not partial deltas).
Each record keeps the dump1090-style fields the globe reads and adds:

| Field | Meaning |
|-------|---------|
| `track_id` | Stable id of the track. Equals `hex` today; when two transmitters share one ICAO address (duplicate-ICAO spoofing) they get different `track_id`s, so the globe must key entities by `track_id`, not `hex`. |
| `t` | Event time of the snapshot (seconds, same time base as the recording). |
| `verdicts` | Map from detector name to its latest verdict for this track: `{score, status, reasons:[{code, message, severity}]}`. Fields as in `docs/plugin-contract.md`; `score` is trust (1 trusted, 0 spoofed) and is `null` unless `status` is `ok`. |

```json
{
  "topic": "aircraft",
  "data": {
    "t": 1.7,
    "aircraft": [
      {
        "hex": "aa477b", "track_id": "aa477b",
        "lat": 42.000919, "lon": -87.953477, "alt_baro": 2700, "track": 30.3,
        "verdicts": {
          "mock": {"score": 0.42, "status": "ok",
                   "reasons": [{"code": "MOCK_RSSI", "severity": 0.58,
                                "message": "Signal is 18 dB stronger than expected for 150 km (mock)"}]}
        }
      },
      {
        "hex": "a6d88b", "track_id": "a6d88b", "lat": 41.9995, "lon": -87.9548, "alt_baro": 5100,
        "verdicts": {"mock": {"score": null, "status": "warming", "reasons": []}}
      },
      {
        "hex": "aa0aab", "track_id": "aa0aab",
        "verdicts": {"mock": {"score": null, "status": "na", "reasons": []}}
      }
    ]
  }
}
```

Colors on the globe come from `verdicts[selected]`: discrete trust bands for `ok`, and grey
for `warming`, `na`, `error` or a missing verdict (never green).

### `alerts` topic (sketch, finalised in Phase 5)

`{"topic":"alerts","data":{"alerts":[{"track_id","hex","detector","raised_at","reasons":[...]}]}}`
Raised and cleared by the shared alert policy, not by detectors.

### `session` topic (sketch)

`{"topic":"session","data":{"source":"replay|live","capabilities":[...],"detectors":[{"name","version","requires"}],"selected":"<name>"}}`
Lets the UI say "RSSI check unavailable on this feed" instead of showing a false all-clear.

## Test data

`fixtures/verdicts/hesperus_testtxt.mock.verdicts.jsonl` holds one verdict per line
(`docs/schema/verdict.v1.json`) for the converted `test.txt`. A Phase 5 mock server can group
them into 1 Hz `aircraft` snapshots using `t`.
