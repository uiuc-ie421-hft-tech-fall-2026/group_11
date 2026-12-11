// live_feed.js: feeds Group 5's globe from the decoder instead of random planes.
// Written by Group 11 (2026-12-11) for Group 5's app (IE 421 Spring 2025: Kaan Yigit,
// Jonathan Wang, Maison Wu, Bartu Koksal), whose aircraft records already use dump1090/readsb
// aircraft.json field names (hex, flight, lat, lon, alt_baro, track, gs, baro_rate).
//
// Every second it fetches /data/aircraft.json (readsb --write-json, served by server.js) and
// replaces the list of aircraft. Positions are shown as the decoder reported them; the browser
// does not move aircraft on its own clock. The time shown is the time in the data (`now`).
//
// Sources: readsb --write-json (https://github.com/wiedehopf/readsb); field meanings from
// dump1090-fa README-json.md (https://github.com/flightaware/dump1090/blob/master/README-json.md):
// `now` (seconds since 1970 when the file was written), `seen_pos` (seconds since the last
// position), `alt_baro` (feet, or the string "ground"), `gs` (knots), `track` (degrees),
// `baro_rate` / `geom_rate` (feet per minute); readsb `t` (type designator) and `r`
// (registration) come from its --db-file.

const LIVE_FEED_URL = '/data/aircraft.json';
const LIVE_FEED_STALE_S = 60; // drop aircraft whose last position is older than this

// readsb record -> Group 5 state, or null when it cannot be placed on the globe.
function aircraftFromReadsb(rec, now) {
  if (typeof rec.lat !== 'number' || typeof rec.lon !== 'number') return null;
  if (typeof rec.seen_pos === 'number' && rec.seen_pos > LIVE_FEED_STALE_S) return null;
  let alt = rec.alt_baro === 'ground' ? 0 : rec.alt_baro;
  if (typeof alt !== 'number') alt = rec.alt_geom;
  if (typeof alt !== 'number') return null;
  const rate = typeof rec.baro_rate === 'number' ? rec.baro_rate : rec.geom_rate;
  const motionKnown = typeof rec.gs === 'number' && typeof rec.track === 'number';
  return {
    hex: rec.hex,
    flight: (rec.flight || '').trim() || rec.hex.toUpperCase(),
    lat: rec.lat,
    lon: rec.lon,
    alt_baro: alt,
    // Group 5's prediction and collision code needs numbers; aircraft whose speed or track
    // is unknown are drawn but left out of the collision check (motionKnown = false).
    track: motionKnown ? rec.track : 0,
    gs: motionKnown ? rec.gs : 0,
    baro_rate: typeof rate === 'number' ? rate : 0,
    motionKnown,
    icaoType: rec.t,          // undefined when the aircraft database has no entry
    registration: rec.r,
    positionTime: typeof now === 'number' ? now - (rec.seen_pos || 0) : undefined,
  };
}

function aircraftFromDoc(doc) {
  const out = [];
  for (const rec of doc.aircraft || []) {
    const ac = aircraftFromReadsb(rec, doc.now);
    if (ac) out.push(ac);
  }
  return out;
}

// Replace the aircraft list in place and remove globe entities of aircraft that are gone.
// `states`, `entities` and `cones` are Group 5's aircraftStates array and entity maps.
function applySnapshot(list, states, entities, cones, viewer) {
  const keep = new Set(list.map(a => a.hex));
  for (const [hex, ent] of entities) {
    if (!keep.has(hex)) {
      viewer.entities.remove(ent);
      entities.delete(hex);
      const cone = cones.get(hex + '_cone');
      if (cone) { viewer.entities.remove(cone); cones.delete(hex + '_cone'); }
    }
  }
  states.length = 0;
  states.push(...list);
}

function formatDataTime(now) {
  if (typeof now !== 'number') return 'unknown';
  return new Date(now * 1000).toISOString().slice(11, 19) + ' UTC';
}

function setFeedStatus(text, ok) {
  const el = document.getElementById('feedStatus');
  if (!el) return;
  el.textContent = text;
  el.style.color = ok ? '#8f8' : '#f88';
}

async function pollLiveFeed(onSnapshot) {
  try {
    const r = await fetch(LIVE_FEED_URL, { cache: 'no-store' });
    if (!r.ok) {
      setFeedStatus('Decoder: no aircraft.json yet (is the pipeline running?)', false);
      return;
    }
    const doc = await r.json();
    const list = aircraftFromDoc(doc);
    onSnapshot(list, doc);
    setFeedStatus(`Live: ${list.length} aircraft · data time ${formatDataTime(doc.now)}`, true);
  } catch (err) {
    setFeedStatus('Decoder feed error: ' + err.message, false);
  }
}

function startLiveFeed(onSnapshot, intervalMs = 1000) {
  pollLiveFeed(onSnapshot);
  return setInterval(() => pollLiveFeed(onSnapshot), intervalMs);
}

if (typeof module !== 'undefined') {
  module.exports = { aircraftFromReadsb, aircraftFromDoc, applySnapshot, formatDataTime };
}
