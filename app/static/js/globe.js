"use strict";

/* The 3D Earth (CesiumJS): Nepal outline, risk markers, observed events and a detail panel.
   Every marker comes from /api/disasters/map; nothing is drawn that the server did not send. */
const Globe = (() => {
  const RANK = ["Low", "Moderate", "High", "Critical"];
  const HAZARD_NAMES = {
    flood: "Flood", landslide: "Landslide", earthquake: "Earthquake history", drought: "Drought",
    cyclone: "Severe weather", heatwave: "Heatwave", wildfire: "Forest fire",
  };
  const ESRI = "https://services.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}";
  const TERRAIN = "https://elevation3d.arcgis.com/arcgis/rest/services/WorldElevation3D/Terrain3D/ImageServer";
  const NEPAL_VIEW = { lon: 84.1, lat: 25.15, height: 560000, pitch: -58 };
  // Named even from far out; the rest appear when zoomed in, so labels do not pile up.
  const MAJOR = ["Kathmandu", "Pokhara", "Biratnagar", "Nepalgunj", "Dhangadhi", "Mustang (Jomsom)",
    "Delhi", "Dhaka", "Beijing", "Tokyo", "London", "New York", "Nairobi", "Sydney"];
  const $id = (id) => document.getElementById(id);
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  let widget = null;
  let data = null;
  let selected = null;
  let handlers = {};
  let markers = [];
  let selectedEntity = null;
  let planShapes = [];
  let spinning = null;

  const color = (css, alpha = 1) => Cesium.Color.fromCssColorString(css).withAlpha(alpha);
  const degrees = (lon, lat, height = 0) => Cesium.Cartesian3.fromDegrees(lon, lat, height);
  const onGround = () => Cesium.HeightReference.CLAMP_TO_GROUND;

  function message(text) {
    $id("globe-message").textContent = text || "";
    $id("globe-message").hidden = !text;
  }

  function init(callbacks) {
    handlers = callbacks;
    if (!window.Cesium) return message("The 3D library could not be loaded. Check the internet connection.");
    try {
      const imagery = new Cesium.ImageryLayer(new Cesium.UrlTemplateImageryProvider({
        url: ESRI, maximumLevel: 18, credit: "Imagery: Esri, Maxar, Earthstar Geographics",
      }));
      widget = new Cesium.CesiumWidget("globe", {
        baseLayer: imagery,
        requestRenderMode: true,  // redraw only when the view or the data changes
        maximumRenderTimeChange: Infinity,
        msaaSamples: 1,
        orderIndependentTranslucency: false,
      });
    } catch (error) {
      console.error(error);
      return message("3D view unavailable: this browser could not start WebGL. The rest of the dashboard works.");
    }
    const scene = widget.scene;
    scene.globe.enableLighting = false;
    scene.globe.maximumScreenSpaceError = 2.5;  // slightly coarser tiles, far fewer of them
    scene.globe.tileCacheSize = 300;
    scene.sun.show = false;
    scene.moon.show = false;
    scene.fog.enabled = true;
    scene.globe.baseColor = color("#0a0a0a");
    scene.verticalExaggeration = 1.8;  // makes the Himalaya readable from a distance
    scene.screenSpaceCameraController.minimumZoomDistance = 1500;
    scene.screenSpaceCameraController.maximumZoomDistance = 30000000;
    widget.camera.setView({ destination: degrees(40, 18, 21000000) });

    Cesium.ArcGISTiledElevationTerrainProvider.fromUrl(TERRAIN)
      .then((terrain) => { widget.terrainProvider = terrain; })
      .catch(() => { /* flat globe if the elevation service is unreachable */ });

    const input = new Cesium.ScreenSpaceEventHandler(scene.canvas);
    input.setInputAction(onClick, Cesium.ScreenSpaceEventType.LEFT_CLICK);
    // Picking redraws part of the scene, so look under the pointer only once it rests, never while dragging.
    let hover;
    let pressed = false;
    scene.canvas.addEventListener("pointerdown", () => { pressed = true; });
    window.addEventListener("pointerup", () => { pressed = false; });
    scene.canvas.addEventListener("pointermove", (event) => {
      clearTimeout(hover);
      if (pressed) return;
      const at = new Cesium.Cartesian2(event.offsetX, event.offsetY);
      hover = setTimeout(() => { scene.canvas.style.cursor = scene.pick(at)?.id?.detail ? "pointer" : "grab"; }, 90);
    }, { passive: true });
    for (const type of ["pointerdown", "wheel"]) scene.canvas.addEventListener(type, stopSpin, { passive: true });

    widget.camera.percentageChanged = 0.1;
    const nearness = () => $id("globe-shell").classList.toggle("far", widget.camera.positionCartographic.height > 1500000);
    widget.camera.changed.addEventListener(nearness);
    widget.camera.moveEnd.addEventListener(nearness);
    nearness();
    bindControls();
    loadBoundaries();
    message("");
    intro();
  }

  /* Start with the whole planet, turn gently, then descend into Nepal. */
  function intro() {
    if (calm) return view("nepal", 0);
    let turned = 0;
    spinning = () => {
      widget.camera.rotate(Cesium.Cartesian3.UNIT_Z, -0.006);
      if (++turned > 110) { stopSpin(); view("nepal", 4); }
    };
    widget.clock.onTick.addEventListener(spinning);
  }

  function stopSpin() {
    if (spinning) widget.clock.onTick.removeEventListener(spinning);
    spinning = null;
  }

  function view(name, seconds = 2) {
    if (!widget) return;
    stopSpin();
    const fly = (lon, lat, height, pitch) => {
      const where = { destination: degrees(lon, lat, height),
        orientation: { heading: 0, pitch: Cesium.Math.toRadians(pitch), roll: 0 } };
      if (calm || seconds === 0) widget.camera.setView(where);
      else widget.camera.flyTo({ ...where, duration: seconds });
    };
    if (name === "world") fly(84, 26, 17000000, -90);
    else if (name === "nepal") {
      // A narrow (phone) view needs more height to fit the whole country.
      const narrow = Math.max(1, 1.6 / Math.max(0.5, widget.canvas.clientWidth / Math.max(1, widget.canvas.clientHeight)));
      fly(NEPAL_VIEW.lon, 28.4 - (28.4 - NEPAL_VIEW.lat) * narrow, NEPAL_VIEW.height * narrow, NEPAL_VIEW.pitch);
    } else if (name === "selected" && selected) {
      fly(selected.longitude, selected.latitude - 0.42, 42000, -42);
    }
  }

  async function loadBoundaries() {
    try {
      const shapes = await api("/api/locations/boundaries");
      const outlines = (collection, style) => {
        for (const feature of collection.features) {
          const { type, coordinates } = feature.geometry;
          for (const polygon of type === "Polygon" ? [coordinates] : coordinates) {
            const positions = Cesium.Cartesian3.fromDegreesArray(polygon[0].flat());
            widget.entities.add({ polyline: { positions, clampToGround: true, ...style() } });
          }
        }
      };
      outlines(shapes.provinces, () => ({ width: 1.2, material: color("#f5e7bd", 0.5) }));
      outlines(shapes.country, () => ({
        width: 9, material: new Cesium.PolylineGlowMaterialProperty({ color: color("#d4af37"), glowPower: 0.28 }),
      }));
    } catch (error) { handlers.error?.(`Nepal outline unavailable: ${error.message}`); }
  }

  /* ---------- markers ---------- */
  function filters() {
    const layer = (name) => document.querySelector(`.layer[value="${name}"]`)?.checked;
    return {
      hazard: $id("map-hazard").value,
      levels: new Set([...document.querySelectorAll(".level-box:checked")].map((b) => b.value)),
      earthquakes: layer("earthquakes"), wildfires: layer("wildfires"), official: layer("official"),
      temperature: layer("temperature"), heat: layer("heat"),
    };
  }

  /* The hazard a marker stands for under the current filter. */
  function shown(item, hazard) {
    if (hazard !== "all") {
      const found = item.hazards[hazard];
      return found ? { name: hazard, ...found } : { name: hazard, level: "Unknown" };
    }
    const ranked = Object.entries(item.hazards)
      .filter(([name, h]) => name !== "earthquake" && RANK.includes(h.level))
      .sort((a, b) => (b[1].risk_fraction ?? 0) - (a[1].risk_fraction ?? 0));
    return ranked.length ? { name: ranked[0][0], ...ranked[0][1] } : { level: "Unknown" };
  }

  function add(options) {
    const entity = widget.entities.add(options);
    markers.push(entity);
    return entity;
  }

  /* A still halo in screen space: cheap to draw, unlike animated ground geometry. */
  function ring(lon, lat, css, pixels) {
    add({ position: degrees(lon, lat), point: { pixelSize: pixels, color: color(css, 0.2), outlineColor: color(css, 0.6),
      outlineWidth: 1, heightReference: onGround(), disableDepthTestDistance: 1500000 } });
  }

  function render() {
    if (!widget || !data) return;
    markers.forEach((m) => widget.entities.remove(m));
    markers = [];
    const f = filters();
    widget.entities.suspendEvents();

    for (const item of data.risk) {
      const hazard = shown(item, f.hazard);
      if (!f.levels.has(hazard.level)) continue;
      const { latitude: lat, longitude: lon, name } = item.location;
      const css = Charts.LEVEL[hazard.level] || Charts.LEVEL.Unknown;
      const urgent = ["High", "Critical"].includes(hazard.level);
      if (urgent || f.heat) {
        ring(lon, lat, css, Math.round(24 + 30 * (hazard.risk_fraction ?? 0.1)));
      }
      add({
        position: degrees(lon, lat), detail: { kind: "place", item },
        point: { pixelSize: urgent ? 15 : 12, color: color(css), outlineColor: Cesium.Color.WHITE, outlineWidth: 2,
          heightReference: onGround(), disableDepthTestDistance: 1500000 },
        label: {
          text: `${name}\n${hazard.level === "Unknown" ? "No data" : hazard.level}`, font: "600 12px Inter, sans-serif",
          fillColor: Cesium.Color.WHITE, showBackground: true, backgroundColor: color("#0a0a0a", 0.85),
          pixelOffset: new Cesium.Cartesian2(0, -30), heightReference: onGround(), disableDepthTestDistance: 1500000,
          distanceDisplayCondition: new Cesium.DistanceDisplayCondition(0, MAJOR.includes(name) ? 1600000 : 330000),
        },
      });
      if (f.temperature && item.tmax_today !== null && item.tmax_today >= 35) ring(lon, lat, "#ff6b35", 46);
    }

    if (f.earthquakes) {
      for (const quake of data.earthquakes.events) {
        ring(quake.longitude, quake.latitude, "#ffffff", Math.round(quake.magnitude * 6));
        add({ position: degrees(quake.longitude, quake.latitude), detail: { kind: "quake", quake },
          point: { pixelSize: Math.max(7, quake.magnitude * 2), color: color("#ffffff", 0.9), outlineColor: color("#d4af37"),
            outlineWidth: 1, heightReference: onGround(), disableDepthTestDistance: 1500000 } });
      }
    }
    if (f.wildfires) {
      for (const fire of data.wildfires.events) {
        add({ position: degrees(fire.longitude, fire.latitude), detail: { kind: "fire", fire },
          point: { pixelSize: 7, color: color("#ff6b35"), outlineColor: color("#1a0a00"), outlineWidth: 2,
            heightReference: onGround(), disableDepthTestDistance: 1500000 } });
      }
    }
    if (f.official) {
      for (const event of data.official.events) {
        if (event.level === "Green") continue;  // minor events would bury the real warnings
        add({ position: degrees(event.longitude, event.latitude), detail: { kind: "official", event },
          label: { text: "◆", font: "24px sans-serif", fillColor: color(Charts.LEVEL[event.level === "Red" ? "Critical" : "High"]),
            outlineColor: Cesium.Color.WHITE, outlineWidth: 4, style: Cesium.LabelStyle.FILL_AND_OUTLINE,
            heightReference: onGround(), disableDepthTestDistance: 1500000 } });
      }
    }
    widget.entities.resumeEvents();
    widget.scene.requestRender();
  }

  function setSelected(location) {
    selected = location;
    if (!widget) return;
    if (selectedEntity) widget.entities.remove(selectedEntity);
    selectedEntity = widget.entities.add({
      position: degrees(location.longitude, location.latitude),
      point: { pixelSize: 24, color: Cesium.Color.TRANSPARENT, outlineColor: color("#f0d58c"), outlineWidth: 3,
        heightReference: onGround(), disableDepthTestDistance: 1500000 },
    });
    widget.scene.requestRender();
  }

  /* ---------- impact zone, direction and route ---------- */
  function showPlan(plan) {
    if (!widget) return;
    planShapes.forEach((shape) => widget.entities.remove(shape));
    planShapes = [];
    widget.scene.requestRender();
    if (!plan) return;
    const draw = (options) => planShapes.push(widget.entities.add(options));
    const [lon, lat] = plan.centre;
    const radius = plan.radius_km || 0;
    const away = (degreesFromNorth, km) => {
      const angle = Cesium.Math.toRadians(degreesFromNorth);
      return [lon + km * Math.sin(angle) / (111.32 * Math.cos(Cesium.Math.toRadians(lat))),
        lat + km * Math.cos(angle) / 111.32];
    };
    const line = (points, width, material) => draw({ polyline: {
      positions: Cesium.Cartesian3.fromDegreesArray(points.flat()), width, material, clampToGround: true } });
    if (radius) {
      line(Array.from({ length: 73 }, (_, i) => away(i * 5, radius)), 3, color("#ef4444"));
    }
    if (plan.movement) {
      line([[lon, lat], away(plan.movement.towards, Math.max(radius, 3) * 1.4)], 16,
        new Cesium.PolylineArrowMaterialProperty(color("#f5802a")));
    }
    if (plan.route) {
      line(plan.route.path, 6, plan.route.kind === "road" ? color("#2eb872")
        : new Cesium.PolylineDashMaterialProperty({ color: color("#2eb872") }));
      const to = plan.destination;
      draw({ position: degrees(to.longitude, to.latitude),
        point: { pixelSize: 14, color: color("#2eb872"), outlineColor: Cesium.Color.WHITE, outlineWidth: 2,
          heightReference: onGround(), disableDepthTestDistance: 1500000 },
        label: { text: `Go to: ${to.name}`, font: "600 13px Inter, sans-serif", showBackground: true,
          backgroundColor: color("#0a0a0a", 0.85), pixelOffset: new Cesium.Cartesian2(0, -28),
          heightReference: onGround(), disableDepthTestDistance: 1500000 } });
    }
    // Frame everything that was drawn, looking straight down.
    const reach = Math.max(radius * 1.5, plan.destination?.straight_km ?? 0, 5);
    stopSpin();
    widget.camera.flyTo({ destination: degrees(lon, lat, reach * 3800), duration: calm ? 0 : 1.5,
      orientation: { heading: 0, pitch: Cesium.Math.toRadians(-90), roll: 0 } });
  }

  /* ---------- detail panel ---------- */
  function panel(html) {
    const box = $id("globe-detail");
    box.innerHTML = `<button type="button" class="close" aria-label="Close details"><i class="bi bi-x-lg"></i></button>${html}`;
    box.hidden = false;
    box.querySelector(".close").addEventListener("click", () => { box.hidden = true; });
    return box;
  }

  function placeDetail(item) {
    const rows = Object.entries(HAZARD_NAMES).map(([key, label]) => {
      const h = item.hazards[key];
      const level = h?.level || "Unknown";
      const source = h ? { ml: "ML", rule: "Rule", history: "History" }[h.method] : "";
      const score = h && h.score !== null ? ` ${h.score.toFixed(2)}` : "";
      return `<tr><td>${label}<small>${source}${score}</small></td><td><span class="level lv-${esc(level)}">${level === "Unknown" ? "No data" : esc(level)}</span></td></tr>`;
    }).join("");
    const facts = Object.values(item.hazards).flatMap((h) => h.history || []).map((t) => `<li>${esc(t)}</li>`).join("");
    const box = panel(`<h3>${esc(item.location.name)}</h3>
      <div class="muted small">${item.district ? `${esc(item.district)} district · ${esc(item.province)} Province` : esc(item.location.country)}<br>
      ${item.generated_at ? `Assessed ${new Date(item.generated_at).toLocaleString()} · climate risk ${esc(item.climate_risk_index ?? "–")}/100`
        : "Awaiting the first scan: no assessment yet."}</div>
      <table>${rows}</table>
      ${facts ? `<div class="small fw-semibold">Historical record</div><ul class="small">${facts}</ul>` : ""}
      <button type="button" class="btn btn-sm btn-teal w-100 open">Open in dashboard</button>`);
    box.querySelector(".open").addEventListener("click", () => handlers.select?.({
      name: item.location.name, country: item.location.country, latitude: item.location.latitude, longitude: item.location.longitude,
    }));
  }

  function showDetail(detail) {
    if (detail.kind === "place") return placeDetail(detail.item);
    if (detail.kind === "quake") {
      const q = detail.quake;
      return panel(`<h3>M${esc(q.magnitude)} earthquake</h3><span class="tag tag-observed">Observed · USGS</span>
        <p class="small mt-2">${esc(q.place)}<br>Depth ${esc(q.depth_km)} km<br>${new Date(q.time).toLocaleString()}</p>
        <a class="small" href="${safeUrl(q.url)}" target="_blank" rel="noopener">USGS record</a>`);
    }
    if (detail.kind === "fire") {
      return panel(`<h3>${esc(detail.fire.name)}</h3><span class="tag tag-observed">Observed</span>
        <p class="small mt-2">${esc(detail.fire.time)}<br>${esc(data.wildfires.source)}</p>`);
    }
    const e = detail.event;
    return panel(`<h3>${esc(e.name)}</h3><span class="tag tag-official">GDACS ${esc(e.level)} alert</span>
      <p class="small mt-2">${esc(e.detail)}</p><a class="small" href="${safeUrl(e.url)}" target="_blank" rel="noopener">Official report</a>`);
  }

  async function onClick(click) {
    const picked = widget.scene.pick(click.position);
    if (picked?.id?.detail) return showDetail(picked.id.detail);
    const ray = widget.camera.getPickRay(click.position);
    const spot = ray && widget.scene.globe.pick(ray, widget.scene);
    if (!spot) return;
    const where = Cesium.Cartographic.fromCartesian(spot);
    const lat = +Cesium.Math.toDegrees(where.latitude).toFixed(4);
    const lon = +Cesium.Math.toDegrees(where.longitude).toFixed(4);
    try {
      const found = await api(`/api/locations/resolve?lat=${lat}&lon=${lon}`);
      const box = panel(`<h3>${esc(found.nearest.name)}</h3><div class="muted small">${found.inside_nepal ? `${esc(found.distance_km)} km from the clicked point
        (${lat}, ${lon})<br>${esc(found.nearest.district)} district · ${esc(found.nearest.province)} Province` : "Clicked point"}</div>
        <button type="button" class="btn btn-sm btn-teal w-100 mt-2 open">Assess this point</button>`);
      box.querySelector(".open").addEventListener("click", () => handlers.assess?.({
        name: found.distance_km < 3 ? found.nearest.name : `Near ${found.nearest.name}`,
        country: found.nearest.country, latitude: lat, longitude: lon,
      }));
    } catch (error) { handlers.error?.(error.message); }
  }

  /* ---------- weather effect, controls, data ---------- */
  function setWeather(weather, name) {
    const box = $id("weather-effect");
    const code = weather?.weather_code ?? null;
    let kind = "";
    if (code !== null && code >= 95) kind = "storm";
    else if (code !== null && (code >= 71 && code <= 77 || code === 85 || code === 86)) kind = "snow";
    else if (weather && weather.rainfall > 0 || code >= 51 && code <= 82) kind = "rain";
    else if (code === 45 || code === 48) kind = "fog";
    box.className = `weather-effect ${kind}`;
    box.dataset.label = kind ? `Effect: current ${kind} at ${name}` : "";
  }

  function bindControls() {
    document.querySelectorAll("[data-globe]").forEach((button) => button.addEventListener("click", () => {
      const action = button.dataset.globe;
      if (action === "in" || action === "out") {
        stopSpin();
        const height = widget.camera.positionCartographic.height;
        widget.camera[action === "in" ? "zoomIn" : "zoomOut"](height * 0.4);
      } else if (action === "full") {
        if (document.fullscreenElement) document.exitFullscreen();
        else $id("globe-shell").requestFullscreen?.();
      } else view(action);
    }));
    $id("map-hazard").addEventListener("change", render);
    document.querySelectorAll(".level-box, .layer").forEach((box) => box.addEventListener("change", render));
  }

  function status() {
    const notes = [];
    for (const [key, label] of [["earthquakes", "Earthquakes (past week)"], ["wildfires", "Fires"], ["official", "Official alerts"]]) {
      const layer = data[key];
      if (layer.unavailable) notes.push(`${label}: data unavailable`);
      else {
        const count = key === "official" ? layer.events.filter((e) => e.level !== "Green").length : layer.events.length;
        notes.push(`${label}: ${count} worldwide from ${layer.source}${layer.stale ? " (cached, source unreachable)" : ""}`);
      }
    }
    const waiting = data.risk.filter((r) => !r.generated_at).length;
    if (waiting) notes.push(`${waiting} locations still awaiting their first scan`);
    $id("map-status").textContent = `Click a marker for details, or anywhere on the globe to assess that point. ${notes.join(" · ")} · Outside Nepal only the larger events are drawn (earthquakes M4.5+, up to 100 per layer).`;
  }

  async function load() {
    data = await api("/api/disasters/map");
    status();
    render();
    return data;
  }

  /* One globe serves the overview and the risk map: move it to the visible page. */
  function mount(slot) {
    const shell = $id("globe-shell");
    const target = $id(slot);
    if (shell.parentElement !== target) target.append(shell);
    setTimeout(() => widget?.resize(), 50);
  }

  return { init, load, mount, view, setSelected, setWeather, showPlan };
})();
