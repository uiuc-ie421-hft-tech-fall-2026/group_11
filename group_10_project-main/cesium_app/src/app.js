/*─────────────────────────────────────────────────────────────
 *  Cesium Dump-1090 live viewer  –  FIXED cone flickering and plane display
 *────────────────────────────────────────────────────────────*/

import * as Cesium from "cesium";
import "cesium/Build/Cesium/Widgets/widgets.css";
import { attachDump1090Socket } from "./services/ws.js";

Cesium.buildModuleUrl.setBaseUrl("https://unpkg.com/cesium/Build/Cesium/");
Cesium.Ion.defaultAccessToken = import.meta.env.VITE_API_KEY;

/* helper: safe→number */
const num = (v, fallback = 0) => {
  const n = Number(v);
  return Number.isFinite(n) ? n : fallback;
};

/*────────────────────────  SINGLE MODEL FOR ALL PLANES  ───────────────────────*/
const PLANE_MODEL_ID = 3387697;
const getModelUri = () => Cesium.IonResource.fromAssetId(PLANE_MODEL_ID);

/*────────────────────────  Cesium bootstrap  ───────────────────*/
const terrain = await (typeof Cesium.createWorldTerrain === "function"
  ? Cesium.createWorldTerrain()
  : Cesium.CesiumTerrainProvider.fromIonAssetId(1));

const viewer = new Cesium.Viewer("cesiumContainer", {
  terrainProvider: terrain,
  baseLayerPicker: false,
  timeline: false,
  animation: false,
  shouldAnimate: true,
  requestRenderMode: true,
  maximumRenderTimeChange: Infinity,
});

// Enable performance optimizations
viewer.scene.globe.enableLighting = false;
viewer.scene.fog.enabled = false;

/* HTML hooks that already exist in your page */
const statsContent = document.getElementById("stats-content");
const statsDetails = document.getElementById("stats-details");
const planeSelector = document.getElementById("plane-selector");
const defocusBtn = document.getElementById("defocus-btn");
const toggleBox = document.getElementById("uncertaintyToggle");

let uncertaintyEnabled = toggleBox?.checked ?? true;
let focusedEntity = null;

/*────────────────────────  AIRCRAFT STATE MANAGEMENT  ───────────────────*/
class AircraftManager {
  constructor() {
    this.aircraft = new Map();
    this.TIMEOUT_SECONDS = 30;
    this.FADE_SECONDS = 10;
    this.cleanupInterval = null;
    this.startCleanupTimer();
  }

  startCleanupTimer() {
    this.cleanupInterval = setInterval(() => {
      this.cleanupStaleAircraft();
    }, 5000);
  }

  updateAircraft(hex, data) {
    let aircraft = this.aircraft.get(hex);

    if (!aircraft) {
      aircraft = new AircraftState(hex);
      this.aircraft.set(hex, aircraft);
    }

    return aircraft.update(data);
  }

  getAircraft(hex) {
    return this.aircraft.get(hex);
  }

  removeAircraft(hex) {
    const aircraft = this.aircraft.get(hex);
    if (aircraft) {
      aircraft.destroy();
      this.aircraft.delete(hex);

      if (planeSelector) {
        const option = planeSelector.querySelector(`option[value="${hex}"]`);
        if (option) option.remove();
      }

      if (focusedEntity && focusedEntity.id === hex) {
        clearFocus();
      }
    }
  }

  cleanupStaleAircraft() {
    const now = Cesium.JulianDate.now();
    const toRemove = [];

    this.aircraft.forEach((aircraft, hex) => {
      const secondsSinceUpdate = Cesium.JulianDate.secondsDifference(
        now,
        aircraft.lastUpdateTime
      );

      if (secondsSinceUpdate > this.TIMEOUT_SECONDS) {
        toRemove.push(hex);
      } else if (secondsSinceUpdate > this.FADE_SECONDS) {
        aircraft.setFading(true);
      } else {
        aircraft.setFading(false);
      }
    });

    toRemove.forEach((hex) => this.removeAircraft(hex));

    if (toRemove.length > 0) {
      console.log(`🧹 Cleaned up ${toRemove.length} stale aircraft`);
      viewer.scene.requestRender();
    }
  }

  getAllAircraft() {
    return Array.from(this.aircraft.values());
  }

  destroy() {
    if (this.cleanupInterval) {
      clearInterval(this.cleanupInterval);
    }
    this.aircraft.forEach((aircraft) => aircraft.destroy());
    this.aircraft.clear();
  }
}

class AircraftState {
  constructor(hex) {
    this.hex = hex;
    this.lastUpdateTime = Cesium.JulianDate.now();
    this.lastSampleTime = null;
    this.lastUncertaintyUpdate = null;
    this.isCreated = false;
    this.isFading = false;

    // Cesium entities
    this.entity = null;
    this.ellipsoidEntity = null;
    this.coneEntity = null;

    // Properties - STABLE REFERENCES
    this.positionProperty = null;
    this.orientationProperty = null;
    this.ellipsoidRadiiProperty = null;
    this.coneRadiusProperty = null;

    this.MAX_SAMPLES = 300;
  }

  async create() {
    if (this.isCreated) return;

    console.log(`Creating aircraft ${this.hex}...`);

    try {
      // Create STABLE position property
      this.positionProperty = new Cesium.SampledPositionProperty();
      this.positionProperty.setInterpolationOptions({
        interpolationDegree: 1,
        interpolationAlgorithm: Cesium.LinearApproximation,
      });

      // Create STABLE orientation property
      this.orientationProperty = new Cesium.VelocityOrientationProperty(
        this.positionProperty
      );

      const modelUri = await getModelUri();

      // Main aircraft entity
      this.entity = viewer.entities.add({
        id: this.hex,
        position: this.positionProperty,
        orientation: this.orientationProperty,
        model: {
          uri: modelUri,
          scale: 3.0,
          minimumPixelSize: 48,
          maximumScale: 500,
          heightReference: Cesium.HeightReference.NONE,
          show: true,
        },
        label: {
          text: this.hex,
          font: "16px monospace",
          style: Cesium.LabelStyle.FILL_AND_OUTLINE,
          fillColor: Cesium.Color.YELLOW,
          outlineColor: Cesium.Color.BLACK,
          outlineWidth: 2,
          verticalOrigin: Cesium.VerticalOrigin.BOTTOM,
          pixelOffset: new Cesium.Cartesian2(0, -50),
          disableDepthTestDistance: Number.POSITIVE_INFINITY,
          show: true,
        },
        path: {
          material: Cesium.Color.CYAN,
          width: 3,
          trailTime: 120,
          leadTime: 0,
          resolution: 1,
          show: true,
        },
      });

      // STABLE uncertainty properties
      this.ellipsoidRadiiProperty = new Cesium.ConstantProperty(
        new Cesium.Cartesian3(150, 150, 150)
      );
      this.coneRadiusProperty = new Cesium.ConstantProperty(50);

      // Ellipsoid uncertainty
      this.ellipsoidEntity = viewer.entities.add({
        id: `${this.hex}-ellipsoid`,
        position: this.positionProperty, // Same reference
        ellipsoid: {
          radii: this.ellipsoidRadiiProperty,
          material: Cesium.Color.RED.withAlpha(0.25),
          outline: true,
          outlineColor: Cesium.Color.RED,
          show: uncertaintyEnabled,
        },
      });

      // Cone uncertainty - FIXED orientation
      this.coneEntity = viewer.entities.add({
        id: `${this.hex}-cone`,
        position: this.positionProperty, // Same reference
        orientation: this.orientationProperty, // Same reference
        cylinder: {
          topRadius: 0,
          bottomRadius: this.coneRadiusProperty,
          length: 400,
          material: Cesium.Color.YELLOW.withAlpha(0.3),
          outline: true,
          outlineColor: Cesium.Color.YELLOW,
          show: uncertaintyEnabled,
        },
        orientation: new Cesium.CallbackProperty(() => {
          try {
            const data = planeData[key];
            const currentRec = data?.currentRecord || rec;

            if (!currentRec.track) return Cesium.Quaternion.IDENTITY;

            const heading = Cesium.Math.toRadians(currentRec.track);
            return Cesium.Transforms.headingPitchRollQuaternion(
              Cesium.Cartesian3.ZERO,
              new Cesium.HeadingPitchRoll(heading, Math.PI / 2, 0)
            );
          } catch (e) {
            return Cesium.Quaternion.IDENTITY;
          }
        }, false),
      });

      // Add to dropdown
      if (planeSelector) {
        const opt = document.createElement("option");
        opt.value = this.hex;
        opt.textContent = this.hex;
        planeSelector.appendChild(opt);
      }

      this.isCreated = true;
      console.log(`✈️  Successfully created aircraft ${this.hex}`);
    } catch (error) {
      console.error(`Failed to create aircraft ${this.hex}:`, error);
    }
  }

  update(data) {
    this.lastUpdateTime = Cesium.JulianDate.now();

    // Extract position data
    const lat = num(data.lat ?? data.dlat, NaN);
    const lon = num(data.lon ?? data.dlon, NaN);

    if (!Number.isFinite(lat) || !Number.isFinite(lon)) {
      return false;
    }

    // Throttle position updates to reduce flickering
    if (
      this.lastSampleTime &&
      Cesium.JulianDate.secondsDifference(
        this.lastUpdateTime,
        this.lastSampleTime
      ) < 1.0
    ) {
      return false;
    }
    this.lastSampleTime = this.lastUpdateTime;

    // Create if needed
    if (!this.isCreated) {
      this.create();
    }

    // Update position ONLY if created
    if (this.positionProperty) {
      const altFeet = num(data.alt_geom ?? data.alt_baro, 0);
      const altMetres = Math.max(0, altFeet * 0.3048);

      this.positionProperty.addSample(
        this.lastUpdateTime,
        Cesium.Cartesian3.fromDegrees(lon, lat, altMetres)
      );

      // Trim old samples
      if (this.positionProperty._times?.length > this.MAX_SAMPLES) {
        const excess = this.positionProperty._times.length - this.MAX_SAMPLES;
        this.positionProperty._times.splice(0, excess);
        this.positionProperty._values.splice(0, excess);
      }
    }

    // Update uncertainty LESS frequently to prevent flickering
    if (
      !this.lastUncertaintyUpdate ||
      Cesium.JulianDate.secondsDifference(
        this.lastUpdateTime,
        this.lastUncertaintyUpdate
      ) >= 3.0
    ) {
      this.updateUncertainty(data);
      this.lastUncertaintyUpdate = this.lastUpdateTime;
    }

    return true;
  }

  updateUncertainty(data) {
    if (
      !this.isCreated ||
      !this.coneRadiusProperty ||
      !this.ellipsoidRadiiProperty
    )
      return;

    const hErr = Math.max(25, num(data.ELU ?? data.elu_3, 100));
    const vErr = Math.max(50, Math.abs(num(data.geom_rate, 0)) * 2 || 100);

    // Update the CONSTANT properties instead of creating new ones
    this.coneRadiusProperty._value = hErr;
    this.ellipsoidRadiiProperty._value = new Cesium.Cartesian3(
      hErr,
      hErr,
      vErr
    );
  }

  setFading(shouldFade) {
    if (this.isFading === shouldFade || !this.isCreated || !this.entity) return;

    this.isFading = shouldFade;
    const alpha = shouldFade ? 0.5 : 1.0;

    try {
      if (this.entity.model) {
        this.entity.model.color = Cesium.Color.WHITE.withAlpha(alpha);
      }
      if (this.entity.label) {
        this.entity.label.fillColor = Cesium.Color.YELLOW.withAlpha(alpha);
      }
      if (this.entity.path) {
        this.entity.path.material = Cesium.Color.CYAN.withAlpha(alpha);
      }
    } catch (error) {
      console.error(`Error setting fade for ${this.hex}:`, error);
    }
  }

  destroy() {
    console.log(`Destroying aircraft ${this.hex}`);

    try {
      if (this.entity) {
        viewer.entities.remove(this.entity);
        this.entity = null;
      }
      if (this.ellipsoidEntity) {
        viewer.entities.remove(this.ellipsoidEntity);
        this.ellipsoidEntity = null;
      }
      if (this.coneEntity) {
        viewer.entities.remove(this.coneEntity);
        this.coneEntity = null;
      }
    } catch (error) {
      console.error(`Error destroying aircraft ${this.hex}:`, error);
    }

    this.positionProperty = null;
    this.orientationProperty = null;
    this.ellipsoidRadiiProperty = null;
    this.coneRadiusProperty = null;
    this.isCreated = false;
  }
}

// Initialize aircraft manager
const aircraftManager = new AircraftManager();

/*────────────────────────  socket pump  ────────────────────────*/
attachDump1090Socket({
  onConnect: () => console.log("✅ WS connected"),
  onError: (e) => console.error("WS error", e),
  onAircraft: handleRecord,
});

function handleRecord(rec) {
  const hex = rec.hex?.toUpperCase();
  if (!hex) return;

  const success = aircraftManager.updateAircraft(hex, rec);
  if (success) {
    viewer.scene.requestRender();
  }
}

/*────────────────────────  interaction  ────────────────────────*/
viewer.screenSpaceEventHandler.setInputAction(({ position }) => {
  const picked = viewer.scene.pick(position);
  if (picked?.id) {
    const entityId = picked.id.id || picked.id;
    const aircraft = aircraftManager.getAircraft(entityId);
    if (aircraft && aircraft.entity) {
      focus(aircraft.entity);
    }
  }
}, Cesium.ScreenSpaceEventType.LEFT_CLICK);

planeSelector?.addEventListener("change", (e) => {
  const selectedHex = e.target.value;

  if (selectedHex && selectedHex !== "") {
    const aircraft = aircraftManager.getAircraft(selectedHex);
    if (aircraft && aircraft.entity) {
      focus(aircraft.entity);
    }
  }
});

defocusBtn?.addEventListener("click", clearFocus);

function focus(entity) {
  if (!entity) return;

  focusedEntity = entity;
  viewer.trackedEntity = entity;

  if (planeSelector && planeSelector.value !== entity.id) {
    planeSelector.value = entity.id;
  }

  if (statsDetails) {
    statsDetails.style.display = "block";
  }

  viewer.flyTo(entity, {
    duration: 2.0,
    offset: new Cesium.HeadingPitchRange(0, Cesium.Math.toRadians(-45), 5000),
  });
}

function clearFocus() {
  focusedEntity = null;
  viewer.trackedEntity = undefined;

  if (statsDetails) statsDetails.style.display = "none";
  if (planeSelector) planeSelector.value = "";
}

/* stats panel refresh */
let lastStatsUpdate = 0;
const STATS_UPDATE_INTERVAL = 500; // Slower updates

viewer.clock.onTick.addEventListener(() => {
  if (!focusedEntity) return;

  const now = Date.now();
  if (now - lastStatsUpdate < STATS_UPDATE_INTERVAL) return;
  lastStatsUpdate = now;

  try {
    const p = focusedEntity.position.getValue(viewer.clock.currentTime);
    if (!p) return;
    const c = Cesium.Cartographic.fromCartesian(p);

    if (statsContent) {
      statsContent.innerHTML = `
        <p><strong>ID:</strong> ${focusedEntity.id}</p>
        <p><strong>Latitude:</strong>  ${Cesium.Math.toDegrees(
          c.latitude
        ).toFixed(4)}</p>
        <p><strong>Longitude:</strong> ${Cesium.Math.toDegrees(
          c.longitude
        ).toFixed(4)}</p>
        <p><strong>Altitude:</strong>  ${c.height.toFixed(1)}&nbsp;m</p>
      `;
    }
  } catch (error) {
    // Silently handle errors
  }
});

/* uncertainty master toggle */
toggleBox?.addEventListener("change", (e) => {
  uncertaintyEnabled = e.target.checked;

  aircraftManager.getAllAircraft().forEach((aircraft) => {
    if (aircraft.ellipsoidEntity && aircraft.coneEntity) {
      aircraft.ellipsoidEntity.ellipsoid.show = uncertaintyEnabled;
      aircraft.coneEntity.cylinder.show = uncertaintyEnabled;
    }
  });
  viewer.scene.requestRender();
});

/* cleanup on page unload */
window.addEventListener("beforeunload", () => {
  aircraftManager.destroy();
});

/* zoom out to show all aircraft initially */
setTimeout(() => {
  const allAircraft = aircraftManager.getAllAircraft();
  if (allAircraft.length > 0) {
    const entities = allAircraft.map((a) => a.entity).filter((e) => e);
    if (entities.length > 0) {
      viewer.flyTo(entities);
    }
  }
}, 3000);

// Debug: Log aircraft count every 10 seconds
setInterval(() => {
  const count = aircraftManager.getAllAircraft().length;
  console.log(`📊 Active aircraft: ${count}`);
}, 10000);
