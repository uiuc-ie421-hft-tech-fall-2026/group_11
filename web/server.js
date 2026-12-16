// server.js
// Written by Group 5 (IE 421 Spring 2025: Kaan Yigit, Jonathan Wang, Maison Wu, Bartu Koksal).
// Changed by Group 11 (2026-12-11): serves the decoder's aircraft.json at /data/aircraft.json
// (folder from AIRCRAFT_JSON_DIR, default ../data/live/json, written by `adsbt pipeline up`).
require('dotenv').config();

const express = require('express');
const path    = require('path');
const fs      = require('fs'); // Group 11
const app     = express();
const PORT    = process.env.PORT || 8001;

// 1) Serve your app’s public files
app.use(express.static(path.join(__dirname, 'public')));

app.use('/models', express.static(path.join(__dirname, 'public/models')));

// 2) Serve Cesium from npm’s build folder
app.use('/Cesium', express.static(path.join(__dirname,
  'node_modules/cesium/Build/Cesium')));

// Group 11: the live aircraft list written by readsb (--write-json), read fresh on every request.
// Sources: readsb --write-json (https://github.com/wiedehopf/readsb), aircraft.json fields as in
// dump1090-fa README-json.md (https://github.com/flightaware/dump1090/blob/master/README-json.md).
const AIRCRAFT_JSON_DIR = path.resolve(__dirname,
  process.env.AIRCRAFT_JSON_DIR || '../data/live/json');
app.get('/data/aircraft.json', (req, res) => {
  res.set('Cache-Control', 'no-store');
  res.sendFile(path.join(AIRCRAFT_JSON_DIR, 'aircraft.json'), err => {
    if (err && !res.headersSent) {
      res.status(404).json({ error: 'no aircraft.json yet: is `adsbt pipeline up` running?' });
    }
  });
});

// Group 11: the newest calibration drift line per antenna (`adsbt drift run --out`, one JSON object
// per line) and the age of the file, so the page can tell when the report stopped.
const DRIFT_JSONL = path.resolve(__dirname, process.env.DRIFT_JSONL || '../data/live/drift.jsonl');
app.get('/data/drift.json', async (req, res) => {
  res.set('Cache-Control', 'no-store');
  try {
    const [text, stat] = await Promise.all([
      fs.promises.readFile(DRIFT_JSONL, 'utf8'), fs.promises.stat(DRIFT_JSONL)]);
    const newest = new Map();
    for (const line of text.split('\n').slice(0, -1)) { // the last piece may be half written
      const r = JSON.parse(line);
      newest.set(r.stream, r);
    }
    res.json({ age_s: (Date.now() - stat.mtimeMs) / 1000, reports: [...newest.values()] });
  } catch {
    res.status(404).json({ error: 'no drift report yet: is `adsbt drift run` running?' });
  }
});

// 3) Return only the Cesium Ion token in JSON
app.get('/config', (req, res) => {
  res.json({ CESIUM_ION_TOKEN: process.env.CESIUM_ION_TOKEN });
});

app.listen(PORT, () => {
  console.log(`Server running at http://localhost:${PORT}`);
  console.log(`Aircraft from ${path.join(AIRCRAFT_JSON_DIR, 'aircraft.json')}`);
});
