// drift_status.js: shows the calibration drift report on Group 5's globe. Written by Group 11
// (2026-12-16).
//
// Every 5 seconds it fetches /data/drift.json: the newest line per antenna that `adsbt drift run
// --out data/live/drift.jsonl` has written, and how long ago the file changed. It only shows what
// the report says; the limits behind DRIFT are in configs/drift.toml. See docs/drift.md.

const DRIFT_URL = '/data/drift.json';

function driftState(r) {
  if (r.confidence === 'none') return ['NO DATA', '#9e9e9e'];
  if ((r.alerts || []).length) return [`DRIFT: ${r.alerts.join(', ')}`, '#ff5252'];
  if (r.confidence === 'low') return ['UNSURE', '#ffcc00'];
  return ['OK', '#4CAF50'];
}

function driftValue(v, digits, unit) {
  return typeof v === 'number' ? `${v >= 0 ? '+' : ''}${v.toFixed(digits)} ${unit}` : '-';
}

function driftLine(parent, text, style) {
  const el = document.createElement('div');
  el.textContent = text; // never innerHTML: names come from a config file
  el.style.cssText = style || '';
  parent.appendChild(el);
}

function showDrift(doc) {
  const box = document.getElementById('driftStatus');
  box.replaceChildren();
  driftLine(box, 'Antenna calibration', 'color:#ffcc00; font-weight:bold; margin-bottom:4px;');
  const reports = (doc && doc.reports) || [];
  if (!reports.length) {
    driftLine(box, doc ? 'Waiting for the first report' : 'Not running (adsbt drift run)');
    return;
  }
  for (const r of reports) {
    const [label, color] = driftState(r);
    driftLine(box, `${r.stream}: ${label}`, `color:${color}; font-weight:bold;`);
    driftLine(box, `phase ${driftValue(r.phase_deg, 1, '°')}, gain ${driftValue(r.gain_db, 2, 'dB')}, ` +
      `time ${driftValue(r.time_ns, 1, 'ns')}`);
    driftLine(box, `${r.planes} stopped aircraft, ${r.start}-${r.end} s` +
      (r.reason ? `; ${r.reason}` : ''), 'color:#bbb;');
  }
  // two windows without a new line: the report has ended or stopped
  if (doc.age_s > 2 * (reports[0].end - reports[0].start)) {
    driftLine(box, `Not updating: last report ${Math.round(doc.age_s / 60)} min ago`, 'color:#ffcc00;');
  }
}

async function pollDrift() {
  try {
    const res = await fetch(DRIFT_URL, { cache: 'no-store' });
    showDrift(res.ok ? await res.json() : null);
  } catch {
    showDrift(null);
  }
  setTimeout(pollDrift, 5000);
}
pollDrift();
