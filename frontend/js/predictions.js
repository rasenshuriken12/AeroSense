/* ==========================================================================
   AeroSense — Prediction workspace
   Three panels:
     est → estimate a recorded observation (Random Forest, same-day inputs)
     fc  → next-day forecast (separate chronological model)
     sc  → scenario simulator (CPCB engine, no ML)
   ========================================================================== */
(function () {
  "use strict";
  const { $, $$, fmt, shortDate, escapeHtml, icons } = AS.utils;

  const state = {
    stations: [],
    stationMeta: null,
    dateRange: null,
    panel: "est",
    est: { stationId: null, date: null, history: null, residuals: null, running: false },
    fc: { stationId: null, origin: null, history: null, result: null, info: null, running: false },
    sc: { stationId: null, date: null, history: null, base: null, values: {}, timer: null },
  };

  /* ─────────────────────────────── shared helpers */
  function stationOptions(select, keepValue) {
    const groups = {};
    state.stations.forEach((s) => { (groups[s.line] = groups[s.line] || []).push(s); });
    select.innerHTML = Object.entries(groups).map(([line, items]) =>
      `<optgroup label="${escapeHtml(line)} line">` +
      items.map((s) => `<option value="${escapeHtml(s.id)}">${escapeHtml(s.name)} · ${escapeHtml(s.id)}</option>`).join("") +
      `</optgroup>`).join("");
    if (keepValue) select.value = keepValue;
  }

  function stationLabel(s) {
    return `${escapeHtml(s.station)} <span class="mono">${escapeHtml(s.station_id || s.id)}</span> · ${escapeHtml(s.line)}`;
  }

  function obsGrid(obs) {
    const items = [
      ["AQI (recorded)", fmt(obs.aqi), "index"],
      ["PM2.5", fmt(obs.pm25, 1), "µg/m³"],
      ["PM10", fmt(obs.pm10, 1), "µg/m³"],
      ["NO2", fmt(obs.no2, 1), "µg/m³"],
      ["SO2", fmt(obs.so2, 1), "µg/m³"],
      ["Noise", fmt(obs.noise, 1), "dB(A)"],
    ];
    return items.map(([label, value, unit]) => `
      <div class="obs-item">
        <span class="obs-item__label">${escapeHtml(label)}</span>
        <span class="obs-item__value">${value} <em>${escapeHtml(unit)}</em></span>
      </div>`).join("");
  }

  function showError(emptyId, bodyId, title, body) {
    $(bodyId).hidden = true;
    const empty = $(emptyId);
    empty.hidden = false;
    empty.innerHTML = `<i data-lucide="alert-circle"></i><h3>${escapeHtml(title)}</h3><p>${escapeHtml(body)}</p>`;
    icons();
  }

  function historyTable() {
    AS.api("/predictions/history?limit=10").then((res) => {
      const tbody = $("#historyTable tbody");
      if (!res.predictions.length) {
        tbody.innerHTML = '<tr><td colspan="6" class="empty-cell">No predictions yet</td></tr>';
        return;
      }
      tbody.innerHTML = res.predictions.map((p) => `
        <tr>
          <td class="mono">${escapeHtml(p.predicted_at.slice(11, 19))}</td>
          <td>${escapeHtml(p.station)}</td>
          <td class="mono">${escapeHtml(p.date)}</td>
          <td class="num">${fmt(p.predicted_aqi, 1)}</td>
          <td class="num">${p.actual_aqi == null ? "—" : fmt(p.actual_aqi)}</td>
          <td class="num">${p.absolute_error == null ? "—" : fmt(p.absolute_error, 1)}</td>
        </tr>`).join("");
    }).catch((err) => console.warn("history unavailable", err.message));
  }

  /* ═════════════════════════════ A. ESTIMATION */
  const est = {
    async loadHistory(stationId) {
      state.est.stationId = stationId;
      $("#estMeta").textContent = "Loading station history…";
      const hist = await AS.api(`/stations/${encodeURIComponent(stationId)}/history`);
      state.est.history = hist;

      const predictable = hist.observations.filter((o) => o.predictable);
      $("#estDate").innerHTML = hist.observations.map((o) =>
        `<option value="${o.date}"${o.predictable ? "" : " disabled"}>${o.date}` +
        `${o.predictable ? "" : " — no prior day for the lag"}</option>`).join("");
      state.est.date = predictable.length ? predictable[predictable.length - 1].date : hist.date_max;
      $("#estDate").value = state.est.date;

      $("#estTrendChip").textContent = `${hist.count} observations`;
      $("#estTrendCaption").textContent =
        `${hist.station} (${hist.station_id}) · ${shortDate(hist.date_min)} – ${shortDate(hist.date_max)}`;
      this.renderObservation();
      this.renderTrend();
      this.renderSparks();
      return hist;
    },

    observation() {
      const h = state.est.history;
      return h ? h.observations.find((o) => o.date === state.est.date) : null;
    },

    renderObservation() {
      const obs = this.observation();
      if (!obs) { $("#estObservation").innerHTML = ""; return; }
      $("#estObservation").innerHTML = obsGrid(obs);
      $("#estMeta").innerHTML =
        `Recorded ${escapeHtml(obs.timestamp.replace("T", " "))} IST · ` +
        `<span class="pill" data-color="${escapeHtml(obs.aqi_color)}">${escapeHtml(obs.aqi_category)}</span> · ` +
        `one reading for the day at this station's own reporting time`;
    },

    renderTrend() {
      const h = state.est.history;
      if (!h) return;
      const obs = h.observations;
      const sel = this.observation();
      AS.chart("estTrend", {
        type: "line",
        data: {
          labels: obs.map((o) => shortDate(o.date)),
          datasets: [
            { label: "Recorded AQI", data: obs.map((o) => o.aqi), borderColor: "#177D65",
              borderWidth: 2, pointRadius: 0, pointHoverRadius: 3, tension: 0.28, fill: true,
              backgroundColor: (ctx) => AS.gradient(ctx.chart.ctx, "#177D65") },
            { label: "Selected", type: "scatter",
              data: sel ? [{ x: shortDate(sel.date), y: sel.aqi }] : [],
              backgroundColor: "#B7791F", borderColor: "#fff", borderWidth: 2, pointRadius: 6 },
          ],
        },
        options: {
          plugins: { tooltip: { callbacks: {
            label: (c) => c.dataset.type === "scatter" ? `selected · AQI ${fmt(c.parsed.y)}`
              : `AQI ${fmt(c.parsed.y)} · ${escapeHtml(obs[c.dataIndex].aqi_category)}`,
          } } },
          scales: {
            x: { grid: { display: false }, ticks: { maxTicksLimit: 8 } },
            y: { grid: { color: "#EDF1EE" }, title: { display: true, text: "AQI", font: { size: 10 } } },
          },
          interaction: { intersect: false, mode: "nearest" },
        },
      });
    },

    renderSparks() {
      const obs = state.est.history ? state.est.history.observations : [];
      [["sparkPM25", "pm25", "#177D65"], ["sparkPM10", "pm10", "#3F7F6B"],
       ["sparkNO2", "no2", "#B7791F"], ["sparkSO2", "so2", "#7C4D9E"]].forEach(([id, key, color]) => {
        AS.chart(id, {
          type: "line",
          data: { labels: obs.map((o) => o.date),
            datasets: [{ data: obs.map((o) => o[key]), borderColor: color, borderWidth: 1.6,
              pointRadius: 0, tension: 0.25 }] },
          options: {
            plugins: { legend: { display: false }, tooltip: { callbacks: {
              title: (items) => obs[items[0].dataIndex].date,
              label: (c) => `${fmt(c.parsed.y, 1)} µg/m³`,
            } } },
            scales: { x: { display: false }, y: { display: false } },
          },
        });
      });
    },

    async loadResiduals(stationId) {
      try {
        const res = await AS.api(`/model/residuals?station=${encodeURIComponent(stationId)}`);
        state.est.residuals = res;
        this.renderFit();
        this.renderError();
      } catch (err) {
        state.est.residuals = null;
        $("#estFitChip").textContent = "unavailable";
        $("#estErrorNote").textContent = err.message || "Could not load residuals.";
      }
    },

    renderFit() {
      const res = state.est.residuals;
      if (!res) return;
      const pts = res.points;
      const lo = Math.min(...pts.map((p) => Math.min(p.actual, p.predicted)));
      const hi = Math.max(...pts.map((p) => Math.max(p.actual, p.predicted)));
      $("#estFitChip").textContent = `MAE ${fmt(res.summary.mae_in_sample, 2)} · in-sample`;
      AS.chart("estFit", {
        type: "scatter",
        data: { datasets: [
          { label: "Observations", data: pts.map((p) => ({ x: p.actual, y: p.predicted })),
            backgroundColor: "#177D65", pointRadius: 3, pointHoverRadius: 5 },
          { type: "line", data: [{ x: lo, y: lo }, { x: hi, y: hi }], borderColor: "#B7791F",
            borderWidth: 1.5, borderDash: [5, 4], pointRadius: 0, fill: false },
        ] },
        options: {
          plugins: { tooltip: { callbacks: {
            label: (c) => c.dataset.type === "line" ? ""
              : `actual ${fmt(c.parsed.x)} · predicted ${fmt(c.parsed.y, 1)}`,
          } } },
          scales: {
            x: { title: { display: true, text: "Recorded AQI", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
            y: { title: { display: true, text: "Estimated AQI", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
          },
        },
      });
    },

    renderError() {
      const res = state.est.residuals;
      if (!res) return;
      const errors = res.points.map((p) => p.error);
      const lo = Math.min(...errors), hi = Math.max(...errors);
      const span = Math.max(1, hi - lo), bins = 15, step = span / bins;
      const counts = new Array(bins).fill(0);
      errors.forEach((e) => {
        const idx = Math.min(bins - 1, Math.max(0, Math.floor((e - lo) / step)));
        counts[idx] += 1;
      });
      const labels = counts.map((_, i) => (lo + step * i).toFixed(1));
      AS.chart("estError", {
        type: "bar",
        data: { labels, datasets: [{ data: counts, backgroundColor: counts.map((_, i) => {
          const mid = lo + step * (i + 0.5);
          return Math.abs(mid) <= 1 ? "#3E8E5A" : Math.abs(mid) <= 5 ? "#A6C96A" : "#C0503C";
        }), borderRadius: 3, barPercentage: 0.95, categoryPercentage: 0.98 }] },
        options: {
          plugins: { tooltip: { callbacks: {
            title: (items) => `error ${labels[items[0].dataIndex]}`,
            label: (c) => `${fmt(c.parsed.y)} observations`,
          } } },
          scales: {
            x: { grid: { display: false }, title: { display: true, text: "Estimated − recorded AQI", font: { size: 10 } },
                 ticks: { maxTicksLimit: 8, font: { size: 9 } } },
            y: { grid: { color: "#EDF1EE" }, title: { display: true, text: "Observations", font: { size: 10 } } },
          },
        },
      });
      const s = res.summary;
      $("#estErrorNote").textContent =
        `${res.n} observations fitted in-sample (MAE ${fmt(s.mae_in_sample, 2)}, RMSE ${fmt(s.rmse_in_sample, 2)}, ` +
        `worst ${fmt(s.max_absolute_error, 1)}). ${res.caveat}` +
        (res.excluded_dates.length ? ` Excluded: ${res.excluded_dates.join(", ")}.` : "");
    },

    async renderComparison() {
      try {
        const data = await AS.api("/air-quality?pollutant=PM25");
        const rows = data.aqi_station_ranking || [];
        AS.chart("estCompare", {
          type: "bar",
          data: {
            labels: rows.map((r) => `${r.station} (${r.id})`),
            datasets: [{ data: rows.map((r) => r.value),
              backgroundColor: rows.map((r) => r.id === state.est.stationId ? "#B7791F" : "#A9BDB3"),
              borderRadius: 3, barPercentage: 0.8 }],
          },
          options: {
            plugins: { tooltip: { callbacks: {
              label: (c) => `mean AQI ${fmt(c.parsed.y, 1)} · ${rows[c.dataIndex].n} obs`,
            } } },
            scales: {
              x: { grid: { display: false }, ticks: { font: { size: 9 }, maxRotation: 60, minRotation: 45 } },
              y: { grid: { color: "#EDF1EE" }, title: { display: true, text: "Mean AQI", font: { size: 10 } } },
            },
          },
        });
      } catch (err) {
        console.warn("station comparison unavailable", err.message);
      }
    },

    renderResult(r) {
      const obs = r.observation;
      const err = r.absolute_error;
      const cls = err <= 5 ? "is-good" : err <= 15 ? "is-mid" : "is-poor";
      const warnings = (r.warnings || []).map((w) =>
        `<div class="warn"><i data-lucide="alert-triangle"></i><span>${escapeHtml(w)}</span></div>`).join("");
      return `<div class="result-body">
        <div class="result-hero">
          <div class="result-value"><strong style="color:${AS.colorFor(r.predicted_color)}">${fmt(r.predicted_aqi, 1)}</strong>
            <span>estimated AQI</span></div>
          <div class="result-band">
            <span class="pill" data-color="${escapeHtml(r.predicted_color)}">${escapeHtml(r.predicted_category)}</span>
            <span class="mono">${escapeHtml(r.model_name)}</span>
          </div>
        </div>
        <div class="result-compare result-compare--4">
          <div><span>Recorded</span><strong>${fmt(obs.aqi)}</strong></div>
          <div><span>Estimated</span><strong>${fmt(r.predicted_aqi, 1)}</strong></div>
          <div><span>Absolute error</span><strong class="err ${cls}">${fmt(err, 1)}</strong></div>
          <div><span>Signed error</span><strong>${r.signed_error > 0 ? "+" : ""}${fmt(r.signed_error, 1)}</strong></div>
        </div>
        <p class="result-explain">${escapeHtml(r.task_note)}</p>
        <div class="derived-list">
          <span class="chip chip--muted">${stationLabel(r)}</span>
          <span class="chip chip--muted">${escapeHtml(obs.timestamp.replace("T", " "))} IST</span>
          <span class="chip chip--muted">AQI_rolling_3 = ${fmt(r.inputs.AQI_rolling_3, 2)}</span>
        </div>
        ${warnings ? `<div class="warn-list">${warnings}</div>` : ""}
        <p class="note">Estimated at ${escapeHtml(r.predicted_at.replace("T", " "))} UTC · model build ${escapeHtml(r.model_version)}</p>
      </div>`;
    },

    async run() {
      if (state.est.running || !state.est.stationId || !state.est.date) return;
      const btn = $("#estRun");
      state.est.running = true;
      btn.disabled = true;
      try {
        const r = await AS.api("/model/estimate", {
          method: "POST",
          body: { station_id: state.est.stationId, date: state.est.date },
        });
        $("#estEmpty").hidden = true;
        const host = $("#estResult");
        host.hidden = false;
        host.innerHTML = this.renderResult(r);
        icons();
        historyTable();
      } catch (err) {
        const detail = typeof err.detail === "string" ? err.detail : (err.message || "Estimation failed");
        showError("#estEmpty", "#estResult",
          err.status === 503 ? "Model not reachable" : "No estimate for that selection", detail);
      } finally {
        state.est.running = false;
        btn.disabled = false;
      }
    },
  };

  /* ═════════════════════════════ B. FORECAST */
  const fc = {
    async loadHistory(stationId) {
      state.fc.stationId = stationId;
      $("#fcMeta").textContent = "Loading station history…";
      const hist = await AS.api(`/stations/${encodeURIComponent(stationId)}/history`);
      state.fc.history = hist;

      const usable = hist.observations.filter((o, i) => i >= 7);
      $("#fcOrigin").innerHTML = usable.map((o) =>
        `<option value="${o.date}">${o.date}</option>`).join("");
      state.fc.origin = usable.length ? usable[usable.length - 1].date : null;
      if (state.fc.origin) $("#fcOrigin").value = state.fc.origin;
      this.renderOrigin();
      return hist;
    },

    originObservation() {
      const h = state.fc.history;
      if (!h || !state.fc.origin) return null;
      return h.observations.find((o) => o.date === state.fc.origin) || null;
    },

    renderOrigin() {
      const obs = this.originObservation();
      if (!obs) { $("#fcOriginObs").innerHTML = ""; return; }
      $("#fcOriginObs").innerHTML = obsGrid(obs);
      $("#fcMeta").innerHTML =
        `Forecast origin ${escapeHtml(obs.date)} · last recorded reading ` +
        `${escapeHtml(obs.timestamp.replace("T", " "))} IST · ` +
        `<span class="pill" data-color="${escapeHtml(obs.aqi_color)}">${escapeHtml(obs.aqi_category)}</span>`;
    },

    renderResult(r) {
      const delta = r.predicted_aqi - r.persistence_benchmark.value;
      const warnings = (r.caveats || []).slice(0, 3).map((w) =>
        `<div class="warn"><i data-lucide="alert-triangle"></i><span>${escapeHtml(w)}</span></div>`).join("");
      return `<div class="result-body">
        <div class="result-hero">
          <div class="result-value"><strong style="color:${AS.colorFor(r.predicted_color)}">${fmt(r.predicted_aqi, 1)}</strong>
            <span>forecast AQI</span></div>
          <div class="result-band">
            <span class="pill" data-color="${escapeHtml(r.predicted_color)}">${escapeHtml(r.predicted_category)}</span>
            <span class="chip chip--muted">experimental</span>
          </div>
        </div>
        <div class="result-compare result-compare--4">
          <div><span>Forecast date</span><strong>${escapeHtml(r.forecast_date)}</strong></div>
          <div><span>Origin</span><strong>${escapeHtml(r.origin_date)}</strong></div>
          <div><span>Last recorded</span><strong>${fmt(r.persistence_benchmark.value)}</strong></div>
          <div><span>Change</span><strong class="${delta > 0 ? "err is-poor" : "err is-good"}">${delta > 0 ? "+" : ""}${fmt(delta, 1)}</strong></div>
        </div>
        <p class="result-explain">Horizon: <strong>1 day</strong>. ${escapeHtml(r.model.target_definition)}.
        The forecast is built from observations up to ${escapeHtml(r.origin_date)} only.</p>
        <div class="derived-list">
          <span class="chip chip--muted">${stationLabel(r)}</span>
          <span class="chip chip--muted">AQI lag 1 = ${fmt(r.features_used.aqi_lag1, 1)}</span>
          <span class="chip chip--muted">7-day mean = ${fmt(r.features_used.aqi_roll7, 1)}</span>
        </div>
        ${warnings ? `<div class="warn-list">${warnings}</div>` : ""}
        <p class="note">Generated ${escapeHtml(r.model.trained_at.replace("T", " "))} · model ${escapeHtml(r.model.algorithm)}</p>
      </div>`;
    },

    renderChart(r) {
      const points = r.history_points || [];
      const labels = points.map((p) => shortDate(p.date)).concat([shortDate(r.forecast_date)]);
      const actual = points.map((p) => p.aqi).concat([null]);
      const bridge = new Array(Math.max(0, points.length - 1)).fill(null)
        .concat([points.length ? points[points.length - 1].aqi : null, r.predicted_aqi]);
      $("#fcChartChip").textContent = `${r.horizon_days}-day horizon · ${points.length} observed days`;
      AS.chart("fcChart", {
        type: "line",
        data: { labels, datasets: [
          { label: "Recorded AQI", data: actual, borderColor: "#177D65", borderWidth: 2,
            pointRadius: 0, tension: 0.25, fill: true,
            backgroundColor: (ctx) => AS.gradient(ctx.chart.ctx, "#177D65") },
          { label: "Forecast", data: bridge, borderColor: "#B7791F", borderWidth: 2,
            borderDash: [6, 4], pointRadius: 4, pointBackgroundColor: "#B7791F",
            pointBorderColor: "#fff", pointBorderWidth: 2, tension: 0, fill: false },
        ] },
        options: {
          plugins: { tooltip: { callbacks: {
            label: (c) => c.dataset.label === "Forecast" && c.parsed.y !== null
              ? `forecast ${fmt(c.parsed.y, 1)}` : `recorded ${fmt(c.parsed.y)}`,
          } } },
          scales: {
            x: { grid: { display: false }, ticks: { maxTicksLimit: 10 } },
            y: { grid: { color: "#EDF1EE" }, title: { display: true, text: "AQI", font: { size: 10 } } },
          },
          interaction: { intersect: false, mode: "index" },
        },
      });
    },

    async run() {
      if (state.fc.running || !state.fc.stationId) return;
      const btn = $("#fcRun");
      state.fc.running = true;
      btn.disabled = true;
      try {
        const r = await AS.api("/model/forecast", {
          method: "POST",
          body: { station_id: state.fc.stationId, origin_date: state.fc.origin },
        });
        state.fc.result = r;
        $("#fcEmpty").hidden = true;
        const host = $("#fcResult");
        host.hidden = false;
        host.innerHTML = this.renderResult(r);
        this.renderChart(r);
        this.renderEvaluation(r);
        this.renderCaveats(r);
        icons();
        historyTable();
      } catch (err) {
        const detail = typeof err.detail === "string" ? err.detail : (err.message || "Forecast failed");
        showError("#fcEmpty", "#fcResult",
          err.status === 503 ? "Forecaster not built" : "No forecast for that selection", detail);
      } finally {
        state.fc.running = false;
        btn.disabled = false;
      }
    },

    renderEvaluation(r) {
      const ev = r.evaluation || {};
      const pick = (block, key) => block ? block[key] : null;
      $("#fcEvalTable tbody").innerHTML = [
        ["Random Forest", pick(ev.validation, "random_forest"), pick(ev.test, "random_forest")],
        ["Persistence", pick(ev.validation, "persistence_baseline"), pick(ev.test, "persistence_baseline")],
        ["3-day average", pick(ev.validation, "rolling3_baseline"), pick(ev.test, "rolling3_baseline")],
      ].map(([label, v, t]) => `
        <tr>
          <td>${escapeHtml(label)}</td>
          <td class="num">${v ? fmt(v.mae, 2) : "—"}</td>
          <td class="num">${t ? fmt(t.mae, 2) : "—"}</td>
          <td class="num">${t ? fmt(t.rmse, 2) : "—"}</td>
          <td class="num">${t ? fmt(t.r2, 3) : "—"}</td>
        </tr>`).join("");
      $("#fcEvalNote").textContent = ev.note || "";
    },

    renderCaveats(r) {
      $("#fcCaveats").innerHTML = `<ul>${(r.caveats || []).map((c) => `<li>${escapeHtml(c)}</li>`).join("")}</ul>`;
    },

    async loadInfo() {
      try {
        const info = await AS.api("/model/forecast-info");
        state.fc.info = info;
        if (!info.available) {
          $("#fcModelBody").innerHTML = `<p class="note">${escapeHtml(info.reason)}</p>`;
          return;
        }
        $("#fcModelBody").innerHTML = `
          <p><strong>Separate model.</strong> The estimation model takes same-day pollutant
          readings and a trailing AQI mean, so it cannot forecast. This one is fitted on
          lagged AQI and the previous day's readings only, with a chronological split
          (${escapeHtml(info.split.train.from)} → ${escapeHtml(info.split.train.to)} train,
          ${escapeHtml(info.split.validation.from)} → ${escapeHtml(info.split.validation.to)} validation,
          ${escapeHtml(info.split.test.from)} → ${escapeHtml(info.split.test.to)} test).</p>
          <p><strong>${escapeHtml(info.algorithm)}</strong>, ${escapeHtml(String(info.hyperparameters.n_estimators))} trees,
          ${info.features.length} features, horizon ${info.horizon_days} day.</p>
          <p class="note">Labelled experimental because 92 daily observations leave an 11-day
          test block, and the forecaster did not beat the previous-day baseline on it.</p>`;
      } catch (err) {
        $("#fcModelBody").innerHTML = `<p class="note">${escapeHtml(err.message || "Forecast model information unavailable.")}</p>`;
      }
    },
  };

  /* ═════════════════════════════ C. SCENARIO */
  const sc = {
    SLIDERS: [["pm25", "PM2.5", "µg/m³"], ["pm10", "PM10", "µg/m³"],
              ["no2", "NO2", "µg/m³"], ["so2", "SO2", "µg/m³"]],

    async loadHistory(stationId) {
      state.sc.stationId = stationId;
      const hist = await AS.api(`/stations/${encodeURIComponent(stationId)}/history`);
      state.sc.history = hist;
      $("#scDate").innerHTML = hist.observations.map((o) =>
        `<option value="${o.date}">${o.date}</option>`).join("");
      state.sc.date = hist.date_max;
      $("#scDate").value = state.sc.date;
      this.buildSliders();
    },

    observation() {
      const h = state.sc.history;
      return h ? h.observations.find((o) => o.date === state.sc.date) : null;
    },

    buildSliders() {
      const obs = this.observation();
      if (!obs) return;
      state.sc.base = { pm25: obs.pm25, pm10: obs.pm10, no2: obs.no2, so2: obs.so2 };
      state.sc.values = { ...state.sc.base };
      $("#scSliders").innerHTML = this.SLIDERS.map(([key, label, unit]) => {
        const base = state.sc.base[key];
        const CAP = { pm25: 300, pm10: 600, no2: 200, so2: 200 };
        const max = Math.min(CAP[key], Math.max(Math.ceil(base * 3), Math.ceil(base + 40)));
        return `<div class="slider" data-key="${key}">
          <div class="slider__head">
            <span>${label}</span>
            <strong><span data-value>${fmt(base, 1)}</span> <em>${unit}</em></strong>
          </div>
          <input type="range" id="sl-${key}" min="0" max="${max}" step="0.5" value="${base}">
          <div class="slider__scale"><span>0</span><span>recorded ${fmt(base, 1)}</span><span>${max}</span></div>
        </div>`;
      }).join("");

      this.SLIDERS.forEach(([key]) => {
        const input = $(`#sl-${key}`);
        input.addEventListener("input", () => {
          state.sc.values[key] = Number(input.value);
          const host = input.closest(".slider").querySelector("[data-value]");
          host.textContent = fmt(Number(input.value), 1);
          this.schedule();
        });
      });
      this.schedule(0);
    },

    schedule(delay) {
      clearTimeout(state.sc.timer);
      state.sc.timer = setTimeout(() => this.run(), delay === undefined ? 260 : delay);
    },

    async run() {
      if (!state.sc.stationId || !state.sc.date) return;
      try {
        const r = await AS.api("/aqi/scenario", {
          method: "POST",
          body: { station_id: state.sc.stationId, date: state.sc.date, ...state.sc.values },
        });
        $("#scEmpty").hidden = true;
        const host = $("#scResult");
        host.hidden = false;
        host.innerHTML = this.renderResult(r);
        this.renderTable(r);
        icons();
      } catch (err) {
        const detail = typeof err.detail === "string" ? err.detail : (err.message || "Scenario failed");
        showError("#scEmpty", "#scResult", "Scenario unavailable", detail);
      }
    },

    renderResult(r) {
      const base = r.base, scen = r.scenario;
      const delta = r.delta_aqi;
      const cls = delta > 5 ? "is-poor" : delta < -5 ? "is-good" : "is-mid";
      return `<div class="result-body">
        <div class="result-hero">
          <div class="result-value"><strong style="color:${AS.colorFor(scen.color)}">${fmt(scen.aqi, 1)}</strong>
            <span>scenario AQI (calculated)</span></div>
          <div class="result-band">
            <span class="pill" data-color="${escapeHtml(scen.color)}">${escapeHtml(scen.category)}</span>
            <span class="chip chip--muted">CPCB engine</span>
          </div>
        </div>
        <div class="result-compare result-compare--4">
          <div><span>Recorded AQI</span><strong>${fmt(r.recorded_aqi)}</strong></div>
          <div><span>Base (calculated)</span><strong>${fmt(base.aqi, 1)}</strong></div>
          <div><span>Scenario</span><strong>${fmt(scen.aqi, 1)}</strong></div>
          <div><span>Change</span><strong class="err ${cls}">${delta > 0 ? "+" : ""}${fmt(delta, 1)}</strong></div>
        </div>
        <p class="result-explain">Dominant pollutant in the scenario:
          <strong>${escapeHtml(scen.dominant_label)}</strong>. Category
          ${r.category_change.changed
            ? `moves from ${escapeHtml(r.category_change.from)} to ${escapeHtml(r.category_change.to)}.`
            : `stays ${escapeHtml(r.category_change.from)}.`}</p>
        <div class="warn-list">
          ${r.disclaimer.map((d) => `<div class="warn"><i data-lucide="info"></i><span>${escapeHtml(d)}</span></div>`).join("")}
        </div>
        <p class="note">${escapeHtml(r.baseline_note)}</p>
      </div>`;
    },

    renderTable(r) {
      $("#scTable tbody").innerHTML = r.pollutant_deltas.map((d) => `
        <tr>
          <td>${escapeHtml(d.label)} <span class="mono">${escapeHtml(d.unit)}</span></td>
          <td class="num">${fmt(d.base, 1)}</td>
          <td class="num">${fmt(d.scenario, 1)}</td>
          <td class="num">${fmt(d.sub_index_base, 1)}</td>
          <td class="num">${fmt(d.sub_index_scenario, 1)}</td>
        </tr>`).join("");
      $("#scNote").textContent = r.base.caveats.join(" ");
    },
  };

  /* ─────────────────────────────── panels + wiring */
  function showPanel(id) {
    state.panel = id;
    $$("#predTabs button").forEach((b) => b.classList.toggle("is-active", b.dataset.panel === id));
    $$(".pred-panel").forEach((p) => { p.hidden = p.dataset.panel !== id; });
    if (id === "est") est.renderComparison();
  }

  async function loadStatus() {
    try {
      const info = await AS.api("/model/info");
      $("#modelStatus").textContent = `Model: ${info.model_name} · ${info.algorithm}`;
      const d = info.dataset;
      const identities = state.stations.length || d.stations;
      $("#coverageChip").textContent =
        `Coverage: ${fmt(d.rows)} obs · ${identities} station identities · ${d.date_min} → ${d.date_max}`;
    } catch (err) {
      $("#modelStatus").textContent = "Model: unavailable";
    }
  }

  function renderEstTask() {
    $("#estTaskBody").innerHTML = `
      <p><strong>Task:</strong> regression on same-day readings. The target is
      <code>AQI_value</code>, predicted from that day's pollutants, noise, calendar fields and a
      trailing AQI mean. There is no horizon parameter.</p>
      <p><strong>Not a forecast.</strong> Nothing on this panel predicts a future day. The
      AQI_rolling_3 input is a trailing mean of the target itself, so the model is anchored to
      recent AQI — an estimate of the current index, not forecasting skill.</p>
      <p class="note">Validation is a random 80/20 hold-out, so the fit shown below is
      in-sample and optimistic.</p>`;
  }

  function renderScMethod() {
    $("#scMethod").innerHTML = `
      <p>Each concentration is converted to a CPCB sub-index (2014 breakpoints, linear
      interpolation inside each band). The index is the maximum sub-index.</p>
      <p><strong>Only four pollutants exist in this dataset</strong> (PM2.5, PM10, NO2, SO2), so
      this is a partial index — not the official CPCB AQI, which is defined over eight.</p>
      <p>A single morning reading is not a 24-hour average, and noise is a separate indicator
      that never enters this calculation.</p>`;
  }

  function bind() {
    $$("#predTabs button").forEach((btn) =>
      btn.addEventListener("click", () => showPanel(btn.dataset.panel)));

    // estimation
    $("#estStation").addEventListener("change", async (e) => {
      try {
        await est.loadHistory(e.target.value);
        est.loadResiduals(e.target.value);
        est.renderComparison();
        $("#estResult").hidden = true;
        $("#estEmpty").hidden = false;
      } catch (err) { AS.toast(err.message || "Could not load station", "error"); }
    });
    $("#estDate").addEventListener("change", (e) => {
      state.est.date = e.target.value;
      est.renderObservation();
      est.renderTrend();
    });
    $("#estRun").addEventListener("click", () => est.run());
    $("#estLatest").addEventListener("click", () => {
      const h = state.est.history;
      if (!h) return;
      const usable = h.observations.filter((o) => o.predictable);
      if (!usable.length) return;
      state.est.date = usable[usable.length - 1].date;
      $("#estDate").value = state.est.date;
      est.renderObservation();
      est.renderTrend();
      est.run();
    });

    // forecast
    $("#fcStation").addEventListener("change", async (e) => {
      try {
        await fc.loadHistory(e.target.value);
        $("#fcResult").hidden = true;
        $("#fcEmpty").hidden = false;
      } catch (err) { AS.toast(err.message || "Could not load station", "error"); }
    });
    $("#fcOrigin").addEventListener("change", (e) => {
      state.fc.origin = e.target.value;
      fc.renderOrigin();
    });
    $("#fcRun").addEventListener("click", () => fc.run());
    $("#fcLatest").addEventListener("click", () => {
      const h = state.fc.history;
      if (!h) return;
      const usable = h.observations.filter((o, i) => i >= 7);
      if (!usable.length) return;
      state.fc.origin = usable[usable.length - 1].date;
      $("#fcOrigin").value = state.fc.origin;
      fc.renderOrigin();
    });

    // scenario
    $("#scStation").addEventListener("change", async (e) => {
      try { await sc.loadHistory(e.target.value); }
      catch (err) { AS.toast(err.message || "Could not load station", "error"); }
    });
    $("#scDate").addEventListener("change", (e) => {
      state.sc.date = e.target.value;
      sc.buildSliders();
    });
    $("#scReset").addEventListener("click", () => sc.buildSliders());
  }

  AS.views.predict = {
    async render() {
      const info = await AS.api("/stations").catch((err) => {
        AS.toast(err.message || "Could not load stations", "error");
        return null;
      });
      renderEstTask();
      renderScMethod();
      if (!info) return;
      state.stations = info.stations;
      state.dateRange = info.date_range;
      loadStatus();

      stationOptions($("#estStation"), state.est.stationId);
      stationOptions($("#fcStation"), state.fc.stationId);
      stationOptions($("#scStation"), state.sc.stationId);

      const first = state.est.stationId || info.stations[0].id;
      $("#estStation").value = first;
      try {
        await est.loadHistory(first);
        await est.loadResiduals(first);
        est.renderComparison();
      } catch (err) { AS.toast(err.message || "Could not load station history", "error"); }

      const fcFirst = state.fc.stationId || info.stations[0].id;
      $("#fcStation").value = fcFirst;
      try { await fc.loadHistory(fcFirst); }
      catch (err) { AS.toast(err.message || "Could not load forecast history", "error"); }
      fc.loadInfo();

      const scFirst = state.sc.stationId || info.stations[0].id;
      $("#scStation").value = scFirst;
      try { await sc.loadHistory(scFirst); }
      catch (err) { AS.toast(err.message || "Could not load scenario history", "error"); }

      historyTable();
      showPanel(state.panel);
    },
    init() {
      bind();
      renderEstTask();
      renderScMethod();
    },
  };

  document.addEventListener("DOMContentLoaded", () => AS.views.predict.init());
})();

