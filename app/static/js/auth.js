"use strict";

document.getElementById("auth-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const box = document.getElementById("auth-error");
  box.classList.add("d-none");
  try {
    await api(`/api/auth/${form.dataset.mode}`, { method: "POST", body: Object.fromEntries(new FormData(form)) });
    window.location.href = "/";
  } catch (error) {
    box.textContent = error.message;
    box.classList.remove("d-none");
  }
});
