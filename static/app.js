"use strict";

const LOCAL = window.LOCAL_MODE === true;
const MAX_POINTS = 20;          // chart never holds more than this
const REFRESH_MS = 15000;       // auto-refresh interval (local mode)
const MAX_BACKOFF_MS = 60000;

let historyChart = null;
let refreshInProgress = false;
let refreshTimer = null;
let failures = 0;

const $ = (id) => document.getElementById(id);

function showValue(id, value, suffix = "") {
  const el = $(id);
  if (el) el.textContent = value === null || value === undefined ? "--" : value + suffix;
}

function setStatus(message, active = false) {
  const el = $("statusText");
  if (el) el.textContent = message;
  const dot = document.querySelector(".live-dot");
  if (dot) dot.style.background = active ? "#20b982" : "#d49a32";
}

// Always returns parsed JSON or throws a readable Error (never chokes on HTML error pages).
async function api(path, options = {}, timeoutMs = 25000) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, { ...options, signal: controller.signal, cache: "no-store" });
    const text = await response.text();
    let data = null;
    try { data = JSON.parse(text); } catch (_) { /* not JSON */ }
    if (!response.ok) throw new Error((data && data.message) || `Request failed (${response.status})`);
    if (data === null) throw new Error("Server returned an unexpected response.");
    return data;
  } finally {
    clearTimeout(timer);
  }
}

/* ---------------- Chart ---------------- */

function toSeries(rows) {
  const recent = Array.isArray(rows) ? rows.slice(-MAX_POINTS) : [];
  return {
    labels: recent.map((row) => {
      const value = row.time || row.recorded_at || "";
      return value.includes(" ") ? value.split(" ").pop() : value;
    }),
    signals: recent.map((row) => (row.signal == null ? null : Number(row.signal))),
    latencies: recent.map((row) => (row.latency == null ? null : Number(row.latency))),
  };
}

function renderHistory(rows) {
  const canvas = $("historyChart");
  if (!canvas) return;
  if (typeof Chart === "undefined") {
    const wrap = canvas.parentElement;
    if (wrap && !wrap.dataset.noChart) {
      wrap.dataset.noChart = "1";
      wrap.textContent = "Chart library could not be loaded. Check your internet connection and reload.";
    }
    return;
  }
  const { labels, signals, latencies } = toSeries(rows);

  if (!historyChart) {
    historyChart = new Chart(canvas, {
      type: "line",
      data: {
        labels,
        datasets: [
          { label: "Signal (%)", data: signals, borderColor: "#25b989", backgroundColor: "rgba(37,185,137,.08)", yAxisID: "y", spanGaps: true, tension: 0.25, pointRadius: 2, pointHoverRadius: 4, borderWidth: 2 },
          { label: "Latency (ms)", data: latencies, borderColor: "#356df3", backgroundColor: "rgba(53,109,243,.06)", yAxisID: "y1", spanGaps: true, tension: 0.25, pointRadius: 2, pointHoverRadius: 4, borderWidth: 2 },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        resizeDelay: 150,
        animation: false,
        interaction: { intersect: false, mode: "index" },
        plugins: { legend: { labels: { boxWidth: 8, usePointStyle: true, font: { size: 10 } } } },
        scales: {
          x: { ticks: { font: { size: 9 }, maxTicksLimit: 8, autoSkip: true }, grid: { display: false } },
          y: { position: "left", min: 0, max: 100, title: { display: true, text: "Signal %" } },
          y1: { position: "right", beginAtZero: true, grid: { drawOnChartArea: false }, title: { display: true, text: "Latency ms" } },
        },
      },
    });
  } else {
    historyChart.data.labels = labels;
    historyChart.data.datasets[0].data = signals;
    historyChart.data.datasets[1].data = latencies;
    historyChart.update("none");
  }
}

function renderRecommendations(items) {
  const list = $("recommendations");
  list.replaceChildren();
  (items || []).forEach((tip) => {
    const li = document.createElement("li");
    li.textContent = tip;
    list.appendChild(li);
  });
}

function setSignalBar(signal) {
  const bar = $("signalBar");
  if (bar) bar.style.width = `${Math.max(0, Math.min(100, Number(signal) || 0))}%`;
}

function scoreText(score) {
  if (score == null) return "Not enough data to score";
  return score >= 80 ? "Good measured network health" : score >= 60 ? "Fair; some improvement may help" : "Poor; check the connection";
}

/* ---------------- Live mode (Windows app) ---------------- */

function scheduleNext(delay) {
  clearTimeout(refreshTimer);
  if (!LOCAL) return;
  refreshTimer = setTimeout(refreshMetrics, delay);
}

async function refreshMetrics() {
  if (refreshInProgress) return;
  if (document.hidden) { scheduleNext(REFRESH_MS); return; } // don't measure in background tabs
  refreshInProgress = true;
  clearTimeout(refreshTimer);
  const button = $("refreshBtn");
  button.disabled = true;
  setStatus("Measuring this computer…");
  try {
    const data = await api("/api/metrics", {}, 30000);
    $("ssid").textContent = data.ssid || "Unavailable";
    $("localIp").textContent = data.local_ip || "Unavailable";
    $("channel").textContent = data.channel || "Unavailable";
    $("updated").textContent = data.recorded_at || "--";
    showValue("signal", data.signal);
    showValue("latency", data.latency);
    showValue("loss", data.packet_loss);
    showValue("score", data.score);
    setSignalBar(data.signal);
    $("scoreLabel").textContent = scoreText(data.score);
    renderRecommendations(data.recommendations);
    renderHistory(await api("/api/history"));
    failures = 0;
    setStatus(`Monitoring active · auto-refresh every ${REFRESH_MS / 1000}s`, true);
  } catch (error) {
    failures += 1;
    setStatus(error.name === "AbortError" ? "Measurement timed out — retrying" : "Could not collect metrics — retrying");
    $("scoreLabel").textContent = error.name === "AbortError" ? "The measurement took too long." : (error.message || "Check that the local app window is still open.");
  } finally {
    button.disabled = false;
    refreshInProgress = false;
    scheduleNext(Math.min(MAX_BACKOFF_MS, REFRESH_MS * Math.pow(2, Math.min(failures, 2))));
  }
}

async function runSpeedTest() {
  const button = $("speedBtn");
  const message = $("speedMessage");
  button.disabled = true;
  button.textContent = "Testing…";
  message.textContent = "Testing may take 20–60 seconds. Please wait.";
  try {
    const data = await api("/api/speedtest", { method: "POST" }, 120000);
    showValue("download", data.download);
    showValue("upload", data.upload);
    message.textContent = data.note || "Speed test completed on this computer.";
  } catch (error) {
    message.textContent = error.name === "AbortError" ? "Speed test timed out. Please try again." : (error.message || "Speed test failed. Please try again.");
  } finally {
    button.disabled = false;
    button.textContent = "Run speed test";
  }
}

/* ---------------- Preview mode (public Render site) ---------------- */

function sampleRows() {
  const signal = [78, 80, 79, 76, 74, 77, 81, 82, 80, 78, 75, 73, 76, 79, 80, 82, 81, 79, 77, 78];
  const latency = [24, 22, 26, 31, 38, 29, 23, 21, 25, 27, 35, 41, 30, 24, 22, 20, 23, 26, 28, 25];
  return signal.map((s, i) => ({ time: `2026-01-01 10:${String(i * 3).padStart(2, "0")}:00`, signal: s, latency: latency[i] }));
}

function showPreview() {
  setStatus("Preview mode · sample data");
  $("refreshBtn").style.display = "none";
  $("ssid").textContent = "Sample network";
  $("localIp").textContent = "Not available in preview";
  $("channel").textContent = "--";
  $("updated").textContent = "Sample data";
  showValue("signal", 78);
  showValue("latency", 25);
  showValue("loss", 0);
  showValue("score", 95);
  setSignalBar(78);
  $("scoreLabel").textContent = "Sample values only";
  renderRecommendations(["This is a preview. Download the Windows app to measure your own Wi-Fi."]);
  const tag = document.querySelector(".chart-tag");
  if (tag) tag.textContent = "SAMPLE DATA";
  renderHistory(sampleRows());
  const speedBtn = $("speedBtn");
  speedBtn.disabled = true;
  $("speedMessage").innerHTML = 'Speed tests run in the <a href="/download-agent">Windows app</a>.';
}

/* ---------------- Boot ---------------- */

document.addEventListener("visibilitychange", () => {
  if (LOCAL && !document.hidden && !refreshInProgress) scheduleNext(300);
});

window.addEventListener("pagehide", () => {
  clearTimeout(refreshTimer);
  if (historyChart) { historyChart.destroy(); historyChart = null; }
});

if (LOCAL) {
  $("refreshBtn").addEventListener("click", refreshMetrics);
  $("speedBtn").addEventListener("click", runSpeedTest);
  refreshMetrics();
} else {
  showPreview();
}
