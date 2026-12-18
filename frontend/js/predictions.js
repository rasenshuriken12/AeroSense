/* ==========================================================================
   AeroSense — ML Prediction
   ========================================================================== */
(function () {
  "use strict";
  const { $, $$, fmt, escapeHtml, icons } = AS.utils;
  let stationsReady = false;

  async function populateStations() {
    if (stationsReady) return;
    const info = await AS.api("/stations");
    AS.state.stationsMeta = info.stations;
    AS.state.dateRange = info.date_range;
    const select = $("#pStation");
    const groups = {};
    info.stations.forEach((s) => { (groups[s.line] = groups[s.line] || []).push(s); });
    select.innerHTML = Object.entries(groups).map(([line, items]) =>
      `<optgroup label="${escapeHtml(line)} line">` +
      items.map((s) => `<option value="${escapeHtml(s.name)}">${escapeHtml(s.name)} · ${escapeHtml(s.id)}</option>`).join("") +
      `</optgroup>`).join("");
    if (!$("#pDate").value) {
      $("#pDate").value = AS.state.end || info.date_range.max;
      $("#pDate").min = info.date_range.min;
      $("#pDate").max = info.date_range.max;
    }
    stationsReady = true;
  }

  async function fillSample() {
    const station = $("#pStation").value;
    if (!station) return;
    try {
      const res = await AS.api("/observations?" + AS.qs({
        search: station, page: 1, page_size: 1, sort_by: "Timestamp_IST", sort_dir: "desc",
      }));
      const row = res.rows[0];
      if (!row) { AS.toast("No recorded observation for that station in this window", "error"); return; }
      $("#pPm25").value = row.pm25;
      $("#pPm10").value = row.pm10;
      $("#pNo2").value = row.no2;
      $("#pSo2").value = row.so2;
      $("#pNoise").value = row.noise;
      $("#pDate").value = row.date;
      $("#pHour").value = new Date(row.timestamp).getHours();
      AS.toast(`Loaded ${station} reading from ${row.date}`, "success");
    } catch (err) {
      AS.toast(err.message || "Could not load a sample", "error");
    }
  }

  function resultHtml(r) {
    const warnings = (r.warnings || []).map((w) =>
      `<div class="warn"><i data-lucide="alert-triangle"></i><span>${escapeHtml(w)}</span></div>`).join("");
    const derived = Object.entries(r.derived_inputs || {})
      .filter(([k]) => ["AQI_rolling_3", "PM25_rolling_3", "Hour"].includes(k))
      .map(([k, v]) => `<span class="chip chip--muted" title="${escapeHtml(v)}">${escapeHtml(k)} · derived</span>`).join("");

    const truth = r.ground_truth ? `
      <div class="result-compare">
        <div><span>Predicted</span><strong>${fmt(r.predicted_aqi, 1)}</strong></div>
        <div><span>Recorded</span><strong>${fmt(r.ground_truth.aqi)}</strong></div>
        <div><span>Difference</span><strong>${r.ground_truth.difference > 0 ? "+" : ""}${fmt(r.ground_truth.difference, 1)}</strong></div>
      </div>` : `
      <div class="result-compare">
        <div><span>Predicted</span><strong>${fmt(r.predicted_aqi, 1)}</strong></div>
        <div><span>Recorded</span><strong>—</strong></div>
        <div><span>Comparison</span><strong style="font-size:12px;font-weight:500">No matching observation</strong></div>
      </div>`;

    return `<div class="result-body">
      <div class="result-hero">
        <div class="result-value"><strong style="color:${AS.colorFor(r.predicted_color)}">${fmt(r.predicted_aqi, 1)}</strong><span>predicted AQI</span></div>
        <div class="result-band">
          <span class="pill" data-color="${escapeHtml(r.predicted_color)}">${escapeHtml(r.predicted_category)}</span>
          <span class="mono">${escapeHtml(r.model_name)}</span>
        </div>
      </div>
      ${truth}
      <p class="result-explain">${escapeHtml(r.explanation)}</p>
      <div class="derived-list">${derived}</div>
      ${warnings ? `<div class="warn-list">${warnings}</div>` : ""}
      <p class="note">Predicted at ${escapeHtml(r.predicted_at.replace("T", " "))} UTC · model build ${escapeHtml(r.model_version)}</p>
    </div>`;
  }

  async function loadHistory() {
    try {
      const res = await AS.api("/predictions/history?limit=10");
      const tbody = $("#historyTable tbody");
      if (!res.predictions.length) {
        tbody.innerHTML = '<tr><td colspan="5" class="empty-cell">No predictions yet</td></tr>';
        return;
      }
      tbody.innerHTML = res.predictions.map((p) => `
        <tr>
          <td class="mono">${escapeHtml(p.predicted_at.slice(11, 19))}</td>
          <td>${escapeHtml(p.station)}</td>
          <td class="mono">${escapeHtml(p.date)}</td>
          <td class="num">${fmt(p.predicted_aqi, 1)}</td>
          <td class="num">${p.actual_aqi === null || p.actual_aqi === undefined ? "—" : fmt(p.actual_aqi)}</td>
        </tr>`).join("");
    } catch (err) {
      /* history is a convenience; a failure must not break the page */
      console.warn("history unavailable", err.message);
    }
  }

  async function submit(event) {
    event.preventDefault();
    const btn = $("#predictForm button[type=submit]");
    const num = (id) => {
      const v = $(id).value;
      return v === "" ? null : Number(v);
    };
    const payload = {
      station: $("#pStation").value,
      date: $("#pDate").value,
      pm25: num("#pPm25"), pm10: num("#pPm10"), no2: num("#pNo2"),
      so2: num("#pSo2"), noise_dba: num("#pNoise"),
    };
    if (payload.hour === null && $("#pHour").value !== "") payload.hour = Number($("#pHour").value);
    if ($("#pAqiRoll").value !== "") payload.aqi_rolling_3 = Number($("#pAqiRoll").value);
    if ($("#pPmRoll").value !== "") payload.pm25_rolling_3 = Number($("#pPmRoll").value);

    const required = ["pm25", "pm10", "no2", "so2", "noise_dba"];
    const ids = { pm25: "#pPm25", pm10: "#pPm10", no2: "#pNo2", so2: "#pSo2", noise_dba: "#pNoise" };
    Object.values(ids).forEach((id) => $(id).classList.remove("is-invalid"));
    const missing = required.filter((k) => payload[k] === null || Number.isNaN(payload[k]));
    if (missing.length) {
      missing.forEach((k) => $(ids[k]).classList.add("is-invalid"));
      AS.toast("Fill every pollutant and noise field", "error");
      return;
    }

    btn.disabled = true;
    try {
      const result = await AS.api("/predict", { method: "POST", body: payload });
      $("#resultEmpty").hidden = true;
      const body = $("#resultBody");
      body.hidden = false;
      body.innerHTML = resultHtml(result);
      icons();
      loadHistory();
    } catch (err) {
      const msg = typeof err.detail === "string" ? err.detail : (err.message || "Prediction failed");
      AS.toast(msg, "error");
      if (err.status === 503 || AS.state.demo) {
        $("#resultBody").hidden = true;
        $("#resultEmpty").hidden = false;
        $("#resultEmpty").innerHTML = `<i data-lucide="plug-zap"></i>
          <h3>Model not reachable</h3>
          <p>Predictions need the FastAPI backend. Start it with
          <code>uvicorn main:app --app-dir backend</code> and reload.</p>`;
        icons();
      }
    } finally {
      btn.disabled = false;
    }
  }

  AS.views.predict = {
    async render() {
      try {
        await populateStations();
        loadHistory();
      } catch (err) {
        AS.toast(err.message || "Could not load stations", "error");
      }
    },
    init() {
      $("#predictForm").addEventListener("submit", submit);
      ["#pPm25", "#pPm10", "#pNo2", "#pSo2", "#pNoise"].forEach((id) =>
        $(id).addEventListener("input", () => $(id).classList.remove("is-invalid")));
      $("#fillSample").addEventListener("click", fillSample);
    },
  };

  document.addEventListener("DOMContentLoaded", () => AS.views.predict.init());
})();
