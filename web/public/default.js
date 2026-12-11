Cesium.Ion.defaultAccessToken = window.CESIUM_ION_TOKEN;

const viewer = new Cesium.Viewer("cesiumContainer", {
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

function isConverging(a, b) {
    // Get relative position vector
    const dx = b.lon - a.lon;
    const dy = b.lat - a.lat;

    // Heading in radians
    const ha = Cesium.Math.toRadians(a.heading);
    const hb = Cesium.Math.toRadians(b.heading);

    // Unit velocity vectors
    const va = [Math.cos(ha), Math.sin(ha)];
    const vb = [Math.cos(hb), Math.sin(hb)];

    // Relative velocity vector
    const vr = [vb[0] - va[0], vb[1] - va[1]];
    const dp = dx * vr[0] + dy * vr[1]; // dot product

    return dp < 0; // converging if negative
}

function initAircrafts() {
    const baseLat = 41.8781;
    const baseLon = -87.6298;
    for (let i = 0; i < 5; i++) {
        aircraftStates.push({
            icao: `ICAO${i}`,
            callsign: `FLT${100 + i}`,
            lat: baseLat + (Math.random() - 0.5) * 0.02,
            lon: baseLon + (Math.random() - 0.5) * 0.02,
            alt: 10000 + Math.random() * 2000,
            heading: Math.random() * 360,
            speed: 220 + Math.random() * 80, // knots
            vertSpeed: (Math.random() - 0.5) * 1000, // ft/min
            lastUpdate: Date.now()
        });
    }
}
initAircrafts();

setInterval(() => {
    updateAircraftPositions();
    updateEntities();
    predictAndDisplayCollisions();
}, 2000);

function updateAircraftPositions() {
    const now = Date.now();
    for (const ac of aircraftStates) {
        const dt = (now - ac.lastUpdate) / 1000; // seconds
        const distNM = (ac.speed / 3600) * dt;
        const headingRad = Cesium.Math.toRadians(ac.heading);
        const deltaLat = distNM * Math.cos(headingRad) / 60;
        const deltaLon = distNM * Math.sin(headingRad) / (60 * Math.cos(Cesium.Math.toRadians(ac.lat)));
        ac.lat += deltaLat;
        ac.lon += deltaLon;
        ac.alt += (ac.vertSpeed / 60) * dt; // ft/min to ft/sec
        ac.lastUpdate = now;
    }
}

function updateEntities() {
    for (const ac of aircraftStates) {
        const pos = Cesium.Cartesian3.fromDegrees(ac.lon, ac.lat, ac.alt);
        const future = predictFuturePosition(ac);
        const color = Cesium.Color.LIME;
        if (!aircraftEntities.has(ac.icao)) {
            const ent = viewer.entities.add({
                id: ac.icao,
                name: ac.callsign,
                position: pos,
                point: { pixelSize: 10, color },
                label: {
                    text: ac.callsign,
                    font: "14px sans-serif",
                    fillColor: Cesium.Color.WHITE,
                    style: Cesium.LabelStyle.FILL_AND_OUTLINE,
                    outlineWidth: 2,
                    verticalOrigin: Cesium.VerticalOrigin.TOP
                },
                polyline: {
                    positions: [pos, future],
                    width: 2,
                    material: color
                }
            });
            aircraftEntities.set(ac.icao, ent);
        } else {
            const ent = aircraftEntities.get(ac.icao);
            ent.position = pos;
            ent.polyline.positions = [pos, future];
        }
    }
}

function predictFuturePosition(ac, secs = 60) {
    const distNM = (ac.speed / 3600) * secs;
    const headingRad = Cesium.Math.toRadians(ac.heading);
    const deltaLat = distNM * Math.cos(headingRad) / 60;
    const deltaLon = distNM * Math.sin(headingRad) / (60 * Math.cos(Cesium.Math.toRadians(ac.lat)));
    const futureLat = ac.lat + deltaLat;
    const futureLon = ac.lon + deltaLon;
    const futureAlt = ac.alt + (ac.vertSpeed / 60) * secs;

    return Cesium.Cartesian3.fromDegrees(futureLon, futureLat, futureAlt);
}

function computeDistance3D(a, b) {
    const horizNM = computeDistanceNM(a, b);
    const vertDiff = Math.abs(a.alt - b.alt);
    return Math.sqrt(horizNM**2 + (vertDiff / 6076.12)**2); // convert ft to NM
}

function computeDistanceNM(a, b) {
    const R = 3440;
    const dLat = Cesium.Math.toRadians(b.lat - a.lat);
    const dLon = Cesium.Math.toRadians(b.lon - a.lon);
    const a1 = Math.sin(dLat / 2)**2 +
        Math.cos(Cesium.Math.toRadians(a.lat)) *
        Math.cos(Cesium.Math.toRadians(b.lat)) *
        Math.sin(dLon / 2)**2;
    return R * 2 * Math.atan2(Math.sqrt(a1), Math.sqrt(1 - a1));
}

function predictAndDisplayCollisions() {
    const alerts = [];
    for (let i = 0; i < aircraftStates.length; i++) {
        for (let j = i + 1; j < aircraftStates.length; j++) {
            const a = aircraftStates[i];
            const b = aircraftStates[j];

            const futureA = predictFuturePosition(a, 60);
            const futureB = predictFuturePosition(b, 60);
            const distNow = computeDistance3D(a, b);
            const distFuture = computeDistance3D({ ...a }, { ...b });

            if (distNow < 5 || distFuture < 3) {
                alerts.push(`${a.callsign} ⇄ ${b.callsign} <br/>⚠️ Est. min sep: ${distFuture.toFixed(2)} NM`);
            }
        }
    }
    document.getElementById("collisionBox").innerHTML = alerts.length
        ? `<h3>⚠️ Predicted Conflicts</h3><ul>${alerts.map(a => `<li>${a}</li>`).join('')}</ul>`
        : `<h3>✅ No Conflicts</h3>`;
}
