// history.js: trails and a click panel from the database, on Group 5's globe (Phase 12).
// Written by Group 11 (2026-12-17) for Group 5's app (IE 421 Spring 2025: Kaan Yigit,
// Jonathan Wang, Maison Wu, Bartu Koksal). Loaded after their atc_collision_tracker.js and uses
// its `viewer`, `aircraftEntities` and `RANDOM_DEMO`.
//
// - Trails: every TRAIL_EVERY_MS, /api/trails draws a line behind each aircraft on the globe
//   (the database API, `adsbt api serve`, through web/server.js). A trail is cut where two points
//   are further apart than a jump an aircraft cannot make (a replayed recording that starts again,
//   or a bad position), and only the part that ends at the aircraft is drawn.
// - Panel: one click on an aircraft (or its cone or trail) opens #aircraftPanel with
//   /api/aircraft/{hex} and an altitude chart from /api/track/{hex}. Group 5's double click
//   (follow the aircraft) is unchanged.
// - Prediction (Phase 15, 2026-12-18): while the panel is open, /api/predict/{hex} draws a dashed
//   line along where the aircraft is predicted to fly in the next 2 minutes, with points at +30,
//   +60 and +120 s, and the panel shows those positions, the typical error and the autopilot's
//   selected altitude and heading. Group 5's collision cones still use straight lines.
// Text from the database came over the air, so it is shown with textContent, never as HTML.
//
// Sources: CesiumJS 1.129 Entity polyline, PolylineDashMaterialProperty, point and label
// graphics, Cartesian3.fromDegreesArrayHeights, ScreenSpaceEventHandler LEFT_CLICK
// (https://cesium.com/learn/cesiumjs/ref-doc/), read 2026-12-17 and 2026-12-18.

const TRAIL_EVERY_MS = 5000;
const TRAIL_STEP_S = 5;
const MAX_GAP_S = 60;        // no point for this long: start a new trail
const MAX_SPEED_KT = 1200;   // faster than any airliner: a jump, not a flight
const FT_TO_M = 0.3048;
const PREDICT_MARKS = [30, 60, 120]; // seconds ahead marked on the predicted path

const historyState = {
  trails: new Map(),       // hex -> polyline entity
  selected: null,          // hex of the aircraft in the panel
  loading: null,           // hex whose panel request is on its way
  prediction: [],          // entities of the selected aircraft's predicted path
  minutes: 5,
  show: true,
};

// --- pure helpers (also used by the tests) --------------------------------------------------

function distanceNM(a, b) {
  const R = 3440.065; // NM
  const rad = Math.PI / 180;
  const dLat = (b.lat - a.lat) * rad;
  const dLon = (b.lon - a.lon) * rad;
  const h = Math.sin(dLat / 2) ** 2 +
    Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

// The points after the last jump, oldest first.
function lastSegment(points) {
  let start = 0;
  for (let i = 1; i < points.length; i++) {
    const dt = points[i].t - points[i - 1].t;
    const kt = dt > 0 ? distanceNM(points[i - 1], points[i]) / (dt / 3600) : Infinity;
    if (dt > MAX_GAP_S || kt > MAX_SPEED_KT) start = i;
  }
  return points.slice(start);
}

function altitudeM(p) {
  if (p.ground) return 0;
  return typeof p.alt_ft === 'number' ? p.alt_ft * FT_TO_M : null;
}

// [lon, lat, height, ...] for Cesium; points without an altitude are skipped.
function trailDegreesHeights(points) {
  const out = [];
  for (const p of lastSegment(points)) {
    const h = altitudeM(p);
    if (h !== null) out.push(p.lon, p.lat, h);
  }
  return out;
}

// [lon, lat, height, ...] of the predicted path, from the newest position. A point without an
// altitude keeps the height of the one before it (on the ground: 0).
function predictionDegreesHeights(pred) {
  const out = [];
  if (!pred || !pred.from || !(pred.points || []).length) return out;
  let h = altitudeM(pred.from);
  if (h === null) h = 0;
  out.push(pred.from.lon, pred.from.lat, h);
  for (const p of pred.points) {
    const ph = pred.from.ground ? 0 : altitudeM(p);
    if (ph !== null) h = ph;
    out.push(p.lon, p.lat, h);
  }
  return out;
}

// Rows of the panel's "Prediction" section.
function predictionRows(pred) {
  if (!pred) return [];
  const rows = [];
  if (!(pred.points || []).length) {
    if (pred.reason) rows.push(['Prediction', `none: ${pred.reason}`]);
  }
  for (const p of pred.points || []) {
    if (p.h !== 60 && p.h !== 120) continue;
    const alt = typeof p.alt_ft === 'number' ? ` · ${p.alt_ft.toLocaleString('en-US')} ft` : '';
    const err = typeof p.typical_error_m === 'number'
      ? ` (typically ±${Math.round(p.typical_error_m)} m)` : '';
    rows.push([`In ${p.h} s`, `${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}${alt}${err}`]);
  }
  const ap = pred.autopilot || {};
  if (typeof ap.selected_alt_ft === 'number') {
    rows.push(['Autopilot altitude', `${ap.selected_alt_ft.toLocaleString('en-US')} ft`]);
  }
  if (typeof ap.selected_heading_deg === 'number') {
    rows.push(['Autopilot heading', `${Math.round(ap.selected_heading_deg)}°`]);
  }
  return rows;
}

function utcTime(t) {
  return typeof t === 'number' ? new Date(t * 1000).toISOString().slice(11, 19) + ' UTC' : '–';
}

function utcDateTime(t) {
  return typeof t === 'number'
    ? new Date(t * 1000).toISOString().slice(0, 19).replace('T', ' ') + ' UTC' : '–';
}

// [section, [[label, value], ...]] for the panel; unknown values are left out.
function panelSections(d) {
  const row = (label, value) => (value === undefined || value === null || value === '')
    ? null : [label, String(value)];
  const rows = list => list.filter(Boolean);
  const p = (d.latest || {}).position || {};
  const v = (d.latest || {}).velocity || {};
  const id = (d.latest || {}).identification || {};
  const integ = (d.latest || {}).integrity || {};
  const sections = [
    ['Identity', rows([
      row('ICAO address', d.icao && d.icao.toUpperCase()),
      row('Registration', d.registration),
      row('Type', d.icao_type && (d.model ? `${d.icao_type} (${d.model})` : d.icao_type)),
      row('Operator', d.owner),
      row('Built', d.year),
      row('Callsigns', (d.callsigns || []).map(c => c.callsign).join(', ')),
    ])],
    ['Latest', rows([
      row('Altitude', p.ground ? 'on the ground'
        : (typeof p.alt_ft === 'number' ? `${p.alt_ft.toLocaleString('en-US')} ft` : undefined)),
      row('Position', typeof p.lat === 'number' ? `${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}` : undefined),
      row('Speed', typeof v.gs_kt === 'number' ? `${Math.round(v.gs_kt)} kt` : undefined),
      row('Track', typeof v.track_deg === 'number' ? `${Math.round(v.track_deg)}°` : undefined),
      row('Climb', typeof v.vrate_fpm === 'number' ? `${v.vrate_fpm} ft/min` : undefined),
      row('Squawk', id.squawk),
      row('Position time', p.t && utcTime(p.t)),
    ])],
    ['History', rows([
      row('First heard', utcDateTime(d.first_seen)),
      row('Last heard', utcDateTime(d.last_seen)),
      row('Messages (window)', d.messages),
    ])],
    ['Antennas', (d.antennas || []).map(a => [
      `${a.receiver}/${a.antenna}`,
      `${a.receptions.toLocaleString('en-US')} msgs` +
        (typeof a.avg_rssi_dbfs === 'number' ? ` · ${a.avg_rssi_dbfs.toFixed(1)} dBFS` : ''),
    ])],
    ['Integrity', rows([
      row('NIC', integ.nic), row('NACp', integ.nac_p), row('NACv', integ.nac_v),
      row('SIL', integ.sil), row('ADS-B version', integ.version),
    ])],
  ];
  return sections.filter(([, list]) => list.length > 0);
}

// --- DOM ------------------------------------------------------------------------------------

function hEl(tag, text, style) {
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (style) e.style.cssText = style;
  return e;
}

function setHistoryStatus(text, ok) {
  const s = document.getElementById('historyStatus');
  if (!s) return;
  s.textContent = text;
  s.style.color = ok ? '#8f8' : '#f88';
}

// Altitude over time as a small SVG line chart.
function altitudeChart(points) {
  const NS = 'http://www.w3.org/2000/svg';
  const pts = points.map(p => ({ t: p.t, h: p.ground ? 0 : p.alt_ft }))
    .filter(p => typeof p.h === 'number');
  const wrap = hEl('div');
  if (pts.length < 2) {
    wrap.appendChild(hEl('div', 'Not enough positions for a chart.', 'color:#aaa'));
    return wrap;
  }
  const W = 280, H = 90, pad = 4;
  const t0 = pts[0].t, t1 = pts[pts.length - 1].t;
  const hMax = Math.max(1000, ...pts.map(p => p.h));
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('width', W);
  svg.setAttribute('height', H);
  svg.setAttribute('id', 'altitudeChart');
  const line = document.createElementNS(NS, 'polyline');
  line.setAttribute('fill', 'none');
  line.setAttribute('stroke', '#ffcc00');
  line.setAttribute('stroke-width', '2');
  line.setAttribute('points', pts.map(p => {
    const x = pad + (W - 2 * pad) * (t1 > t0 ? (p.t - t0) / (t1 - t0) : 0);
    const y = H - pad - (H - 2 * pad) * (p.h / hMax);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' '));
  svg.appendChild(line);
  wrap.appendChild(svg);
  wrap.appendChild(hEl('div',
    `${utcTime(t0)} – ${utcTime(t1)} · up to ${hMax.toLocaleString('en-US')} ft`,
    'color:#aaa; font-size:11px'));
  return wrap;
}

function renderPanel(detail, track, prediction) {
  const body = document.getElementById('aircraftPanelBody');
  const title = document.getElementById('aircraftPanelTitle');
  if (!body || !title) return;
  const callsign = (detail.callsigns || [])[0];
  title.textContent = (callsign && callsign.callsign) || detail.icao.toUpperCase();
  body.replaceChildren();
  const sections = panelSections(detail);
  const predicted = predictionRows(prediction);
  if (predicted.length) {
    const at = Math.max(1, sections.findIndex(([name]) => name === 'Latest') + 1);
    sections.splice(at, 0, ['Prediction (method: intent)', predicted]);
  }
  for (const [name, list] of sections) {
    body.appendChild(hEl('h4', name, 'margin:10px 0 4px; color:#ffcc00'));
    const table = hEl('table', undefined, 'width:100%; border-collapse:collapse');
    for (const [label, value] of list) {
      const tr = hEl('tr');
      tr.appendChild(hEl('td', label, 'color:#aaa; padding:1px 6px 1px 0; white-space:nowrap'));
      tr.appendChild(hEl('td', value, 'text-align:right'));
      table.appendChild(tr);
    }
    body.appendChild(table);
  }
  body.appendChild(hEl('h4', 'Altitude, last 30 minutes', 'margin:10px 0 4px; color:#ffcc00'));
  body.appendChild(altitudeChart(track.points || []));
}

function showPanelMessage(text) {
  const body = document.getElementById('aircraftPanelBody');
  if (body) body.replaceChildren(hEl('div', text, 'color:#f88'));
}

async function fetchJson(url) {
  const r = await fetch(url, { cache: 'no-store' });
  const body = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(body.error || body.detail || `HTTP ${r.status}`);
  return body;
}

async function refreshPanel() {
  const hex = historyState.selected;
  if (!hex || historyState.loading === hex) return; // the last answer has not come yet
  historyState.loading = hex;
  try {
    const [detail, track, prediction] = await Promise.all([
      fetchJson(`/api/aircraft/${hex}`),
      fetchJson(`/api/track/${hex}?minutes=30&step=10`),
      // the panel works without a prediction (an older API, or none in the last minute)
      fetchJson(`/api/predict/${hex}?horizon=120&step=5`).catch(() => null),
    ]);
    if (historyState.selected === hex) {
      renderPanel(detail, track, prediction);
      drawPrediction(hex, prediction);
    }
  } catch (err) {
    if (historyState.selected === hex) showPanelMessage(`No history: ${err.message}`);
  } finally {
    if (historyState.loading === hex) historyState.loading = null;
  }
}

function openPanel(hex) {
  if (historyState.selected !== hex) clearPrediction();
  historyState.selected = hex;
  const panel = document.getElementById('aircraftPanel');
  if (!panel) return;
  panel.style.display = 'block';
  document.getElementById('aircraftPanelTitle').textContent = hex.toUpperCase();
  showPanelMessage('Loading…');
  styleTrails();
  refreshPanel();
}

function closePanel() {
  historyState.selected = null;
  clearPrediction();
  const panel = document.getElementById('aircraftPanel');
  if (panel) panel.style.display = 'none';
  styleTrails();
}

// --- trails on the globe --------------------------------------------------------------------

function trailStyle(hex) {
  const on = hex === historyState.selected;
  return {
    width: on ? 4 : 2,
    material: on ? Cesium.Color.YELLOW : Cesium.Color.CYAN.withAlpha(0.55),
  };
}

function styleTrails() {
  for (const [hex, ent] of historyState.trails) {
    const s = trailStyle(hex);
    ent.polyline.width = s.width;
    ent.polyline.material = s.material;
  }
  viewer.scene.requestRender();
}

function removeTrail(hex) {
  const ent = historyState.trails.get(hex);
  if (ent) viewer.entities.remove(ent);
  historyState.trails.delete(hex);
}

// Draw the trails of the aircraft now on the globe; drop the others.
function applyTrails(trails) {
  const keep = new Set();
  for (const tr of trails) {
    const hex = tr.icao;
    if (!historyState.show || !aircraftEntities.has(hex)) continue;
    const coords = trailDegreesHeights(tr.points);
    if (coords.length < 6) continue; // fewer than two points
    keep.add(hex);
    const positions = Cesium.Cartesian3.fromDegreesArrayHeights(coords);
    const existing = historyState.trails.get(hex);
    if (existing) {
      existing.polyline.positions = positions;
    } else {
      historyState.trails.set(hex, viewer.entities.add({
        id: `${hex}_trail`,
        polyline: { positions, ...trailStyle(hex) },
      }));
    }
  }
  for (const hex of [...historyState.trails.keys()]) {
    if (!keep.has(hex)) removeTrail(hex);
  }
  viewer.scene.requestRender();
}

async function pollTrails() {
  if (!historyState.show) {
    applyTrails([]);
    return;
  }
  try {
    const body = await fetchJson(`/api/trails?minutes=${historyState.minutes}&step=${TRAIL_STEP_S}`);
    applyTrails(body.trails || []);
    setHistoryStatus(`History: ${historyState.trails.size} trails`, true);
  } catch (err) {
    setHistoryStatus(`History: ${err.message}`, false);
  }
  refreshPanel();
}

// --- predicted path -------------------------------------------------------------------------

function clearPrediction() {
  for (const ent of historyState.prediction) viewer.entities.remove(ent);
  historyState.prediction = [];
  viewer.scene.requestRender();
}

function drawPrediction(hex, pred) {
  clearPrediction();
  const coords = predictionDegreesHeights(pred);
  if (coords.length < 6) return;
  historyState.prediction.push(viewer.entities.add({
    id: `${hex}_predict`,
    polyline: {
      positions: Cesium.Cartesian3.fromDegreesArrayHeights(coords),
      width: 3,
      material: new Cesium.PolylineDashMaterialProperty({
        color: Cesium.Color.ORANGE, dashLength: 16,
      }),
    },
  }));
  // marks at +30, +60, +120 s: coords holds the start, then one point per pred.points entry
  pred.points.forEach((p, i) => {
    if (!PREDICT_MARKS.includes(p.h)) return;
    const [lon, lat, h] = coords.slice(3 * (i + 1), 3 * (i + 2));
    historyState.prediction.push(viewer.entities.add({
      id: `${hex}_predict_${p.h}`,
      position: Cesium.Cartesian3.fromDegrees(lon, lat, h),
      point: { pixelSize: 7, color: Cesium.Color.ORANGE },
      label: {
        text: `+${p.h} s`, font: '12px sans-serif', fillColor: Cesium.Color.ORANGE,
        pixelOffset: new Cesium.Cartesian2(0, -14),
      },
    }));
  });
  viewer.scene.requestRender();
}

// --- wiring ---------------------------------------------------------------------------------

function hexFromPick(picked) {
  const id = picked && picked.id && picked.id.id;
  if (typeof id !== 'string') return null;
  const hex = id.replace(/_(cone|trail|predict(_\d+)?)$/, '');
  return aircraftEntities.has(hex) ? hex : null;
}

function startHistory() {
  if (typeof RANDOM_DEMO !== 'undefined' && RANDOM_DEMO) return; // made-up planes: no history
  const close = document.getElementById('aircraftPanelClose');
  if (close) close.onclick = closePanel;
  const toggle = document.getElementById('trailToggle');
  if (toggle) toggle.onchange = () => { historyState.show = toggle.checked; pollTrails(); };
  const minutes = document.getElementById('trailMinutes');
  if (minutes) minutes.onchange = () => { historyState.minutes = +minutes.value; pollTrails(); };
  viewer.screenSpaceEventHandler.setInputAction(click => {
    const hex = hexFromPick(viewer.scene.pick(click.position));
    if (hex) openPanel(hex);
  }, Cesium.ScreenSpaceEventType.LEFT_CLICK);
  pollTrails();
  setTimeout(pollTrails, 1500); // again once the first live snapshot has placed the aircraft
  setInterval(pollTrails, TRAIL_EVERY_MS);
}

if (typeof module !== 'undefined') {
  module.exports = {
    lastSegment, trailDegreesHeights, panelSections, distanceNM,
    predictionDegreesHeights, predictionRows,
  };
} else {
  startHistory();
}
