"use strict";

/* Dashboard controller: routing, selected location and every non-admin view. */
const $ = (id) => document.getElementById(id);
const state = {
  location: { name: "Chennai", country: "India", latitude: 13.08, longitude: 80.27 },
  report: null,
  history: null,
};
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

try {
  const saved = JSON.parse(localStorage.getItem("location"));
  if (saved && Number.isFinite(saved.latitude) && Number.isFinite(saved.longitude)) state.location = saved;
} catch { /* ignore a corrupt value */ }

const query = () => new URLSearchParams({
  lat: state.location.latitude, lon: state.location.longitude,
  name: state.location.name, country: state.location.country || "",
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

const badge = (level) => `<span class="level lv-${esc(level)}">${esc(level)}</span>`;
const when = (value) => (value ? new Date(value).toLocaleString() : "–");

/* ---------- Weather ---------- */
function conditionsHtml(w) {
  const air = w.air_quality ? `${Math.round(w.air_quality.us_aqi)} AQI` : "Unavailable";
  const metrics = [
    ["Temperature", `${w.temperature} °C`], ["Humidity", `${w.humidity} %`], ["Rainfall", `${w.rainfall} mm`],
    ["Wind speed", `${w.wind_speed} km/h`], ["Pressure", `${Math.round(w.pressure)} hPa`], ["Air quality (US)", air],
  ];
  return `<div class="h5">${esc(w.conditions)}</div><div class="metric-grid">${metrics.map(([label, value]) =>
    `<div class="metric"><div class="label">${label}</div><div class="value">${esc(value)}</div></div>`).join("")}</div>
    <div class="muted small mt-2">${esc(w.data_kind)} · ${esc(w.source)}${w.fallback ? " (fallback: OpenWeatherMap unavailable)" : ""}
    · retrieved ${when(w.fetched_at)}${w.stale ? ' · <span class="text-warning">source unreachable, showing cached data</span>' : ""}</div>`;
}

async function loadCurrent() {
  try {
    const w = await api(`/api/weather/current?${query()}`);
    $("overview-weather").innerHTML = $("weather-current").innerHTML = conditionsHtml(w);
    $("overview-weather-source").textContent = $("weather-source").textContent = w.source;
    $("stat-temp").textContent = `${w.temperature.toFixed(1)}°C`;
    $("stat-temp-note").textContent = w.conditions;
  } catch (error) {
    fail("overview-weather", error); fail("weather-current", error);
    $("stat-temp").textContent = "–"; $("stat-temp-note").textContent = "Unavailable";
  }
}

async function loadForecast() {
  try {
    const f = await api(`/api/weather/forecast?${query()}`);
    $("weather-forecast").innerHTML = `<table class="table table-sm"><thead><tr><th>Date</th><th>Conditions</th><th>Max / min</th>
      <th>Rain</th><th>Rain chance</th><th>Max wind</th></tr></thead><tbody>${f.days.map((d) => `<tr><td>${esc(d.date)}</td>
      <td>${esc(d.conditions)}</td><td>${esc(d.temp_max)} / ${esc(d.temp_min)} °C</td><td>${esc(d.rainfall)} mm</td>
      <td>${esc(d.rain_probability ?? "–")} %</td><td>${esc(d.wind_max)} km/h</td></tr>`).join("")}</tbody></table>`;
    const labels = f.days.map((d) => d.date.slice(5));
    Charts.draw("forecast-temp", "line", labels, [
      Charts.line("Max", f.days.map((d) => d.temp_max), Charts.ORANGE), Charts.line("Min", f.days.map((d) => d.temp_min))]);
    Charts.draw("forecast-rain", "bar", labels, [Charts.bar("Rainfall (mm)", f.days.map((d) => d.rainfall))]);
  } catch (error) { fail("weather-forecast", error); }
}

/* ---------- Predictions ---------- */
function hazardCard(p) {
  const factors = p.factors.map((f) => `<li>${esc(f.label)}: <strong>${esc(f.value)} ${esc(f.unit)}</strong>
    <span class="muted">(typical ${esc(f.typical)}) ${f.effect > 0 ? "raises" : "lowers"} the score by ${Math.abs(f.effect).toFixed(2)}</span></li>`).join("");
  const model = p.model
    ? `<div class="muted small">${esc(p.model.algorithm)} · test ROC-AUC ${esc(p.model.roc_auc)}<br>Predicts: ${esc(p.model.predicts)}<br>
       Labels: ${esc(p.model.labels)}<br>${esc(p.model.score_meaning)}</div>`
    : '<div class="muted small">Rule-based fallback</div>';
  return `<div class="col-md-6 col-xxl-4"><div class="card hazard-card edge-${esc(p.level)}"><div class="card-body">
    <div class="d-flex justify-content-between align-items-center mb-2"><h3 class="h6 mb-0">${esc(p.label)}</h3>${badge(p.level)}</div>
    <div class="d-flex gap-2 mb-2"><span class="tag ${p.method === "ml" ? "tag-ml" : ""}">${p.method === "ml" ? "ML estimate" : "Rule-based"}</span>
      ${p.target_date ? `<span class="tag">${esc(p.target_date)}</span>` : ""}</div>
    <div class="small">Model score: <strong>${p.score === null ? "not available" : p.score.toFixed(2)}</strong>
      · Input data: <strong>${Math.round(p.data_completeness * 100)}%</strong></div>
    ${p.missing_inputs.length ? `<div class="small text-warning">Missing: ${esc(p.missing_inputs.join(", "))}</div>` : ""}
    ${factors ? `<div class="small mt-2">Why this score</div><ul class="small mb-2">${factors}</ul>` : ""}
    ${p.notes.map((n) => `<div class="small muted"><i class="bi bi-info-circle"></i> ${esc(n)}</div>`).join("")}
    <details class="small mt-2"><summary>Safety measures and evacuation</summary><ul>${p.measures.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>
      <p>${esc(p.evacuation)}</p></details>
    <details class="small"><summary>About this model</summary>${model}</details>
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
  $("prediction-meta").textContent = `Generated ${when(report.generated_at)} from ${report.data.source}`;
  $("prediction-warnings").innerHTML = report.data.warnings.map((w) => `<div class="alert alert-warning py-2">${esc(w)}</div>`).join("");
  $("prediction-cards").innerHTML = report.predictions.map(hazardCard).join("");

  const select = $("daily-hazard");
  const previous = select.value;
  select.innerHTML = report.predictions.map((p) => `<option value="${esc(p.hazard)}">${esc(p.label)}</option>`).join("");
  if (previous) select.value = previous;
  drawDaily();

  $("overview-risks").innerHTML = report.predictions.map((p) => `<div class="risk-row"><span>${esc(p.label)}</span>
    <div class="meter" title="Position on the Low to Critical scale"><span style="width:0" data-width="${Math.round((p.risk_fraction ?? 0) * 100)}"
    class="lv-${esc(p.level)}"></span></div>${badge(p.level)}</div>`).join("")
    + '<div class="muted small mt-2">Bar shows position between Low and Critical, not a real-world probability.</div>';
  requestAnimationFrame(() => $("overview-risks").querySelectorAll("[data-width]").forEach((bar) => { bar.style.width = `${bar.dataset.width}%`; }));

  const order = ["Low", "Moderate", "High", "Critical"];
  const top = [...report.predictions].filter((p) => order.includes(p.level))
    .sort((a, b) => (b.risk_fraction ?? 0) - (a.risk_fraction ?? 0)).slice(0, 2);
  $("overview-advice").innerHTML = top.map((p) => `<div class="mb-2"><div>${esc(p.label)} ${badge(p.level)}</div>
    <ul class="small mb-1">${p.measures.slice(0, 3).map((m) => `<li>${esc(m)}</li>`).join("")}</ul></div>`).join("")
    || '<span class="muted">No assessment available.</span>';
}

async function loadPrediction() {
  const requested = query();
  $("run-prediction").disabled = true;
  $("prediction-cards").innerHTML = '<div class="col-12 muted">Analysing live weather, river flow and climatology…</div>';
  $("overview-risks").textContent = "Analysing…";
  try {
    const report = await api("/api/disasters/predict", {
      method: "POST",
      body: { lat: state.location.latitude, lon: state.location.longitude, name: state.location.name,
              country: state.location.country, language: $("language").value },
    });
    if (requested === query()) renderReport(report);  // ignore answers for a previous location
  } catch (error) {
    fail("prediction-cards", error); fail("overview-risks", error); fail("overview-advice", error);
    $("stat-index").textContent = "–";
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
    const data = await api("/api/user/notifications");
    $("unread").textContent = data.unread;
    $("unread").classList.toggle("d-none", !data.unread);
    $("notification-list").innerHTML = data.items.map((n) => `<div class="small mb-2">
      <span class="${n.read ? "muted" : "fw-bold"}">${esc(n.alert.title)}</span><br><span class="muted">${when(n.created_at)}
      ${n.email_status ? ` · email ${esc(n.email_status.replace("_", " "))}` : ""}
      ${n.sms_status ? ` · SMS ${esc(n.sms_status.replace("_", " "))}` : ""}</span></div>`).join("")
      || '<span class="muted">Follow a location to receive notifications.</span>';
  } catch (error) { fail("notification-list", error); }
}

async function loadMap() {
  try {
    await RiskMap.load();
    const risk = RiskMap.data().risk;
    const high = risk.filter((r) => Object.values(r.hazards).some((h) => ["High", "Critical"].includes(h.level)));
    $("stat-regions").textContent = risk.length ? high.length : "–";
    $("stat-regions-note").textContent = risk.length ? `of ${risk.length} monitored locations` : "First scan in progress";
  } catch (error) { fail("map-status", error); $("stat-regions").textContent = "–"; }
}

/* ---------- Analytics ---------- */
async function loadHistory() {
  const years = $("years").value;
  const key = `${query()}&years=${years}`;
  if (state.history === key) return;
  $("analytics-meta").textContent = "Loading historical archive…";
  try {
    const h = await api(`/api/analytics/historical?${key}`);
    state.history = key;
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
  } catch (error) { $("analytics-meta").textContent = error.message; }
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
    <span>${esc(s.name)} <span class="muted small">${esc(s.country)}</span></span>
    <button type="button" class="btn btn-sm btn-outline-danger" data-unsubscribe="${s.subscription_id}">Remove</button></div>`).join("")
    || '<span class="muted">You are not following any location yet.</span>';
}

/* ---------- Location and routing ---------- */
function selectLocation(location, go) {
  state.location = location;
  state.history = null;
  localStorage.setItem("location", JSON.stringify(location));
  $("search-results").innerHTML = "";
  $("location-search").value = "";
  showLocation();
  refreshLocation();
  if (go) window.location.hash = go;
}

function showLocation() {
  const l = state.location;
  $("location-name").textContent = l.country ? `${l.name}, ${l.country}` : l.name;
  $("location-coords").textContent = `${l.latitude.toFixed(2)}, ${l.longitude.toFixed(2)}`;
  $("download-report").href = `/api/disasters/report?${query()}`;
}

function refreshLocation() {
  loadCurrent(); loadForecast(); loadPrediction(); loadHistory();
}

const currentView = () => {
  const name = window.location.hash.slice(1) || "overview";
  return document.querySelector(`[data-section="${CSS.escape(name)}"]`) ? name : "overview";
};

function route() {
  const view = currentView();
  document.querySelectorAll("[data-section]").forEach((s) => { s.hidden = s.dataset.section !== view; });
  document.querySelectorAll("[data-view]").forEach((a) => a.classList.toggle("active", a.dataset.view === view));
  $("sidebar").classList.remove("open");
  if (view === "overview" || view === "map") RiskMap.show(view, assessMapPoint);
  if (view === "analytics") { loadHistory(); loadOverviewStats(); }
  if (view === "alerts") { loadAlerts(); loadNotifications(); }
  if (view === "settings") loadSettings();
  if (view === "admin" && window.loadAdmin) window.loadAdmin();
}

function assessMapPoint(latlng, map) {
  const content = document.createElement("div");
  content.innerHTML = `<div class="mb-2">${latlng.lat.toFixed(3)}, ${latlng.lng.toFixed(3)}</div>
    <button type="button" class="btn btn-sm btn-teal">Assess this location</button>`;
  content.querySelector("button").addEventListener("click", () => {
    map.closePopup();
    selectLocation({ name: "Map point", country: "", latitude: Number(latlng.lat.toFixed(4)), longitude: Number(latlng.lng.toFixed(4)) }, "predictions");
  });
  L.popup().setLatLng(latlng).setContent(content).openOn(map);
}

let searchTimer;
$("location-search").addEventListener("input", (event) => {
  clearTimeout(searchTimer);
  const text = event.target.value.trim();
  if (text.length < 2) { $("search-results").innerHTML = ""; return; }
  searchTimer = setTimeout(async () => {
    try {
      const found = await api(`/api/locations/search?q=${encodeURIComponent(text)}`);
      $("search-results").innerHTML = "";
      for (const item of found) {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "list-group-item list-group-item-action";
        button.textContent = [item.name, item.region, item.country].filter(Boolean).join(", ");
        button.addEventListener("click", () => selectLocation(
          { name: item.name, country: item.country, latitude: item.latitude, longitude: item.longitude }));
        $("search-results").append(button);
      }
      if (!found.length) $("search-results").innerHTML = '<div class="list-group-item">No matching place.</div>';
    } catch (error) { toast(error.message, "warning"); }
  }, 350);
});

$("use-gps").addEventListener("click", () => navigator.geolocation?.getCurrentPosition(
  (position) => selectLocation({ name: "My location", country: "",
    latitude: Number(position.coords.latitude.toFixed(4)), longitude: Number(position.coords.longitude.toFixed(4)) }),
  () => toast("Location access was not granted.", "warning")));

$("subscribe").addEventListener("click", async () => {
  try {
    const l = state.location;
    await api("/api/user/subscriptions", { method: "POST", body: { lat: l.latitude, lon: l.longitude, name: l.name, country: l.country } });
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
showLocation();
route();
refreshLocation();
loadAlerts();
loadNotifications();
loadMap();
