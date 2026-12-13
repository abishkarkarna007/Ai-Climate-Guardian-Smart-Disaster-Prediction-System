"use strict";

/* Dashboard controller: routing, selected location and every non-admin view. */
const $ = (id) => document.getElementById(id);
const DEFAULT_LOCATION = JSON.parse($("app").dataset.defaultLocation);
const state = { location: DEFAULT_LOCATION, report: null, history: null, weather: null, mapData: null };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const pick = (l) => ({ name: l.name, latitude: l.latitude, longitude: l.longitude });

try {
  const saved = JSON.parse(localStorage.getItem("cg.location"));
  // Only a shape check here; init() asks the server whether it is really in Nepal.
  if (saved && typeof saved.name === "string" && Number.isFinite(saved.latitude) && Number.isFinite(saved.longitude)) state.location = saved;
} catch { /* ignore a corrupt value */ }

const query = () => new URLSearchParams({
  lat: state.location.latitude, lon: state.location.longitude, name: state.location.name,
}).toString();

function toast(message, kind = "info") {
  const note = document.createElement("div");
  note.className = `alert alert-${kind} shadow fade-in`;
  note.textContent = message;
  $("toast-area").append(note);
  setTimeout(() => note.remove(), 6000);
}

function fail(id, error) {
  $(id).innerHTML = `<span class="text-warning"><i class="bi bi-exclamation-triangle"></i> ${esc(error.message)}</span>`;
}

const badge = (level) => `<span class="level lv-${esc(level)}">${level === "Unknown" ? "Data unavailable" : esc(level)}</span>`;
const ICONS = { flood: "bi-water", landslide: "bi-triangle-half", earthquake: "bi-activity", drought: "bi-droplet-half",
  cyclone: "bi-cloud-lightning-rain", heatwave: "bi-thermometer-sun", wildfire: "bi-fire" };
const when = (value) => (value ? new Date(value).toLocaleString() : "–");

/* ---------- Weather ---------- */
function conditionsHtml(w) {
  const air = w.air_quality ? `${Math.round(w.air_quality.us_aqi)} AQI` : "Unavailable";
  const metrics = [
    ["bi-thermometer-half", "Temperature", `${w.temperature} °C`], ["bi-moisture", "Humidity", `${w.humidity} %`],
    ["bi-cloud-rain", "Rainfall", `${w.rainfall} mm`], ["bi-wind", "Wind speed", `${w.wind_speed} km/h`],
    ["bi-speedometer", "Pressure (sea level)", `${Math.round(w.pressure)} hPa`], ["bi-lungs", "Air quality (US)", air],
  ];
  return `<div class="conditions">${esc(w.conditions)}${w.feels_like == null ? "" : `<span class="muted">feels like ${esc(w.feels_like)} °C</span>`}</div>
    <div class="metric-grid">${metrics.map(([icon, label, value]) =>
    `<div class="metric"><i class="bi ${icon}"></i><div><div class="label">${label}</div><div class="value">${esc(value)}</div></div></div>`).join("")}</div>
    <div class="muted small mt-2">${esc(w.data_kind)} · ${esc(w.source)}${w.fallback ? " (fallback: OpenWeatherMap unavailable)" : ""}
    · retrieved ${when(w.fetched_at)}${w.stale ? ' · <span class="text-warning">source unreachable, showing cached data</span>' : ""}</div>`;
}

async function loadCurrent() {
  const requested = query();
  try {
    const w = await api(`/api/weather/current?${requested}`);
    if (requested !== query()) return;  // the location changed meanwhile
    $("overview-weather").innerHTML = $("weather-current").innerHTML = conditionsHtml(w);
    $("overview-weather-source").textContent = $("weather-source").textContent = w.source;
    $("stat-temp").textContent = `${w.temperature.toFixed(1)}°C`;
    $("stat-temp-note").textContent = `${w.conditions} · ${state.location.name}`;
    Globe.setWeather(w, state.location.name);
  } catch (error) {
    if (requested !== query()) return;
    fail("overview-weather", error); fail("weather-current", error);
    $("stat-temp").textContent = "–"; $("stat-temp-note").textContent = "Unavailable";
    Globe.setWeather(null);
  }
}

async function loadForecast() {
  const requested = query();
  $("weather-forecast").textContent = "Loading forecast…";
  try {
    const f = await api(`/api/weather/forecast?${requested}`);
    if (requested !== query()) return;
    $("weather-forecast").innerHTML = `<table class="table table-sm"><thead><tr><th>Date</th><th>Conditions</th><th>Max / min</th>
      <th>Rain</th><th>Rain chance</th><th>Max wind</th></tr></thead><tbody>${f.days.map((d) => `<tr><td>${esc(d.date)}</td>
      <td>${esc(d.conditions)}</td><td>${esc(d.temp_max)} / ${esc(d.temp_min)} °C</td><td>${esc(d.rainfall)} mm</td>
      <td>${esc(d.rain_probability ?? "–")} %</td><td>${esc(d.wind_max)} km/h</td></tr>`).join("")}</tbody></table>`;
    const labels = f.days.map((d) => d.date.slice(5));
    Charts.draw("forecast-temp", "line", labels, [
      Charts.line("Max", f.days.map((d) => d.temp_max), Charts.ORANGE), Charts.line("Min", f.days.map((d) => d.temp_min))]);
    Charts.draw("forecast-rain", "bar", labels, [Charts.bar("Rainfall (mm)", f.days.map((d) => d.rainfall))]);
  } catch (error) { if (requested === query()) fail("weather-forecast", error); }
}

/* ---------- Predictions ---------- */
const methodTag = (method) => ({ ml: '<span class="tag tag-ml">ML estimate</span>', rule: '<span class="tag">Rule estimate</span>',
  history: '<span class="tag tag-history">Historical record</span>' }[method] || "");

function hazardCard(p) {
  const factors = p.factors.map((f) => `<li>${esc(f.label)}: <strong>${esc(f.value)} ${esc(f.unit)}</strong>
    <span class="muted">(typical ${esc(f.typical)}) ${f.effect > 0 ? "raises" : "lowers"} the score by ${Math.abs(f.effect).toFixed(2)}</span></li>`).join("");
  const model = p.model
    ? `<div class="muted small">${esc(p.model.algorithm)} · test ROC-AUC ${esc(p.model.roc_auc)}<br>Predicts: ${esc(p.model.predicts)}<br>
       Labels: ${esc(p.model.labels)}<br>${esc(p.model.score_meaning)}</div>`
    : `<div class="muted small">${p.method === "history" ? "No model: a summary of recorded earthquakes." : "Transparent threshold rule, no trained model."}</div>`;
  const inputs = p.method === "history" ? "" : `<div class="small">Model score: <strong>${p.score === null ? "not available" : p.score.toFixed(2)}</strong>
      · Input data: <strong>${Math.round(p.data_completeness * 100)}%</strong></div>`;
  return `<div class="col-md-6 col-xxl-4"><div class="glass hazard-card edge-${esc(p.level)}"><div class="card-body">
    <div class="d-flex justify-content-between align-items-center gap-2 mb-2"><h3 class="h6 mb-0"><i class="bi ${ICONS[p.hazard] || "bi-exclamation-circle"}"></i> ${esc(p.label)}</h3>${badge(p.level)}</div>
    <div class="d-flex gap-2 mb-2">${methodTag(p.method)}${p.target_date ? `<span class="tag tag-forecast">${esc(p.target_date)}</span>` : ""}</div>
    ${inputs}
    ${p.missing_inputs.length ? `<div class="small text-warning">Missing: ${esc(p.missing_inputs.join(", "))}</div>` : ""}
    ${factors ? `<div class="small mt-2">Why this score</div><ul class="small mb-2">${factors}</ul>` : ""}
    ${p.history.map((h) => `<div class="small"><i class="bi bi-clock-history"></i> ${esc(h)}</div>`).join("")}
    ${p.notes.map((n) => `<div class="small muted"><i class="bi bi-info-circle"></i> ${esc(n)}</div>`).join("")}
    <details class="small mt-2"><summary>Safety measures and evacuation</summary><ul>${p.measures.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>
      <p>${esc(p.evacuation)}</p></details>
    <details class="small"><summary>About this estimate</summary>${model}</details>
  </div></div></div>`;
}

function drawDaily() {
  const item = state.report?.predictions.find((p) => p.hazard === $("daily-hazard").value);
  if (!item) return;
  Charts.draw("daily-chart", "bar", item.daily.map((d) => d.date.slice(5)),
    [{ ...Charts.bar("Model score", item.daily.map((d) => d.score ?? 0)), backgroundColor: item.daily.map((d) => Charts.LEVEL[d.level]) }],
    { scales: { y: { min: 0, max: 1 }, x: { grid: { display: false } } },
      plugins: { tooltip: { callbacks: { label: (c) => `${item.daily[c.dataIndex].level}: ${item.daily[c.dataIndex].score ?? "rule only"}` } } } });
}

function renderReport(report) {
  state.report = report;
  $("stat-index").textContent = report.climate_risk_index ?? "–";
  $("stat-index-bar").style.width = `${report.climate_risk_index ?? 0}%`;
  $("prediction-meta").textContent = `Generated ${when(report.generated_at)} from ${report.data.source}`;
  $("prediction-warnings").innerHTML = report.data.warnings.map((w) => `<div class="alert alert-warning py-2">${esc(w)}</div>`).join("");
  $("prediction-cards").innerHTML = report.predictions.map(hazardCard).join("");

  const select = $("daily-hazard");
  const previous = select.value;
  select.innerHTML = report.predictions.map((p) => `<option value="${esc(p.hazard)}">${esc(p.label)}</option>`).join("");
  if (previous) select.value = previous;
  drawDaily();

  $("overview-risks").innerHTML = report.predictions.map((p) => `<div class="risk-row">
    <span><i class="bi ${ICONS[p.hazard]}"></i> ${esc(p.label)}<small>${{ ml: "ML", rule: "Rule", history: "History" }[p.method]}</small></span>
    <div class="meter" title="Position on the Low to Critical scale"><span data-width="${Math.round((p.risk_fraction ?? 0) * 100)}"
    class="lv-${esc(p.level)}"></span></div>${badge(p.level)}</div>`).join("")
    + '<div class="muted small mt-2">Bar shows position between Low and Critical, not a real-world probability.</div>';
  requestAnimationFrame(() => $("overview-risks").querySelectorAll("[data-width]").forEach((bar) => { bar.style.width = `${bar.dataset.width}%`; }));

  const order = ["Low", "Moderate", "High", "Critical"];
  const top = [...report.predictions].filter((p) => order.includes(p.level) && p.method !== "history")
    .sort((a, b) => (b.risk_fraction ?? 0) - (a.risk_fraction ?? 0)).slice(0, 2);
  $("overview-advice").innerHTML = top.map((p) => `<div class="mb-2"><div>${esc(p.label)} ${badge(p.level)}</div>
    <ul class="small mb-1">${p.measures.slice(0, 3).map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>`).join("")
    || '<span class="muted">No assessment available.</span>';
}

async function loadPrediction() {
  const requested = query();
  $("run-prediction").disabled = true;
  $("prediction-cards").innerHTML = '<div class="col-12 muted loading">Analysing live weather, river flow and climatology…</div>';
  $("overview-risks").innerHTML = '<div class="muted loading">Analysing…</div>';
  $("overview-advice").innerHTML = '<div class="muted loading">Analysing…</div>';
  $("stat-index").textContent = "…";
  try {
    const report = await api("/api/disasters/predict", {
      method: "POST",
      body: { lat: state.location.latitude, lon: state.location.longitude, name: state.location.name,
              language: $("language").value },
    });
    if (requested === query()) renderReport(report);  // ignore answers for a previous location
  } catch (error) {
    if (requested !== query()) return;
    fail("prediction-cards", error); fail("overview-risks", error); fail("overview-advice", error);
    $("stat-index").textContent = "–"; $("stat-index-bar").style.width = "0";
  } finally { $("run-prediction").disabled = false; }
}

/* ---------- Alerts ---------- */
function alertHtml(a) {
  const tags = { ml_estimate: ["ML estimate", "tag-ml"], rule_estimate: ["Rule estimate", ""],
                 official: ["Official alert", "tag-official"], observed: ["Observed", "tag-observed"] };
  const [label, cls] = tags[a.source] || [a.source, ""];
  return `<div class="alert-item sev-${esc(a.severity)} ${a.active ? "" : "past"}">
    <div class="d-flex justify-content-between gap-2 flex-wrap"><strong>${esc(a.title)}</strong>
      <span>${badge(a.severity)} <span class="tag ${cls}">${esc(label)}</span>${a.active ? "" : ' <span class="tag">Ended</span>'}</span></div>
    <div class="small muted">${esc(a.disaster_type)} · ${esc(a.location?.name)} · raised ${when(a.created_at)}
      ${a.timeframe ? ` · ${esc(a.timeframe)}` : ""}</div>
    <div class="small mt-1">${esc(a.explanation)}</div>
    <details class="small mt-1"><summary>Recommended safety measures</summary><ul>${a.measures.map((m) => `<li>${esc(m)}</li>`).join("")}</ul></details></div>`;
}

async function loadAlerts() {
  try {
    const active = await api("/api/disasters/alerts");
    $("stat-alerts").textContent = active.length;
    $("overview-alerts").innerHTML = active.slice(0, 4).map(alertHtml).join("") || '<span class="muted">No active alerts.</span>';
    const params = new URLSearchParams();
    if ($("alerts-mine").checked) params.set("mine", "1");
    if ($("alerts-history").checked) params.set("history", "1");
    const list = params.size ? await api(`/api/disasters/alerts?${params}`) : active;
    $("alert-list").innerHTML = list.map(alertHtml).join("") || '<span class="muted">No alerts match.</span>';
  } catch (error) { fail("alert-list", error); fail("overview-alerts", error); }
}

async function loadNotifications() {
  try {
    const [data, active] = await Promise.all([api("/api/user/notifications"), api("/api/disasters/alerts")]);
    $("unread").textContent = data.unread;
    $("unread").classList.toggle("d-none", !data.unread);
    const history = data.items.map((n) => `<div class="small mb-2">
      <span class="${n.read ? "muted" : "fw-bold"}">${esc(n.alert.title)}</span><br><span class="muted">${when(n.created_at)}
      ${n.email_status ? ` · email ${esc(n.email_status.replace("_", " "))}` : ""}
      ${n.sms_status ? ` · SMS ${esc(n.sms_status.replace("_", " "))}` : ""}</span></div>`).join("");
    $("notification-list").innerHTML = history || '<span class="muted">Follow a location to receive notifications.</span>';
    $("notify-list").innerHTML = (history ? `<div class="muted small mb-1">For places you follow</div>${history}` : "")
      + (active.length ? `<div class="muted small mb-1">Active alerts in Nepal</div>` + active.slice(0, 6).map((a) =>
        `<div class="small mb-2">${badge(a.severity)} ${esc(a.title)}</div>`).join("") : "")
      || '<span class="muted small">No notifications or active alerts.</span>';
  } catch (error) { fail("notification-list", error); fail("notify-list", error); }
}

async function loadMap() {
  try {
    const data = await Globe.load();
    state.mapData = data;
    const risk = data.risk;
    const assessed = risk.filter((r) => r.generated_at);
    const high = assessed.filter((r) => Object.entries(r.hazards).some(([name, h]) =>
      name !== "earthquake" && ["High", "Critical"].includes(h.level)));
    $("stat-regions").textContent = assessed.length ? high.length : "–";
    $("stat-regions-note").textContent = assessed.length ? `of ${assessed.length} assessed, weather hazards` : "First scan in progress";
    $("stat-monitored").textContent = risk.length;
    $("stat-monitored-note").textContent = `${assessed.length} assessed so far`;
    renderQuickLocations(risk);
    // The first scan takes a minute or two: keep checking until it has covered every place.
    clearTimeout(loadMap.timer);
    if (assessed.length < risk.length) loadMap.timer = setTimeout(loadMap, 20000);
  } catch (error) { fail("map-status", error); $("stat-regions").textContent = "–"; }
}

function renderQuickLocations(risk) {
  $("quick-locations").innerHTML = risk.map((r) => `<button type="button" data-lat="${r.location.latitude}"
    data-lon="${r.location.longitude}" data-name="${esc(r.location.name)}"
    class="${r.location.name === state.location.name ? "active" : ""}">${esc(r.location.name)}</button>`).join("");
}

/* ---------- Analytics ---------- */
async function loadHistory() {
  const years = $("years").value;
  const key = `${query()}&years=${years}`;
  if (state.history === key) return;
  state.history = key;  // claim it, so parallel callers do not repeat the request
  $("analytics-meta").textContent = "Loading historical archive…";
  try {
    const h = await api(`/api/analytics/historical?${key}`);
    if (state.history !== key) return;
    $("analytics-meta").textContent = `${h.source}. Hot day: ≥ ${h.hot_day_threshold} °C. Very heavy rain: ≥ ${h.heavy_rain_threshold} mm.`;
    const months = h.monthly.map((m) => `${m.year}-${String(m.month).padStart(2, "0")}`);
    Charts.draw("monthly-temp", "line", months, [{ ...Charts.line("Mean temperature (°C)", h.monthly.map((m) => m.temp), Charts.ORANGE), pointRadius: 0 }]);
    Charts.draw("monthly-rain", "bar", months, [Charts.bar("Rainfall (mm)", h.monthly.map((m) => m.rain))]);
    const names = h.seasonal.map((m) => MONTHS[m.month - 1]);
    Charts.draw("season-temp", "line", names, [Charts.line("Mean temperature (°C)", h.seasonal.map((m) => m.temp), Charts.ORANGE)]);
    Charts.draw("season-rain", "bar", names, [Charts.bar("Mean rainfall (mm)", h.seasonal.map((m) => m.rain))]);
    const labels = h.yearly.map((y) => (y.partial ? `${y.year}*` : String(y.year)));
    Charts.draw("hot-days", "bar", labels, [Charts.bar("Hot days", h.yearly.map((y) => y.hot_days), Charts.ORANGE)]);
    Charts.draw("heavy-days", "bar", labels, [Charts.bar("Very heavy rain days", h.yearly.map((y) => y.heavy_rain_days))]);
    Charts.draw("quake-years", "bar", Object.keys(h.earthquakes_per_year), [Charts.bar("Earthquakes", Object.values(h.earthquakes_per_year))]);
    const complete = h.yearly.filter((y) => !y.partial);
    Charts.draw("overview-trend", "line", complete.map((y) => y.year), [Charts.line("Mean temperature (°C)", complete.map((y) => y.temp), Charts.ORANGE)]);
    $("yearly-table").innerHTML = `<table class="table table-sm"><thead><tr><th>Year</th><th>Mean temp °C</th><th>Rainfall mm</th>
      <th>Hot days</th><th>Very heavy rain days</th></tr></thead><tbody>${h.yearly.map((y) => `<tr><td>${y.year}${y.partial ? "*" : ""}</td>
      <td>${y.temp.toFixed(1)}</td><td>${Math.round(y.rain)}</td><td>${y.hot_days}</td><td>${y.heavy_rain_days}</td></tr>`).join("")}</tbody></table>
      <div class="muted small">* partial year</div>`;
  } catch (error) {
    if (state.history !== key) return;
    state.history = null;
    $("analytics-meta").textContent = error.message;
  }
}

async function loadOverviewStats() {
  try {
    const o = await api("/api/analytics/overview");
    const hazards = Object.keys(o.risk_distribution);
    Charts.draw("distribution", "bar", hazards,
      ["Low", "Moderate", "High", "Critical"].map((level) => Charts.bar(level, hazards.map((h) => o.risk_distribution[h][level] || 0), Charts.LEVEL[level])),
      { scales: { x: { stacked: true, grid: { display: false } }, y: { stacked: true, beginAtZero: true, ticks: { precision: 0 } } } });
    Charts.draw("alert-types", "bar", Object.keys(o.alerts_by_type), [Charts.bar("Alerts", Object.values(o.alerts_by_type))],
      { scales: { x: { grid: { display: false } }, y: { beginAtZero: true, ticks: { precision: 0 } } } });
  } catch (error) { toast(error.message, "warning"); }
}

/* ---------- Settings ---------- */
async function loadSettings() {
  try {
    const p = await api("/api/user/profile");
    $("p-name").value = p.name; $("p-language").value = p.language; $("p-phone").value = p.phone || "";
    $("p-email").checked = p.email_alerts; $("p-sms").checked = p.sms_alerts;
    $("channel-status").textContent = `Email delivery: ${p.channels.email_configured ? "configured" : "not configured on this server"}. `
      + `SMS delivery: ${p.channels.sms_configured ? "configured" : "not configured on this server"}.`;
    await loadSubscriptions();
  } catch (error) { toast(error.message, "danger"); }
}

async function loadSubscriptions() {
  const items = await api("/api/user/subscriptions");
  $("subscription-list").innerHTML = items.map((s) => `<div class="d-flex justify-content-between mb-2">
    <span>${esc(s.name)} <span class="muted small">${s.latitude.toFixed(2)}, ${s.longitude.toFixed(2)}</span></span>
    <button type="button" class="btn btn-sm btn-outline-danger" data-unsubscribe="${s.subscription_id}">Remove</button></div>`).join("")
    || '<span class="muted">You are not following any location yet.</span>';
}

/* ---------- Location and routing ---------- */
function selectLocation(location, go) {
  state.location = pick(location);
  state.history = null;
  localStorage.setItem("cg.location", JSON.stringify(state.location));
  closeSearch();
  $("location-search").value = "";
  $("globe-detail").hidden = true;
  showLocation();
  if (state.mapData) renderQuickLocations(state.mapData.risk);
  refreshLocation();
  Globe.view("selected");
  if (go) window.location.hash = go;
}

function showLocation() {
  const l = state.location;
  $("location-name").textContent = `${l.name}, Nepal`;
  $("location-coords").textContent = `${l.latitude.toFixed(3)}° N, ${l.longitude.toFixed(3)}° E`;
  $("download-report").href = `/api/disasters/report?${query()}`;
  Globe.setSelected(l);
}

function refreshLocation() {
  Globe.setWeather(null);
  loadCurrent(); loadForecast(); loadPrediction();
  // The archive query is heavy: fetch it only for the pages that draw it.
  if (["overview", "analytics"].includes(currentView())) loadHistory();
}

const currentView = () => {
  const name = window.location.hash.slice(1) || "overview";
  return document.querySelector(`[data-section="${CSS.escape(name)}"]`) ? name : "overview";
};

function route() {
  const view = currentView();
  document.querySelectorAll("[data-section]").forEach((s) => { s.hidden = s.dataset.section !== view; });
  document.querySelectorAll("[data-view]").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
  $("page-title").textContent = document.querySelector(`[data-view="${view}"]`).textContent.trim();
  $("sidebar").classList.remove("open");
  closeMenus();
  if (view === "overview" || view === "map") Globe.mount(`globe-slot-${view}`);
  if (view === "overview") loadHistory();
  if (view === "analytics") { loadHistory(); loadOverviewStats(); }
  if (view === "alerts") { loadAlerts(); loadNotifications(); }
  if (view === "settings") loadSettings();
  if (view === "admin" && window.loadAdmin) window.loadAdmin();
}

/* ---------- Search (Nepal only) ---------- */
let searchTimer;
let highlighted = -1;

function closeSearch() {
  $("search-results").hidden = true;
  $("search-results").innerHTML = "";
  $("location-search").setAttribute("aria-expanded", "false");
  highlighted = -1;
}

function openSearch() {
  $("search-results").hidden = false;
  $("location-search").setAttribute("aria-expanded", "true");
}

$("location-search").addEventListener("input", (event) => {
  clearTimeout(searchTimer);
  const text = event.target.value.trim();
  if (text.length < 2) { closeSearch(); return; }
  searchTimer = setTimeout(async () => {
    try {
      const found = await api(`/api/locations/search?q=${encodeURIComponent(text)}`);
      if ($("location-search").value.trim() !== text) return;
      closeSearch();
      for (const item of found) {
        const button = document.createElement("button");
        button.type = "button";
        button.role = "option";
        button.className = "panel-item";
        const area = [item.district && `${item.district} district`, item.province && `${item.province} Province`]
          .filter(Boolean).join(" · ");
        button.innerHTML = `<i class="bi bi-geo-alt"></i><span>${esc(item.name)}<small>${esc(item.type)} · ${esc(area)}</small></span>`;
        button.addEventListener("click", () => selectLocation(item));
        $("search-results").append(button);
      }
      if (!found.length) $("search-results").innerHTML = '<div class="panel-empty">No matching place in Nepal. Only Nepalese locations are supported.</div>';
      openSearch();
    } catch (error) { toast(error.message, "warning"); }
  }, 250);
});

$("location-search").addEventListener("keydown", (event) => {
  const items = [...$("search-results").querySelectorAll("button")];
  if (event.key === "Escape") closeSearch();
  if (!items.length) return;
  if (event.key === "Enter") { event.preventDefault(); items[Math.max(highlighted, 0)].click(); }
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    highlighted = (highlighted + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items.forEach((item, i) => item.classList.toggle("highlight", i === highlighted));
    items[highlighted].scrollIntoView({ block: "nearest" });
  }
});

$("use-gps").addEventListener("click", () => {
  if (!navigator.geolocation) { toast("This browser cannot detect your location.", "warning"); return; }
  navigator.geolocation.getCurrentPosition(async (position) => {
    try {
      const found = await api(`/api/locations/resolve?lat=${position.coords.latitude.toFixed(4)}&lon=${position.coords.longitude.toFixed(4)}`);
      if (!found.inside_nepal) { toast(`${found.message} Keeping ${state.location.name}.`, "warning"); return; }
      selectLocation(found.nearest);
      toast(`Nearest supported location: ${found.nearest.name} (${found.distance_km} km away).`, "success");
    } catch (error) { toast(error.message, "warning"); }
  }, () => toast("Location access was not granted.", "warning"));
});

/* ---------- Menus ---------- */
function closeMenus(except) {
  document.querySelectorAll("[data-menu]").forEach((button) => {
    if (button.dataset.menu !== except) $(button.dataset.menu).hidden = true;
  });
}
document.querySelectorAll("[data-menu]").forEach((button) => button.addEventListener("click", () => {
  closeMenus(button.dataset.menu);
  $(button.dataset.menu).hidden = !$(button.dataset.menu).hidden;
}));
document.addEventListener("click", (event) => {
  if (!event.target.closest(".menu") || event.target.closest(".panel-link, a.panel-item")) closeMenus();
  if (!event.target.closest(".location-picker")) closeSearch();
});

$("quick-locations").addEventListener("click", (event) => {
  const { lat, lon, name } = event.target.dataset;
  if (name) selectLocation({ name, latitude: Number(lat), longitude: Number(lon) });
});

$("subscribe").addEventListener("click", async () => {
  try {
    const l = state.location;
    await api("/api/user/subscriptions", { method: "POST", body: { lat: l.latitude, lon: l.longitude, name: l.name } });
    toast(`You now receive alerts for ${l.name}.`, "success");
    loadAlerts(); loadNotifications(); loadMap(); loadSubscriptions();
  } catch (error) { toast(error.message, "warning"); }
});

$("subscription-list").addEventListener("click", async (event) => {
  const id = event.target.dataset.unsubscribe;
  if (!id) return;
  try { await api(`/api/user/subscriptions/${id}`, { method: "DELETE" }); await loadSubscriptions(); }
  catch (error) { toast(error.message, "danger"); }
});

$("profile-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const p = await api("/api/user/profile", { method: "PATCH", body: {
      name: $("p-name").value, language: $("p-language").value, phone: $("p-phone").value,
      email_alerts: $("p-email").checked, sms_alerts: $("p-sms").checked } });
    $("language").value = p.language;
    toast("Settings saved.", "success");
    loadPrediction();
  } catch (error) { toast(error.message, "danger"); }
});

$("password-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  try {
    await api("/api/user/password", { method: "POST", body: Object.fromEntries(new FormData(form)) });
    form.reset();
    toast("Password changed.", "success");
  } catch (error) { toast(error.message, "danger"); }
});

$("logout").addEventListener("click", async () => {
  try { await api("/api/auth/logout", { method: "POST" }); } finally { window.location.href = "/login"; }
});
$("menu-toggle").addEventListener("click", () => $("sidebar").classList.toggle("open"));
$("run-prediction").addEventListener("click", loadPrediction);
$("language").addEventListener("change", loadPrediction);
$("daily-hazard").addEventListener("change", drawDaily);
$("years").addEventListener("change", loadHistory);
$("alerts-mine").addEventListener("change", loadAlerts);
$("alerts-history").addEventListener("change", loadAlerts);
$("mark-read").addEventListener("click", async () => {
  try { await api("/api/user/notifications/read", { method: "POST" }); loadNotifications(); }
  catch (error) { toast(error.message, "danger"); }
});
$("run-scan")?.addEventListener("click", async (event) => {
  const button = event.currentTarget;
  button.disabled = true; button.textContent = "Scanning…";
  try {
    const result = await api("/api/disasters/scan", { method: "POST" });
    toast(result.status === "completed" ? `Scanned ${result.scanned} locations (${result.failed} failed).` : "A scan is already running.", "success");
    loadAlerts(); loadMap();
  } catch (error) { toast(error.message, "danger"); }
  finally { button.disabled = false; button.textContent = "Scan now"; }
});

setInterval(() => { $("clock").textContent = new Date().toLocaleString(undefined, { dateStyle: "full", timeStyle: "medium" }); }, 1000);
/* Keep observations and alerts fresh while the dashboard stays open. */
setInterval(() => { loadCurrent(); loadAlerts(); loadNotifications(); loadMap(); }, 5 * 60 * 1000);

window.addEventListener("hashchange", route);

async function init() {
  Globe.init({
    select: (location) => selectLocation(location, "overview"),
    assess: (location) => selectLocation(location, "predictions"),
    error: (text) => toast(text, "warning"),
  });
  try {  // a remembered location must still be inside Nepal
    const l = state.location;
    const found = await api(`/api/locations/resolve?lat=${l.latitude}&lon=${l.longitude}`);
    if (!found.inside_nepal) state.location = DEFAULT_LOCATION;
  } catch { state.location = DEFAULT_LOCATION; }
  showLocation();
  route();
  loadCurrent(); loadForecast(); loadPrediction();
  loadAlerts(); loadNotifications(); loadMap();
}
init();
