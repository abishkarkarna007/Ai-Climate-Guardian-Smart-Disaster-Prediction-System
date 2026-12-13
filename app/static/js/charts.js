"use strict";

/* Chart.js helpers. One y-axis per chart; series colours are fixed. */
const Charts = (() => {
  const BLUE = "#d4af37";
  const ORANGE = "#f7f5ef";
  const LEVEL = { Low: "#2eb872", Moderate: "#f2c230", High: "#f5802a", Critical: "#ef4444", Unknown: "#6b6b6b" };
  const registry = {};

  Chart.defaults.color = "#a8a49a";
  Chart.defaults.animation.duration = 250;
  Chart.defaults.borderColor = "rgba(212,175,55,.12)";
  Chart.defaults.maintainAspectRatio = false;

  function draw(id, type, labels, datasets, extra = {}) {
    registry[id]?.destroy();
    const canvas = document.getElementById(id);
    if (!canvas) return;
    registry[id] = new Chart(canvas, {
      type,
      data: { labels, datasets },
      options: {
        interaction: { mode: "index", intersect: false },
        plugins: { legend: { display: datasets.length > 1 }, ...(extra.plugins || {}) },
        scales: extra.scales || { x: { grid: { display: false } }, y: { beginAtZero: type === "bar" } },
        ...(extra.options || {}),
      },
    });
  }

  const line = (label, data, color = BLUE) =>
    ({ label, data, borderColor: color, backgroundColor: color, borderWidth: 2, pointRadius: 2, pointHoverRadius: 5, tension: 0.25 });
  const bar = (label, data, color = BLUE) =>
    ({ label, data, backgroundColor: color, borderRadius: 4, maxBarThickness: 28 });

  return { draw, line, bar, BLUE, ORANGE, LEVEL };
})();
