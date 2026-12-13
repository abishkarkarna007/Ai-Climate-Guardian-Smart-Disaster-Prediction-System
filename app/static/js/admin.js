"use strict";

/* Administrator view. Loaded only for administrators; the API enforces the role. */
window.loadAdmin = async function loadAdmin() {
  try {
    const [stats, users, models, datasets] = await Promise.all(
      ["stats", "users", "models", "datasets"].map((name) => api(`/api/admin/${name}`)));

    $("admin-stats").innerHTML = Object.entries(stats).map(([key, value]) => `<div class="col-6 col-md-3"><div class="glass stat">
      <div class="label text-capitalize">${esc(key.replaceAll("_", " "))}</div><div class="value">${esc(value)}</div></div></div>`).join("");

    $("admin-users").innerHTML = `<table class="table table-sm align-middle"><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Status</th><th></th></tr></thead>
      <tbody>${users.map((u) => `<tr><td>${esc(u.name)}</td><td>${esc(u.email)}</td><td>${esc(u.role)}</td>
      <td>${u.active ? "Active" : "Disabled"}</td><td class="text-end">
      <button type="button" class="btn btn-sm btn-outline-light" data-user="${u.id}" data-field="role" data-value="${u.role === "admin" ? "user" : "admin"}">
        Make ${u.role === "admin" ? "user" : "admin"}</button>
      <button type="button" class="btn btn-sm btn-outline-warning" data-user="${u.id}" data-field="active" data-value="${!u.active}">
        ${u.active ? "Disable" : "Enable"}</button></td></tr>`).join("")}</tbody></table>`;

    const rows = Object.entries(models.models).map(([hazard, m]) => `<tr><td class="text-capitalize">${esc(hazard)}</td><td>${esc(m.algorithm)}</td>
      <td>${m.test.roc_auc}</td><td>${m.test.accuracy}</td><td>${m.test.precision}</td><td>${m.test.recall}</td><td>${m.test.f1}</td>
      <td class="small">TN ${m.test.confusion_matrix[0][0]} · FP ${m.test.confusion_matrix[0][1]}<br>FN ${m.test.confusion_matrix[1][0]} · TP ${m.test.confusion_matrix[1][1]}</td>
      <td class="small muted">${esc(m.label_source)}<br>${esc(m.split)}</td></tr>`).join("");
    const training = models.training;
    $("admin-models").innerHTML = (training.running ? '<div class="alert alert-info py-2">Training in progress…</div>'
      : training.last_result ? `<div class="alert alert-secondary py-2">Last retraining ${esc(training.last_result)}.</div>` : "")
      + `<table class="table table-sm"><thead><tr><th>Hazard</th><th>Algorithm</th><th>ROC-AUC</th><th>Accuracy</th><th>Precision</th>
      <th>Recall</th><th>F1</th><th>Confusion</th><th>Labels / split</th></tr></thead><tbody>${rows}</tbody></table>`;
    $("retrain").disabled = training.running;

    $("admin-datasets").innerHTML = datasets.map((d) => `<div class="d-flex justify-content-between small mb-1">
      <span>${esc(d.name)}</span><span class="muted">${d.size_kb} KB</span></div>`).join("");
  } catch (error) { toast(error.message, "danger"); }
};

$("admin-users").addEventListener("click", async (event) => {
  const { user, field, value } = event.target.dataset;
  if (!user) return;
  try {
    await api(`/api/admin/users/${user}`, { method: "PATCH", body: { [field]: field === "active" ? value === "true" : value } });
    window.loadAdmin();
  } catch (error) { toast(error.message, "danger"); }
});

$("retrain").addEventListener("click", async () => {
  try {
    await api("/api/admin/models/retrain", { method: "POST" });
    toast("Retraining started. Reopen this page in a few minutes.", "success");
    window.loadAdmin();
  } catch (error) { toast(error.message, "danger"); }
});

if (currentView() === "admin") window.loadAdmin();
