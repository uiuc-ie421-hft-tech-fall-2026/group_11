Cesium.Ion.defaultAccessToken = window.CESIUM_ION_TOKEN;

const viewer = new Cesium.Viewer("cesiumContainer", {
  requestRenderMode : true,
  shouldAnimate: true,
  timeline: false,
  animation: false,
  baseLayerPicker: false // optional: hides layer switcher
});

viewer.camera.flyTo({
  destination: Cesium.Cartesian3.fromDegrees(-87.6298, 41.8781, 15000),
  duration: 2
});

const aircraftStates = [];
const aircraftEntities = new Map();
const coneEntities = new Map();

let selectedTypes = new Set(["Large Jet", "Small Jet", "Light Aircraft", "Rotary Wing", "Military"]);
const icao_lookup = {
  "Large Jet": [
      // Heavy & Commercial
      "A388", "B744", "B748", "B777", "B788", "B789", "B78X", "A359", "A35K", "MD11", "DC10", "AN124", "C17", "A124",
      "B737", "B738", "B739", "B38M", "A320", "A319", "A321", "CRJ9", "CRJ7",
      // Cargo Jets
      "MD10", "A306", "B763", "B752", "B752F"
  ],
  "Small Jet": [
      // Regional Jets
      "E170", "E175", "E190", "E195",
      // Bizjets
      "CL60", "C750", "G650", "GLF5", "G700", "G750", "GL7T", "FA7X", "F900", "GLF6",
      "LJ60", "LJ45", "C700", "C68A", "C25B", "C56X", "F2TH", "E50P", "E55P", "G280",
      // VLJs
      "HA420", "E500", "VLUJ"
  ],
  "Light Aircraft": [
      // GA piston
      "C172", "C182", "C206", "PA28", "PA32", "SR22", "DA40", "DA42", "M20P", "BE36", "BE58",
      // Turboprops
      "PC12", "TBM9", "P46T", "C208", "BE9L", "BE20", "B350", "DHC8", "AT72", "SF34"
  ],
  "Rotary Wing": [
      "B06", "H60", "EC45", "R44", "R66", "AS50", "CH47", "S76", "UH1", "AW139", "AH64"
  ],
  "Military": [
      "F16", "F22", "F35", "F15", "B1", "B2", "B52", "A10", "C130", "KC10", "KC135", "E3TF", "MQ9", "RQ4", "T38"
  ]
};

// ============ Aircraft Type Filter ============
let showAircrafts = true;
// document.getElementById('aircraftToggle').addEventListener('change', (e) => {
//   showAircrafts = e.target.checked;
//   for (const entity of aircraftEntities.values()) {sd
//     entity.show = showAircrafts;
//   }
// });

const typeFilterSelect = document.getElementById("typeFilterSelect");
typeFilterSelect.addEventListener("change", () => {
  const selectedOptions = Array.from(typeFilterSelect.selectedOptions).map(opt => opt.value);
  if (selectedOptions.includes("Show All")) {
    // If "Show All" is selected, select all options
    Array.from(typeFilterSelect.options).forEach(opt => opt.selected = true);
    selectedTypes = new Set(Array.from(typeFilterSelect.options).map(opt => opt.value));
  } else {
    // If "Show All" is deselected, just use the selected options
    selectedTypes = new Set(selectedOptions);
  }
  applyTypeFilter();
});

function getAircraftCategory(icaoType) {
  const icao = icaoType?.toUpperCase();
  for (const [category, codes] of Object.entries(icao_lookup)) {
    if (codes.includes(icao)) return category;
  }
  return "Unknown";
}

function applyTypeFilter() {
  for (const [hex, entity] of aircraftEntities) {
    const ac = aircraftStates.find(a => a.hex === hex);
    if (!ac) continue

    const type = getAircraftCategory(ac.icaoType);
    const isVisible = selectedTypes.has(type);
    entity.show = isVisible;

    const coneId = hex + "_cone";
    const coneEnt = viewer.entities.getById(coneId);
    if (coneEnt) {
      coneEnt.show = isVisible;
    }
  }
}

// ============ Parameters Tuning ============
// grab UI elements
const collisionBox       = document.getElementById('collisionBox');
const inputMaxHorizSepNM = document.getElementById('maxHorizSepNM');
const inputMaxVertSepFt  = document.getElementById('maxVertSepFt');
const inputHalfAngle     = document.getElementById('coneHalfAngleDeg');
const inputHorizonSec    = document.getElementById('horizonSec');
const inputSigmaD        = document.getElementById('sigmaD');
const inputSigmaT        = document.getElementById('sigmaT');

// parameter object, updated from UI
const params = {
  maxHorizSepNM:    +inputMaxHorizSepNM.value,
  maxVertSepFt:     +inputMaxVertSepFt.value,
  coneHalfAngleDeg: +inputHalfAngle.value,
  horizonSec:       +inputHorizonSec.value,
  gaussianParams: {
    sigmaD: +inputSigmaD.value,
    sigmaT: +inputSigmaT.value
  }
};

// listen for UI changes and update params
[inputMaxHorizSepNM, inputMaxVertSepFt,
  inputHalfAngle, inputHorizonSec,
  inputSigmaD, inputSigmaT
].forEach(input => {
  input.addEventListener('change', () => {
    params.maxHorizSepNM    = +inputMaxHorizSepNM.value;
    params.maxVertSepFt     = +inputMaxVertSepFt.value;
    params.coneHalfAngleDeg = +inputHalfAngle.value;
    params.horizonSec       = +inputHorizonSec.value;
    params.gaussianParams.sigmaD = +inputSigmaD.value;
    params.gaussianParams.sigmaT = +inputSigmaT.value;
  });
});

// ============ Random Aircraft Generator ============
function randomIcaoType() {
    const allTypes = [...icao_lookup["Small Jet"], ...icao_lookup["Large Jet"], ...icao_lookup["Light Aircraft"], ...icao_lookup["Rotary Wing"], ...icao_lookup["Military"]];
    return allTypes[Math.floor(Math.random() * allTypes.length)];
}

function generateTestAircraft(n) {
  const arr = [];
  for (let i = 0; i < n; i++) {
    arr.push({
      hex: `HEX${i}`,                           // unique 24-bit value
      flight: `FLT${100+i}`,                    // callsign or flight number
      lat: 41.88 + (Math.random()-0.5)*0.1,     // decimal degrees
      lon: -87.63 + (Math.random()-0.5)*0.1,    // decimal degrees
      alt_baro: 10000 + Math.random()*500,      // feet
      track: Math.random()*360,                 // heading in degrees clockwise from true north (0-359)
      gs: 100 + Math.random()*100,              // ground speed in knots, calculated from eastward/northward velocity components
      baro_rate: (Math.random()-0.5)*1000,      // vertical speed in ft/min
      lastUpdate: Date.now(),
      icaoType: randomIcaoType()                //to be able to fetch the model type
    });
  }
  return arr;
}

// ============ Helper Functions ============
// Choose model URL for each category
function getModelUriForAircraft(icaoType) {
  const icao = icaoType?.toUpperCase() || '';

  for (const [category, codes] of Object.entries(icao_lookup)) {
      if (codes.includes(icao)) {
          switch (category) {
              //case "Heavy": return "models/heavy.glb";
              case "Large Jet": return "models/heavy.glb"; //might use cargo.glb depending on render issues
              case "Small Jet": return "models/small_plane.glb";
              case "Light Aircraft": return "models/light.glb";
              case "Rotary Wing": return "models/helicopter.glb";
              case "Military": return "models/military.glb";
          }
      }
  }
  return "models/cargo.glb"; // fallback
}

function getModelSizeForAircraft(icaoType) {
  const icao = icaoType?.toUpperCase() || '';

  for (const [category, codes] of Object.entries(icao_lookup)) {
      if (codes.map(code => code.toUpperCase()).includes(icao)) {
          switch (category) {
              case "Light Aircraft":
                  return 2.5
              case "Large Jet":
                  return 0.04;
              case "Small Jet":
                  return 2.5;
              case "Rotary Wing":
                  return 0.5;
              case "Military":
                  return 0.3;
          }
      }
  }
  return 12.0;
}

function getHeadingDeduction(icaoType) {
  const icao = icaoType?.toUpperCase() || '';

  for (const [category, codes] of Object.entries(icao_lookup)) {
      if (codes.map(code => code.toUpperCase()).includes(icao)) {
          switch (category) {
              case "Light Aircraft":
                  return 90;
              case "Large Jet":
                  return 120;
              case "Small jet":
                  return 90;
              case "Rotary Wing":
                  return 90;
              case "Military":
                  return -90;
              }
          }
      }
      return 90;
}

// Predict an aircraft's future Cartesian3 position in ECEF
function predictFuturePosition(ac, secs = params.horizonSec) {
  const distNM     = (ac.gs / 3600) * secs;
  const headingRad = Cesium.Math.toRadians(ac.track);
  const deltaLat = distNM * Math.cos(headingRad) / 60;
  const deltaLon = distNM * Math.sin(headingRad) / (60 * Math.cos(Cesium.Math.toRadians(ac.lat)));

  const futureLat = ac.lat + deltaLat;
  const futureLon = ac.lon + deltaLon;
  const altMeters   = ac.alt_baro * 0.3048;
  const vertMs      = (ac.baro_rate / 60) * 0.3048; // ft/min → ft/s → m/s
  const futureAlt   = altMeters + vertMs * secs;

  return Cesium.Cartesian3.fromDegrees(futureLon, futureLat, futureAlt);
}

// Horizontal great-circle distance (NM)
function getHorizDistanceNM(a, b) {
  const R = 3440; // NM
  const dLat = Cesium.Math.toRadians(b.lat - a.lat);
  const dLon = Cesium.Math.toRadians(b.lon - a.lon);
  const sin2Lat = Math.sin(dLat / 2) ** 2;
  const sin2Lon = Math.sin(dLon / 2) ** 2;
  const cosLat = Math.cos(Cesium.Math.toRadians(a.lat)) *
                 Math.cos(Cesium.Math.toRadians(b.lat));
  const a1 = sin2Lat + cosLat * sin2Lon;
  return R * 2 * Math.atan2(Math.sqrt(a1), Math.sqrt(1 - a1));
}

// Vertical separation (ft)
function getVertSepFt(a, b) {
  return Math.abs(a.alt_baro - b.alt_baro);
}

// Velocity vector (m/s)
function getVelocityMeterSec(a) {
  // Unit conversions
  const speedMS   = a.gs * 0.5144444444;            // knots → m/s
  const vertMS    = a.baro_rate * 0.00508;          // ft/min → m/s
  const trackRad  = Cesium.Math.toRadians(a.track); // degrees → rad

  // Local ENU components
  const vxEast    = speedMS * Math.sin(trackRad);
  const vyNorth   = speedMS * Math.cos(trackRad);
  const vzUp      = vertMS;

  // 4) Build ENU velocity vector
  const velocityENU = new Cesium.Cartesian3(vxEast, vyNorth, vzUp);

  // 5) (Optional) Transform to ECEF
  const position      = Cesium.Cartesian3.fromDegrees(a.lon, a.lat, a.alt_baro * 0.3048);
  const enuToFixed    = Cesium.Transforms.eastNorthUpToFixedFrame(position);
  const velocityECEF  = Cesium.Matrix4.multiplyByPointAsVector(
    enuToFixed,
    new Cesium.Cartesian4(velocityENU.x, velocityENU.y, velocityENU.z, 0.0),
    new Cesium.Cartesian3()
  );
  return velocityECEF;
}

// Function to track camera to a specific aircraft
function trackAircraft(hex) {
  const ac = aircraftStates.find(a => a.hex === hex);
  if (!ac) return;
  
  const pos = Cesium.Cartesian3.fromDegrees(ac.lon, ac.lat, ac.alt_baro * 0.3048);
  viewer.camera.flyTo({
    destination: pos,
    orientation: {
      heading: Cesium.Math.toRadians(ac.track),
      pitch: Cesium.Math.toRadians(-30),
      roll: 0.0
    },
    duration: 1.0
  });
}

// Update collisionBox UI based on alerts[]
function updateCollisionBox(alerts) {
  if (alerts.length === 0) {
    collisionBox.innerHTML = `
      <h3>
        <span style="color: #4CAF50">✓</span>
        No Conflicts Detected
      </h3>`;
  } else {
    const items = alerts.map(({ A, B, d, t, score, level }) => {
      const riskClass = score > 0.8 ? 'risk-high' : score > 0.5 ? 'risk-medium' : 'risk-low';
      const timeToCPA = t.toFixed(1);
      const distanceAtCPA = d.toFixed(1);
      const riskPercent = (score * 100).toFixed(1);
      
      return `
        <li class="${riskClass}" style="cursor: pointer;">
          <div class="flight-info">
            <span onclick="trackAircraft('${A.hex}')" style="text-decoration: underline;">${A.flight}</span> 
            ⇄ 
            <span onclick="trackAircraft('${B.hex}')" style="text-decoration: underline;">${B.flight}</span>
          </div>
          <div class="risk-info">
            <div>Risk: ${riskPercent}%</div>
            <div>CPA in ${timeToCPA}s at ${distanceAtCPA} NM</div>
            <div>Types: ${getAircraftCategory(A.icaoType)} ⇄ ${getAircraftCategory(B.icaoType)}</div>
          </div>
        </li>`;
    }).join('');

    collisionBox.innerHTML = `
      <h3>
        <span style="color: #ff4444">⚠</span>
        ${alerts.length} Potential Conflict${alerts.length > 1 ? 's' : ''}
      </h3>
      <ul>${items}</ul>`;
  }
}

// ============ Main Logic ============
aircraftStates.push(...generateTestAircraft(50)); // more realistic congestion

//sendTrainingSnapshot();


function updateAircraftPositions() {
    const now = Date.now();
    for (const ac of aircraftStates) {
        const dt = (now - ac.lastUpdate) / 1000; // seconds
        const distNM = (ac.gs / 3600) * dt;
        const headingRad = Cesium.Math.toRadians(ac.track);
        const deltaLat = distNM * Math.cos(headingRad) / 60;
        const deltaLon = distNM * Math.sin(headingRad) / (60 * Math.cos(Cesium.Math.toRadians(ac.lat)));
        ac.lat += deltaLat;
        ac.lon += deltaLon;
        ac.alt_baro += (ac.baro_rate / 60) * dt; // ft/min to ft/sec
        ac.lastUpdate = now;
    }
}

function updateEntities() {
  for (const ac of aircraftStates) {
    const pos = Cesium.Cartesian3.fromDegrees(ac.lon, ac.lat, ac.alt_baro * 0.3048);
    const future = predictFuturePosition(ac);

    // Compute cone geometry
    const speedMs    = ac.gs * 0.5144444;           // knots → m/s
    const coneLen    = speedMs * params.horizonSec; // meters
    const coneRad    = coneLen * Math.tan(Cesium.Math.toRadians(params.coneHalfAngleDeg));

    const velECEF  = getVelocityMeterSec(ac);
    Cesium.Cartesian3.normalize(velECEF, velECEF);
    Cesium.Cartesian3.negate(velECEF, velECEF);

    // Compute cone orientation & offset
    const axis  = Cesium.Cartesian3.cross(Cesium.Cartesian3.UNIT_Z, velECEF, new Cesium.Cartesian3());
    const angle = Math.acos(Cesium.Cartesian3.dot(Cesium.Cartesian3.UNIT_Z, velECEF));
    const quat  = Cesium.Quaternion.fromAxisAngle(axis, angle);
    const halfVec = Cesium.Cartesian3.multiplyByScalar(velECEF, coneLen * 0.5, new Cesium.Cartesian3());
    const coneCenter = Cesium.Cartesian3.subtract(pos, halfVec, new Cesium.Cartesian3());

    const hpr = new Cesium.HeadingPitchRoll(Cesium.Math.toRadians(ac.track - getHeadingDeduction(ac.icaoType)), 0, 0);
    const orientation = Cesium.Transforms.headingPitchRollQuaternion(pos, hpr);

    if (!aircraftEntities.has(ac.hex)) {
      const modelEnt = viewer.entities.add({
        id: ac.hex,
        name: ac.flight,
        position: pos,
        orientation: orientation,
        model: {
          uri: getModelUriForAircraft(ac.icaoType),
          scale: getModelSizeForAircraft(ac.icaoType),
          minimumPixelSize: 64,
          maximumScale: 2000,
          colorBlendMode: Cesium.ColorBlendMode.MIX
        },
        polyline: {
          positions: [pos, future],
          width: 2,
          material: Cesium.Color.SKYBLUE
        },
        label: {
          text: ac.flight,
          font: "14px sans-serif",
          fillColor: Cesium.Color.WHITE,
          style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          outlineWidth: 2,
          verticalOrigin: Cesium.VerticalOrigin.TOP
        }
      });
      aircraftEntities.set(ac.hex, modelEnt);
    } else {
      const modelEnt = aircraftEntities.get(ac.hex);
      modelEnt.position    = pos;
      modelEnt.orientation = orientation;
      modelEnt.polyline.positions = [pos, future];
    }

    const coneId = ac.hex + "_cone";
    if (!coneEntities.has(coneId)) {
      const coneEnt = viewer.entities.add({
        id: coneId,
        position: coneCenter,
        orientation: new Cesium.ConstantProperty(quat),
        cylinder: {
          length: coneLen,
          topRadius: 0.0,
          bottomRadius: coneRad,
          material: Cesium.Color.YELLOW.withAlpha(0.12),
          outline: true,
          outlineColor: Cesium.Color.YELLOW
        }
      });
      coneEntities.set(coneId, coneEnt);
    } else {
      const coneEnt = coneEntities.get(coneId);
      coneEnt.position    = coneCenter;
      coneEnt.orientation = new Cesium.ConstantProperty(quat);
      coneEnt.cylinder.length       = coneLen;
      coneEnt.cylinder.bottomRadius = coneRad;
    }
  }
}

// Time-bounded CPA: returns { t: seconds, d: meters }
function cpa(a, b) {
  // positions in meter
  const pa = Cesium.Cartesian3.fromDegrees(a.lon, a.lat, a.alt_baro * 0.3048); // convert alt to meter
  const pb = Cesium.Cartesian3.fromDegrees(b.lon, b.lat, b.alt_baro * 0.3048); // convert alt to meter
  // velocities in m/sec
  const va = getVelocityMeterSec(a);
  const vb = getVelocityMeterSec(b);

  const r = Cesium.Cartesian3.subtract(pb, pa, new Cesium.Cartesian3());
  const v = Cesium.Cartesian3.subtract(vb, va, new Cesium.Cartesian3());
  const rv = Cesium.Cartesian3.dot(r, v);

  const dh = Math.abs(Cesium.Math.negativePiToPi(
    Cesium.Math.toRadians(a.track - b.track)
  ));
  if (dh > Cesium.Math.toRadians(135)) {
    return { t: null, d: null, diverging: true };
  }

  const vSquare = Cesium.Cartesian3.dot(v, v);
  let tCpa = -rv / vSquare;

  // Diverging or outside horizon
  if (tCpa < 0) { // TODO: tCpa < 0 || tCpa > params.horizonSec
    return { t: null, d: null, diverging: true };
  }

  // Distance at CPA
  const dpFuture = Cesium.Cartesian3.add(
    r,
    Cesium.Cartesian3.multiplyByScalar(v, tCpa, new Cesium.Cartesian3()),
    new Cesium.Cartesian3()
  );

  const dMin = Cesium.Cartesian3.magnitude(dpFuture);
  return { t: tCpa, d: dMin, diverging: false };
}

/**
 * Computes a probabilistic risk score (0–1) based on distance and time to CPA
 * Uses a 2D Gaussian-like model: higher score = higher risk
 * 
 * @param {number} d - Distance at CPA (meters)
 * @param {number} t - Time to CPA (seconds)
 * @param {number} sigmaD - Spread factor for distance (controls distance sensitivity)
 * @param {number} sigmaT - Spread factor for time (controls time sensitivity)
 * @returns {number} riskScore - Value between 0 (safe) and 1 (high risk)
 */
function computeThreatScore(d, t) {
  const sd = d / params.gaussianParams.sigmaD;
  const st = t / params.gaussianParams.sigmaT;
  return Math.exp(-(sd * sd + st * st)); // 2D Gaussian decay
}

/**
 * Categorize risk score into bands for display purposes
 * @param {number} score - Threat score from 0 to 1
 * @returns {string|null} "red", "orange", "yellow", or null
 */
function classifyRisk(score) {
  if (score > 0.8) return "red";
  if (score > 0.5) return "orange";
  if (score > 0.2) return "yellow";
  return null;
}

/**
 * Functions that implement spatial hashing to reduce time complexity for the main logic
 */
const CELL_NM  = 20;                // cell ≈ 20 NM wide (tunable)
const CELL_LAT = CELL_NM / 60;      // deg ≈ NM/60
function cellKey(lat, lon) {
  return ((lat / CELL_LAT) | 0) + ',' + ((lon / CELL_LAT) | 0);
}

function buildGrid(list) {
  const grid = new Map();
  for (const ac of list) {
    const key = cellKey(ac.lat, ac.lon);
    (grid.get(key) || grid.set(key,[]).get(key)).push(ac);
  }
  return grid;
}

function candidatePairs(grid) {
  const pairs = [];
  for (const list of grid.values()) {
    const n = list.length;
    for (let i = 0; i < n; i++) {
      for (let j = i + 1; j < n; j++) pairs.push([list[i],list[j]]);
    }
  }
  return pairs;
}

// ============ MAIN DETECTION LOOP ============
function detectCollisions() {
  const alerts = [];
  const grid = buildGrid(aircraftStates);

  for (const [A, B] of candidatePairs(grid)) {
    // Skip if either aircraft's type is not in selectedTypes
    const typeA = getAircraftCategory(A.icaoType);
    const typeB = getAircraftCategory(B.icaoType);
    if (!selectedTypes.has(typeA) || !selectedTypes.has(typeB)) continue;

    if (getVertSepFt(A, B) > params.maxVertSepFt) continue;
    const { t, d, diverging } = cpa(A, B);
    if (diverging) continue;

    const score = computeThreatScore(d, t);
    const level = classifyRisk(score);
    
    if (level) {
      alerts.push({ A, B, t, d, score, level });
    }
  }

  // Remove old conflict lines
  const toRemove = [];
  for (const ent of viewer.entities.values) {
    if (ent.id && ent.id.startsWith('conflict_')) {
      toRemove.push(ent);
    }
  }
  toRemove.forEach(e => viewer.entities.remove(e));

  // Sort by severity (highest score first)
  alerts.sort((a, b) => b.score - a.score);

  // Draw new alerts
  alerts.forEach(({ A, B, t, d, score, level }, idx) => {
    const posA   = Cesium.Cartesian3.fromDegrees(A.lon, A.lat, A.alt_baro * 0.3048);
    const posB   = Cesium.Cartesian3.fromDegrees(B.lon, B.lat, B.alt_baro * 0.3048);
    const color = Cesium.Color.fromHsl((1 - score) * 0.33, 1.0, 0.5);
    const idBase = `conflict_${idx}`;

    viewer.entities.add({
      id: `${idBase}_line`,
      polyline: {
        positions: [posA, posB],
        width: 2,
        material: color
      }
    });

    const mid = Cesium.Cartesian3.midpoint(posA, posB, new Cesium.Cartesian3());
    viewer.entities.add({
      id: `${idBase}_label`,
      position: mid,
      label: {
        text: `${(score * 100).toFixed(1)}% risk`,
        fillColor: color,
        font: "14px sans-serif",
        verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
        pixelOffset: new Cesium.Cartesian2(0, -10)
      }
    });
  });

  // Update conflict summary panel
  updateCollisionBox(alerts);
}

// ============ Main Loop ============
setInterval(() => {
  updateAircraftPositions();
  //write_to_csv();
  if (showAircrafts) {
    //heuristicDetectSpoof();
    updateEntities();
  } else {
    for (const ent of aircraftEntities.values()) {
      ent.show = false;
    }
  }
  //getAnomalyScores();
  heuristicDetectSpoof();
  detectCollisions();
  //heuristicDetectSpoof();
  viewer.scene.requestRender();
}, 2000);

// ============ Heuristic Detection & Isolation Forest ============
function heuristicDetectSpoof() {
  for (const ac of aircraftStates) {
    const issues = [];

    // unrealistic vertical rate (ft/min)
    if (Math.abs(ac.baro_rate) > 10000) {
      issues.push(`invalid speed for ${ac.baro_rate}`);


    }

    if (issues.length > 0) {
      const ent = aircraftEntities.get(ac.hex);
      if (ent) {
        ent.model.color = Cesium.Color.RED.withAlpha(0.7);
        ent.label.text = ac.flight + " ⚠️";
      }
      console.warn('⚠️ Spoof candidate BOGEY BOGEY: ${ac.flight} - ${issues.join(", ")}');
    }
  }
}

// isolation forest algorithm
function extractFeatures(ac) {
  const deltaTrack = Math.abs(ac.track - (ac.prevTrack || ac.track));
  const deltaPosNM = ac.prevLat && ac.prevLon ? getHorizDistanceNM(ac, {lat: ac.prevLat, lon: ac.prevLon}) : 0;

  const typeMap = {"Large Jet": 0, "Small Jet":1, "Light Aircraft":2, "Rotary Wing":3, "Military":4};
  const typeCode = Object.entries(icao_lookup).find(([cat, codes]) => codes.includes(ac.icaoType))?.[0];

  const icao_type_num = typeMap[typeCode] ?? -1;

  ac.prevLat = ac.lat;
  ac.prevLon = ac.lon;
  ac.prevTrack = ac.track;

  return [
    ac.gs,
    ac.baro_rate,
    ac.track,
    icao_type_num,
    deltaTrack,
    deltaPosNM,
    ac.alt_baro
  ];
}

function sendTrainingSnapshot() {
  const features = aircraftStates.map(ac => extractFeatures(ac));
  fetch("http://localhost:5000/api/train", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ features })
  })
  .then(r => r.json())
  .then(msg => console.log("Training snapshot sent:", msg))
  .catch(err => console.error("Training upload failed:", err));
}

function getAnomalyScores() {
  const featureVectors = aircraftStates.map(ac => extractFeatures(ac));

  fetch("http://localhost:5000/api/anomaly", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({features: featureVectors})
  })
  .then(res => res.json())
  .then(({ labels, scores }) => {
    labels.forEach((label, i) => {
      const ac = aircraftStates[i];
      const ent = aircraftEntities.get(ac.hex);
      if (label === -1 && ent) {
        ent.model.color = Cesium.Color.RED.withAlpha(0.6);
        ent.label.text = ac.flight + " ⚠️ MACHINE DETECT"
      }
    });
  })
  .catch(err => console.error("Failure to fetch anomaly scores", err));
}

/**
 * Test whether two infinite, one-sided cones
 * (defined by each plane's velocity direction and half-angle)
 * intersect in direction.
 *
 * We trigger a warning if the angular separation between
 * dA and ±dB is ≤ 2·halfAngle.
 */
function infiniteConesIntersect(A, B) {
  // 1. Axis directions (unit velocity vectors)
  const dA = Cesium.Cartesian3.normalize(
    getVelocityMeterSec(A),
    new Cesium.Cartesian3()
  );
  const dB = Cesium.Cartesian3.normalize(
    getVelocityMeterSec(B),
    new Cesium.Cartesian3()
  );

  // 2. Dot-product between axes
  const dotAB = Cesium.Cartesian3.dot(dA, dB);

  // 3. Compute cos of the sum of half-angles (for identical half-angles)
  const halfAngleRad = Cesium.Math.toRadians(params.coneHalfAngleDeg);
  const cosSum = Math.cos(2 * halfAngleRad);

  // 4. If you want to catch opposite headings as well, use absolute value:
  return Math.abs(dotAB) >= cosSum;
}