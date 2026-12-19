"""Group 5's globe (web/) fed by the decoder's aircraft.json, in a headless browser (VIZ-02..05).

The page runs without a Cesium Ion token (offline Natural Earth II imagery), so no account or
internet is needed. WebGL is software-rendered, which is slow but enough to check behaviour.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest
from conftest import GlobeServer

pytestmark = pytest.mark.slow

FIXTURE = Path(__file__).parent / "fixtures" / "aircraft.json"


def _open(browser: Any, url: str) -> tuple[Any, list[str]]:
    page = browser.new_page(viewport={"width": 1000, "height": 700})
    errors: list[str] = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    return page, errors


def _wait(page: Any, expr: str, arg: object = None) -> None:
    """Poll on a timer, not on animation frames: with software WebGL and Group 5's large
    models a frame can take seconds, and frame-based polling then times out (seen in CI)."""
    page.wait_for_function(expr, arg=arg, polling=250, timeout=60_000)


def _wait_status(page: Any, text: str) -> None:
    _wait(page, "t => document.getElementById('feedStatus').textContent.includes(t)", text)


def test_live_aircraft_replace_random_planes(browser: Any, globe: GlobeServer) -> None:
    (globe.data_dir / "aircraft.json").write_text(FIXTURE.read_text())
    page, errors = _open(browser, globe.url)
    _wait_status(page, "Live: 4 aircraft")
    status = page.text_content("#feedStatus")
    assert "data time 00:34:05 UTC" in status  # the time in the file, not the browser clock
    states = page.evaluate("aircraftStates.map(a => [a.hex, a.flight, a.icaoType ?? null])")
    assert sorted(states) == [
        ["4840d6", "KLM1023", "F70"],
        ["de0001", "SYN001", None],
        ["de0002", "SYN002", None],
        ["ffff01", "FFFF01", None],
    ]
    # Unknown types get Group 5's fallback model (cargo.glb); a missing model file would give
    # a point instead.
    _wait(page, "viewer.entities.getById('de0001') !== undefined")
    assert page.evaluate("viewer.entities.getById('de0001').model !== undefined")

    # The decoder drops an aircraft: it disappears from the globe at the next poll.
    doc = json.loads(FIXTURE.read_text())
    doc["aircraft"] = [a for a in doc["aircraft"] if a["hex"] != "de0002"]
    (globe.data_dir / "aircraft.json").write_text(json.dumps(doc))
    _wait_status(page, "Live: 3 aircraft")
    _wait(page, "viewer.entities.getById('de0002') === undefined")
    _wait(page, "viewer.entities.getById('de0002_cone') === undefined")
    assert errors == []


def test_following_an_aircraft_stays_outside_it(browser: Any, globe: GlobeServer) -> None:
    (globe.data_dir / "aircraft.json").write_text(FIXTURE.read_text())
    page, errors = _open(browser, globe.url)
    _wait(page, "viewer.entities.getById('de0001') !== undefined")
    page.evaluate("trackAircraft('de0001')")
    distance = """Cesium.Cartesian3.distance(viewer.camera.positionWC,
        viewer.entities.getById('de0001').position.getValue(viewer.clock.currentTime))"""
    _wait(page, f"{distance} < 10000")  # the camera has arrived
    page.wait_for_timeout(1000)
    assert page.evaluate(distance) > 2000  # metres; it used to end up at 0
    assert errors == []


def test_drift_panel(browser: Any, globe: GlobeServer) -> None:
    text = "document.getElementById('driftStatus').textContent"
    page, errors = _open(browser, globe.url)
    _wait(page, f"{text}.includes('Not running')")
    ok = {"stream": "rx2", "start": 0, "end": 30, "planes": 3, "confidence": "ok"}
    ok |= {"phase_deg": -2.2, "gain_db": 0.15, "time_ns": -0.7}
    bad = ok | {"start": 30, "end": 60, "phase_deg": 20.0, "alerts": ["phase"]}
    none = {"stream": "rx3", "start": 30, "end": 60, "planes": 0, "confidence": "none"}
    path = globe.data_dir / "drift.jsonl"
    path.write_text(json.dumps(ok) + "\n")
    _wait(page, f"{text}.includes('rx2: OK') && {text}.includes('phase -2.2 °')")
    lines = [json.dumps(r) for r in (ok, bad, none)]
    path.write_text("\n".join(lines) + '\n{"stream": "rx2", "sta')  # a line being written
    _wait(page, f"{text}.includes('rx2: DRIFT: phase') && {text}.includes('rx3: NO DATA')")
    assert "Not updating" not in page.evaluate(text)
    os.utime(path, (1e9, 1e9))
    _wait(page, f"{text}.includes('Not updating')")
    assert [e for e in errors if "drift" in e.lower()] == []


def test_record_mapping(browser: Any, globe: GlobeServer) -> None:
    page, _ = _open(browser, globe.url)
    _wait_status(page, "no aircraft.json yet")
    got = page.evaluate(
        """() => [
        aircraftFromReadsb({hex: 'abc123', lat: 1, lon: 2, alt_baro: 'ground'}, 100),
        aircraftFromReadsb({hex: 'abc124', lat: 1, lon: 2}, 100),
        aircraftFromReadsb({hex: 'abc125', alt_baro: 5000}, 100),
        aircraftFromReadsb({hex: 'abc126', lat: 1, lon: 2, alt_baro: 5000, seen_pos: 61}, 100),
        aircraftFromReadsb({hex: 'abc127', lat: 1, lon: 2, alt_geom: 900, gs: 100, track: 90,
                            geom_rate: -64, seen_pos: 2.5, flight: 'ABC  '}, 100),
        ]"""
    )
    assert got[0]["alt_baro"] == 0 and got[0]["motionKnown"] is False
    assert got[1] is None and got[2] is None and got[3] is None  # no altitude / position / stale
    assert got[4]["flight"] == "ABC" and got[4]["alt_baro"] == 900
    assert got[4]["baro_rate"] == -64 and got[4]["motionKnown"] and got[4]["positionTime"] == 97.5


def test_collision_panel_in_nautical_miles(browser: Any, globe: GlobeServer) -> None:
    # Two aircraft at the same level on crossing tracks, both 2.23 NM from the crossing point
    # (east-bound and north-bound at 250 kt), so they meet there in about 32 s (VIZ-04).
    # Crossing, not head-on: Group 5's cpa() skips pairs more than 135 degrees apart.
    doc = {
        "now": 1796948000.0,
        "aircraft": [
            {"hex": "c00001", "flight": "AAA1", "lat": 41.9, "lon": -87.70, "alt_baro": 9000,
             "gs": 250, "track": 90, "baro_rate": 0, "seen_pos": 0.1},
            {"hex": "c00002", "flight": "BBB2", "lat": 41.86278, "lon": -87.65,
             "alt_baro": 9000, "gs": 250, "track": 0, "baro_rate": 0, "seen_pos": 0.1},
        ],
    }  # fmt: skip
    (globe.data_dir / "aircraft.json").write_text(json.dumps(doc))
    page, errors = _open(browser, globe.url)
    _wait_status(page, "Live: 2 aircraft")
    _wait(
        page, "document.getElementById('collisionBox').textContent.includes('Potential Conflict')"
    )
    text = page.text_content("#collisionBox")
    # Closest approach about 0 NM in about 32 s. Group 5's code showed metres here, labelled
    # NM, and missed this pair entirely: the two start in different 20 NM grid cells.
    assert "AAA1" in text and "BBB2" in text and " NM" in text
    nm = float(text.split(" at ")[1].split(" NM")[0])
    secs = float(text.split("CPA in ")[1].split("s")[0])
    assert nm < 0.2 and 28 < secs < 36
    assert errors == []


def test_random_demo_still_available(browser: Any, globe: GlobeServer) -> None:
    page, errors = _open(browser, globe.url + "?demo=random")
    _wait(page, "typeof aircraftStates !== 'undefined' && aircraftStates.length === 50")
    assert errors == []


# --- Phase 12: trails and the click panel (history.js), against a fake database API ----------

NOW = 1796949245.0
TRAILS = {
    "until": NOW,
    "trails": [
        {  # flying towards its live position
            "icao": "de0001",
            "points": [
                {"t": NOW - 20, "lat": 41.93, "lon": -87.92, "alt_ft": 5500},
                {"t": NOW - 10, "lat": 41.94, "lon": -87.905, "alt_ft": 5800},
                {"t": NOW, "lat": 41.949385, "lon": -87.890497, "alt_ft": 6150},
            ],
        },
        {  # a replay that started again: only the part after the jump is drawn
            "icao": "de0002",
            "points": [
                {"t": NOW - 30, "lat": 42.9, "lon": -88.9, "alt_ft": 30000},
                {"t": NOW - 10, "lat": 41.70, "lon": -87.42, "alt_ft": 10800},
                {"t": NOW, "lat": 41.704559, "lon": -87.410597, "alt_ft": 10900},
            ],
        },
        {  # not on the globe now: no trail
            "icao": "de0009",
            "points": [
                {"t": NOW - 10, "lat": 41.5, "lon": -87.5, "alt_ft": 3000},
                {"t": NOW, "lat": 41.51, "lon": -87.5, "alt_ft": 3000},
            ],
        },
    ],
}
DETAIL = {
    "icao": "de0001",
    "registration": "SYN-001",
    "icao_type": "B738",
    "model": "BOEING 737-800",
    "first_seen": NOW - 600,
    "last_seen": NOW,
    "callsigns": [
        {"callsign": "SYN001", "first_seen": NOW - 600, "last_seen": NOW},
        # came over the air: must show as text, never become HTML
        {"callsign": "<img src=x onerror=window.pwned=1>", "first_seen": NOW, "last_seen": NOW},
    ],
    "latest": {
        "position": {"t": NOW, "lat": 41.949385, "lon": -87.890497, "alt_ft": 6150},
        "velocity": {"t": NOW, "gs_kt": 210.0, "track_deg": 45.0, "vrate_fpm": 1500},
        "integrity": {"t": NOW, "nac_p": 9, "sil": 3},
    },
    "antennas": [
        {"site": "ohare", "receiver": "pluto1", "antenna": "rx1", "receptions": 1234,
         "avg_rssi_dbfs": -21.5, "last_t": NOW},
        {"site": "ohare", "receiver": "pluto1", "antenna": "rx2", "receptions": 1100,
         "last_t": NOW},
    ],
    "messages": 1300,
}  # fmt: skip
TRACK = {"icao": "de0001", "points": [p for p in TRAILS["trails"][0]["points"]]}  # type: ignore[index]


def _history_api(api: Any) -> None:
    api.routes["/api/trails"] = (200, TRAILS)
    api.routes["/api/aircraft/de0001"] = (200, DETAIL)
    api.routes["/api/track/de0001"] = (200, TRACK)


def test_trails_drawn_for_aircraft_on_the_globe(browser: Any, globe_with_api: Any) -> None:
    globe, api = globe_with_api
    _history_api(api)
    (globe.data_dir / "aircraft.json").write_text(FIXTURE.read_text())
    page, errors = _open(browser, globe.url)
    _wait_status(page, "Live: 4 aircraft")
    _wait(page, "document.getElementById('historyStatus').textContent === 'History: 2 trails'")
    assert page.evaluate("viewer.entities.getById('de0009_trail') === undefined")
    count = "id => viewer.entities.getById(id).polyline.positions.getValue().length"
    assert page.evaluate(count, "de0001_trail") == 3
    assert page.evaluate(count, "de0002_trail") == 2  # cut at the jump
    assert any(r.startswith("/api/trails?minutes=5&step=5") for r in api.requests)

    page.evaluate("document.getElementById('trailMinutes').value = '15'")
    page.dispatch_event("#trailMinutes", "change")
    _wait(page, "true")
    page.wait_for_timeout(500)
    assert any(r.startswith("/api/trails?minutes=15") for r in api.requests)

    page.uncheck("#trailToggle")
    _wait(page, "viewer.entities.getById('de0001_trail') === undefined")
    assert errors == []


def test_click_panel(browser: Any, globe_with_api: Any) -> None:
    globe, api = globe_with_api
    _history_api(api)
    (globe.data_dir / "aircraft.json").write_text(FIXTURE.read_text())
    page, errors = _open(browser, globe.url)
    _wait_status(page, "Live: 4 aircraft")
    _wait(page, "typeof hexFromPick === 'function'")
    # what a click on the aircraft, its cone or its trail picks
    picks = page.evaluate(
        "['de0001', 'de0001_cone', 'de0001_trail', 'de0009', 'other'].map("
        "id => hexFromPick({id: {id}}))"
    )
    assert picks == ["de0001", "de0001", "de0001", None, None]

    page.evaluate("openPanel('de0001')")
    _wait(page, "document.getElementById('aircraftPanelBody').textContent.includes('SYN-001')")
    text = page.text_content("#aircraftPanel")
    assert page.text_content("#aircraftPanelTitle") == "SYN001"
    for expected in (
        "B738 (BOEING 737-800)", "6,150 ft", "210 kt", "45°", "1500 ft/min",
        "pluto1/rx1", "1,234 msgs · -21.5 dBFS", "pluto1/rx2", "1,100 msgs", "NACp",
    ):  # fmt: skip
        assert expected in text, expected
    assert "<img src=x" in text  # shown as text
    assert page.evaluate("document.querySelector('#aircraftPanel img') === null")
    assert page.evaluate("window.pwned === undefined")
    assert page.evaluate("document.querySelectorAll('#altitudeChart polyline').length") == 1
    # the selected aircraft's trail is highlighted
    _wait(page, "viewer.entities.getById('de0001_trail') !== undefined")
    assert page.evaluate("viewer.entities.getById('de0001_trail').polyline.width.getValue()") == 4

    page.click("#aircraftPanelClose")
    assert page.evaluate("getComputedStyle(document.getElementById('aircraftPanel')).display") == (
        "none"
    )
    assert page.evaluate("viewer.entities.getById('de0001_trail').polyline.width.getValue()") == 2
    assert errors == []


PREDICT = {
    "icao": "de0001",
    "t": NOW,
    "method": "intent",
    "from": {"t": NOW, "lat": 41.949385, "lon": -87.890497, "alt_ft": 6150, "ground": False},
    "points": [
        {"h": h, "t": NOW + h, "lat": 41.949385 + 0.0004 * h, "lon": -87.890497 + 0.0005 * h,
         "alt_ft": min(6150 + 25 * h, 8000), **({"typical_error_m": e} if e else {})}
        for h, e in ((10, 8.0), (20, None), (30, 34.0), (60, 103.0), (90, None), (120, 329.0))
    ],
    "autopilot": {"selected_alt_ft": 8000.0, "selected_heading_deg": 44.6},
}  # fmt: skip


def test_predicted_path(browser: Any, globe_with_api: Any) -> None:
    globe, api = globe_with_api
    _history_api(api)
    api.routes["/api/predict/de0001"] = (200, PREDICT)
    (globe.data_dir / "aircraft.json").write_text(FIXTURE.read_text())
    page, errors = _open(browser, globe.url)
    _wait_status(page, "Live: 4 aircraft")
    _wait(page, "typeof drawPrediction === 'function'")
    picks = page.evaluate(
        "['de0001_predict', 'de0001_predict_60'].map(id => hexFromPick({id: {id}}))"
    )
    assert picks == ["de0001", "de0001"]

    page.evaluate("openPanel('de0001')")
    _wait(page, "viewer.entities.getById('de0001_predict') !== undefined")
    count = "viewer.entities.getById('de0001_predict').polyline.positions.getValue().length"
    assert page.evaluate(count) == 7  # the newest position and six predicted points
    marks = (
        "[30, 60, 120, 10].map(h => viewer.entities.getById('de0001_predict_' + h) !== undefined)"
    )
    assert page.evaluate(marks) == [True, True, True, False]
    text = page.text_content("#aircraftPanel")
    for expected in (
        "Prediction (method: intent)", "In 60 s", "7,650 ft (typically ±103 m)", "In 120 s",
        "±329 m", "Autopilot altitude", "Autopilot heading", "45°",
    ):  # fmt: skip
        assert expected in text, expected
    assert "In 30 s" not in text
    assert any(r.startswith("/api/predict/de0001?horizon=120&step=5") for r in api.requests)

    page.click("#aircraftPanelClose")
    _wait(page, "viewer.entities.getById('de0001_predict') === undefined")
    assert page.evaluate("viewer.entities.getById('de0001_predict_60') === undefined")
    assert errors == []


def test_prediction_helpers(browser: Any, globe_with_api: Any) -> None:
    globe, _api = globe_with_api
    (globe.data_dir / "aircraft.json").write_text(FIXTURE.read_text())
    page, errors = _open(browser, globe.url)
    _wait(page, "typeof predictionRows === 'function'")
    rows = page.evaluate("predictionRows({points: [], reason: 'no position in the last 5 s'})")
    assert rows == [["Prediction", "none: no position in the last 5 s"]]
    assert page.evaluate("predictionRows(null)") == []
    taxi = {
        "from": {"lat": 41.98, "lon": -87.9, "ground": True},
        "points": [{"h": 5, "lat": 41.9801, "lon": -87.9}, {"h": 60, "lat": 41.981, "lon": -87.9}],
    }
    assert page.evaluate("p => predictionDegreesHeights(p)", taxi) == [
        -87.9, 41.98, 0, -87.9, 41.9801, 0, -87.9, 41.981, 0,
    ]  # fmt: skip
    no_alt = {"from": {"lat": 41.0, "lon": -87.0, "alt_ft": 1000},
              "points": [{"h": 5, "lat": 41.1, "lon": -87.0}]}  # fmt: skip
    assert page.evaluate("p => predictionDegreesHeights(p)", no_alt)[-1] == 304.8
    assert page.evaluate("predictionDegreesHeights({points: []})") == []
    assert page.evaluate("predictionRows({points: [{h: 60, lat: 41, lon: -87}]})") == [
        ["In 60 s", "41.0000, -87.0000"]
    ]
    assert errors == []


def test_history_without_the_api(browser: Any, globe: GlobeServer) -> None:
    (globe.data_dir / "aircraft.json").write_text(FIXTURE.read_text())
    page, errors = _open(browser, globe.url)
    _wait_status(page, "Live: 4 aircraft")  # the live globe works as before
    _wait(page, "document.getElementById('historyStatus').textContent.includes('not running')")
    page.evaluate("openPanel('de0001')")
    _wait(page, "document.getElementById('aircraftPanelBody').textContent.includes('No history')")
    assert errors == []
