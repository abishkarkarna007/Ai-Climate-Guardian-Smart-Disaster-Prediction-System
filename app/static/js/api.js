"use strict";

/* Small fetch wrapper: adds the CSRF token and unwraps the JSON envelope. */
async function api(path, options = {}) {
  const init = { method: options.method || "GET", headers: { Accept: "application/json" }, credentials: "same-origin" };
  if (init.method !== "GET") {
    init.headers["X-CSRFToken"] = document.querySelector('meta[name="csrf-token"]').content;
    init.headers["Content-Type"] = "application/json";
    init.body = JSON.stringify(options.body || {});
  }
  const response = await fetch(path, init);
  let payload = null;
  try { payload = await response.json(); } catch { /* non-JSON error page */ }
  if (response.status === 401 && !path.startsWith("/api/auth/")) window.location.href = "/login";
  if (!response.ok || !payload || !payload.success) {
    throw new Error((payload && payload.error) || `Request failed (${response.status})`);
  }
  return payload.data;
}

/* All server and third-party text must pass through this before innerHTML. */
function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function safeUrl(value) {
  return /^https:\/\//i.test(value || "") ? esc(value) : "#";
}
