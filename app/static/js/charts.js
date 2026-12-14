/* Chart.js helpers shared by the teacher and student dashboards */
var CHART_COLORS = { present: "#0f766e", absent: "#e11d48", warn: "#d97706", grid: "#e5e7eb", text: "#475569", line: "#334155" };

function barColor(value, threshold) {
  if (value >= threshold) return CHART_COLORS.present;
  return value >= threshold - 10 ? CHART_COLORS.warn : CHART_COLORS.absent;
}

/* Bar chart of attendance % per subject, with a dashed line for the minimum required % */
function renderSubjectBar(canvasId, labels, values, threshold, fullLabels) {
  var el = document.getElementById(canvasId);
  if (!el) return;
  new Chart(el, {
    data: {
      labels: labels,
      datasets: [
        { type: "bar", label: "Attendance %", data: values, borderRadius: 6, maxBarThickness: 46,
          backgroundColor: values.map(function (v) { return barColor(v, threshold); }) },
        { type: "line", label: "Minimum " + threshold + "%", data: labels.map(function () { return threshold; }),
          borderColor: CHART_COLORS.line, borderDash: [6, 5], borderWidth: 1.5, pointRadius: 0, fill: false }
      ]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      scales: {
        y: { min: 0, max: 100, grid: { color: CHART_COLORS.grid }, ticks: { color: CHART_COLORS.text, callback: function (v) { return v + "%"; } } },
        x: { grid: { display: false }, ticks: { color: CHART_COLORS.text } }
      },
      plugins: {
        legend: { labels: { color: CHART_COLORS.text, usePointStyle: true, boxWidth: 8 } },
        tooltip: { callbacks: {
          title: function (items) { return fullLabels ? fullLabels[items[0].dataIndex] : items[0].label; },
          label: function (ctx) { return ctx.dataset.label + ": " + ctx.parsed.y + "%"; }
        } }
      }
    }
  });
}

/* Doughnut: present vs absent */
function renderDoughnut(canvasId, present, absent) {
  var el = document.getElementById(canvasId);
  if (!el) return;
  new Chart(el, {
    type: "doughnut",
    data: { labels: ["Present", "Absent"], datasets: [{ data: [present, absent],
      backgroundColor: [CHART_COLORS.present, CHART_COLORS.absent], borderWidth: 0 }] },
    options: {
      responsive: true, maintainAspectRatio: false, cutout: "68%",
      plugins: { legend: { position: "bottom", labels: { color: CHART_COLORS.text, usePointStyle: true } } }
    }
  });
}

/* Line chart of attendance % over time */
function renderTrend(canvasId, labels, values, threshold) {
  var el = document.getElementById(canvasId);
  if (!el) return;
  new Chart(el, {
    type: "line",
    data: {
      labels: labels,
      datasets: [
        { label: "Attendance %", data: values, borderColor: CHART_COLORS.present, backgroundColor: "rgba(15,118,110,0.12)",
          fill: true, tension: 0.3, pointRadius: 3, pointBackgroundColor: CHART_COLORS.present },
        { label: "Minimum " + threshold + "%", data: labels.map(function () { return threshold; }),
          borderColor: CHART_COLORS.line, borderDash: [6, 5], borderWidth: 1.5, pointRadius: 0, fill: false }
      ]
    },
    options: {
      responsive: true, maintainAspectRatio: false,
      scales: {
        y: { min: 0, max: 100, grid: { color: CHART_COLORS.grid }, ticks: { color: CHART_COLORS.text, callback: function (v) { return v + "%"; } } },
        x: { grid: { display: false }, ticks: { color: CHART_COLORS.text } }
      },
      plugins: { legend: { labels: { color: CHART_COLORS.text, usePointStyle: true, boxWidth: 8 } } }
    }
  });
}
