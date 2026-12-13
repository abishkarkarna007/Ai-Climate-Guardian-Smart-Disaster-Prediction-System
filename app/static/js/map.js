"use strict";

/* Leaflet risk maps: a compact one on the overview and the full interactive one. */
const RiskMap = (() => {
  const RANK = ["Low", "Moderate", "High", "Critical"];
  const maps = {};
  let data = null;

  function create(id, zoom) {
    const map = L.map(id, { worldCopyJump: true }).setView([20, 78], zoom);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 18, attribution: "&copy; OpenStreetMap contributors",
    }).addTo(map);
    return { map, layer: L.layerGroup().addTo(map), heat: null };
  }

  function worst(hazards) {
    return Object.entries(hazards)
      .filter(([, h]) => RANK.includes(h.level))
      .sort((a, b) => (b[1].risk_fraction ?? 0) - (a[1].risk_fraction ?? 0))[0];
  }

  function riskPopup(item) {
    const rows = Object.entries(item.hazards).map(([name, h]) =>
      `<tr><td class="pe-2 text-capitalize">${esc(name)}</td><td><span class="level lv-${esc(h.level)}">${esc(h.level)}</span></td>
       <td class="ps-2">${h.score === null ? "–" : h.score.toFixed(2)}</td></tr>`).join("");
    return `<strong>${esc(item.location.name)}</strong><br><small>ML estimate · ${new Date(item.generated_at).toLocaleString()}</small>
      <table class="mt-1">${rows}</table>`;
  }

  function render(target, options) {
    if (!data || !target) return;
    target.layer.clearLayers();
    if (target.heat) { target.map.removeLayer(target.heat); target.heat = null; }
    const heatPoints = [];

    for (const item of data.risk) {
      const picked = options.hazard === "all" ? worst(item.hazards) : [options.hazard, item.hazards[options.hazard]];
      if (!picked || !picked[1]) continue;
      const hazard = picked[1];
      const point = [item.location.latitude, item.location.longitude];
      const color = Charts.LEVEL[hazard.level] || Charts.LEVEL.Unknown;
      if (["High", "Critical"].includes(hazard.level)) {
        L.circle(point, { radius: 120000, color, weight: 1, fillOpacity: 0.15, interactive: false }).addTo(target.layer);
      }
      L.circleMarker(point, { radius: 9, color: "#0b1730", weight: 2, fillColor: color, fillOpacity: 1 })
        .bindPopup(riskPopup(item)).bindTooltip(`${item.location.name}: ${hazard.level}`).addTo(target.layer);
      heatPoints.push([...point, Math.max(hazard.risk_fraction ?? 0.05, 0.05)]);
      if (options.temperature && item.tmax_today !== null && item.tmax_today >= 35) {
        L.circle(point, { radius: 200000, color: "#ff7b39", dashArray: "6", weight: 2, fillOpacity: 0.08 })
          .bindTooltip(`High temperature: ${item.tmax_today.toFixed(1)} °C forecast today`).addTo(target.layer);
      }
    }

    if (options.earthquakes) {
      for (const quake of data.earthquakes.events) {
        L.circleMarker([quake.latitude, quake.longitude], {
          radius: Math.max(3, quake.magnitude * 1.6), color: "#b794f6", weight: 1.5, fillOpacity: 0.12,
        }).bindPopup(`<strong>M${esc(quake.magnitude)}</strong> ${esc(quake.place)}<br>Depth ${esc(quake.depth_km)} km<br>
          ${new Date(quake.time).toLocaleString()}<br><a href="${safeUrl(quake.url)}" target="_blank" rel="noopener">USGS record</a>`)
          .addTo(target.layer);
      }
    }
    if (options.wildfires) {
      for (const fire of data.wildfires.events) {
        L.circleMarker([fire.latitude, fire.longitude], { radius: 3, color: "#ff5d8f", weight: 1, fillOpacity: 0.8 })
          .bindPopup(`<strong>${esc(fire.name)}</strong><br>${esc(fire.time)}<br><small>${esc(data.wildfires.source)}</small>`)
          .addTo(target.layer);
      }
    }
    if (options.official) {
      for (const event of data.official.events) {
        if (event.level === "Green") continue;  // minor events would bury the real warnings
        const color = event.level === "Red" ? Charts.LEVEL.Critical : Charts.LEVEL.High;
        const icon = L.divIcon({ className: "", html: `<i class="bi bi-diamond-fill official-marker" style="color:${color}"></i>`, iconSize: [16, 16] });
        L.marker([event.latitude, event.longitude], { icon })
          .bindPopup(`<strong>${esc(event.name)}</strong><br>GDACS ${esc(event.level)} alert<br>${esc(event.detail)}<br>
            <a href="${safeUrl(event.url)}" target="_blank" rel="noopener">Official report</a>`).addTo(target.layer);
      }
    }
    if (options.heat && L.heatLayer) {
      target.heat = L.heatLayer(heatPoints, { radius: 45, blur: 35, max: 1, minOpacity: 0.3 }).addTo(target.map);
    }
  }

  function options() {
    const checked = (name) => document.querySelector(`.layer[value="${name}"]`).checked;
    return {
      hazard: document.getElementById("map-hazard").value, earthquakes: checked("earthquakes"),
      wildfires: checked("wildfires"), official: checked("official"), temperature: checked("temperature"), heat: checked("heat"),
    };
  }

  function status() {
    const notes = [];
    for (const [key, label] of [["earthquakes", "Earthquakes"], ["wildfires", "Fires"], ["official", "Official alerts"]]) {
      const layer = data[key];
      if (layer.unavailable) notes.push(`${label}: source unavailable`);
      else {
        const shown = key === "official" ? layer.events.filter((e) => e.level !== "Green").length : layer.events.length;
        notes.push(`${label}: ${shown} from ${layer.source}${layer.stale ? " (cached, source unreachable)" : ""}`);
      }
    }
    if (!data.risk.length) notes.push("Risk markers appear after the first scan finishes");
    document.getElementById("map-status").textContent = `Click anywhere to assess that point. ${notes.join(" · ")}`;
  }

  async function load() {
    data = await api("/api/disasters/map");
    status();
    refresh();
  }

  function refresh() {
    render(maps.overview, { hazard: "all", earthquakes: true, wildfires: false, official: true });
    render(maps.full, options());
  }

  /* Leaflet needs a visible container, so maps are created when first shown. */
  function show(view, onClick) {
    const key = view === "map" ? "full" : "overview";
    if (!maps[key]) {
      maps[key] = create(key === "full" ? "full-map" : "overview-map", key === "full" ? 4 : 3);
      if (key === "full") {
        maps.full.map.on("click", (event) => onClick(event.latlng.wrap(), maps.full.map));
        document.getElementById("map-hazard").addEventListener("change", refresh);
        document.querySelectorAll(".layer").forEach((box) => box.addEventListener("change", refresh));
      }
      refresh();
    }
    setTimeout(() => maps[key].map.invalidateSize(), 50);
  }

  function data_() { return data; }

  return { show, load, data: data_ };
})();
