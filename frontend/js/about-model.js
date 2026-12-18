/* ==========================================================================
   AeroSense — About Model
   ========================================================================== */
(function () {
  "use strict";
  const { $, fmt, escapeHtml, icons } = AS.utils;
  const NA = "Not provided";

  function spec(rows) {
    return rows.map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd>${v === null || v === undefined || v === "" ? NA : v}</dd>`).join("");
  }

  function renderOverview(info, metrics) {
    $("#modelOverview").innerHTML = `
      <p><strong>AeroSense</strong> is an environmental intelligence application for Mumbai. It
      aggregates station-level air quality and noise observations into trends, rankings and maps,
      and it exposes a trained regression model that estimates the Air Quality Index from
      concurrent pollutant and noise readings.</p>
      <p><strong>Problem statement.</strong> Station readings arrive as raw concentrations in
      different units. Turning them into one comparable index, and understanding which pollutant
      is driving a bad day, is the work this application does.</p>
      <p><strong>Intended use.</strong> Exploratory analysis, teaching, demonstrations and
      dashboard prototyping. The model produces an <em>estimate of the current index</em> from
      concurrent readings — it is not a forecast, and it is not a regulatory instrument.</p>
      <p><strong>Environmental relevance.</strong> Mumbai's winter inversion traps particulates
      near the surface while the monsoon washes them out; noise tracks traffic and rail movement.
      Showing both together, station by station, is what makes the pattern legible.</p>`;
  }

  function renderSpecs(info, metrics) {
    const ds = metrics.dataset || info.dataset || {};
    $("#datasetSpec").innerHTML = spec([
      ["Source file", "data/raw/Mumbai_AQI_Noise_Dataset.csv"],
      ["Observations", fmt(ds.rows)],
      ["Stations", `${fmt(ds.stations)} (26 distinct names; Dadar is on two lines)`],
      ["Date range", `${escapeHtml(ds.date_min || "—")} → ${escapeHtml(ds.date_max || "—")}`],
      ["Target", escapeHtml(info.target || NA)],
      ["Input features", `${info.features.length} — ${info.features.map(escapeHtml).join(", ")}`],
      ["Missing values", "None in the model features after median imputation"],
      ["Provenance", "Simulated dataset generated for this project, not CPCB measurements"],
    ]);

    const hp = info.hyperparameters || {};
    const INTERESTING = ["n_estimators", "max_depth", "min_samples_split", "min_samples_leaf",
                         "max_features", "bootstrap", "random_state"];
    const shown = INTERESTING
      .filter((k) => hp[k] !== undefined && hp[k] !== null)
      .map((k) => [k.replace(/_/g, " "),
                   escapeHtml(hp[k] === null ? "None (unbounded)" : String(hp[k]))]);
    $("#methodSpec").innerHTML = spec([
      ["Algorithm", escapeHtml(info.algorithm || NA)],
      ["Estimator", escapeHtml(info.model_name || NA)],
      ["Selected by", "Highest R² on the held-out test split"],
      ...shown,
      ["Split", `${info.split ? info.split.train_rows : "—"} train / ${info.split ? info.split.test_rows : "—"} test (80/20, random_state 42)`],
      ["Scaling", "StandardScaler, fitted on the training split only"],
      ["Feature engineering", "Label encoding for line, station and both category columns; per-station 3-observation rolling means"],
      ["Cross-validation", "Not performed — single hold-out split"],
    ]);
  }

  function renderMetrics(metrics) {
    const rows = metrics.comparison || [];
    const best = metrics.model_name;
    $("#bestModelChip").textContent = `Best: ${best}`;
    $("#metricsTable tbody").innerHTML = rows.map((r) => `
      <tr${r.model === best ? ' style="background:#F6FAF4"' : ""}>
        <td><strong>${escapeHtml(r.model)}</strong>${r.model === best ? ' <span class="chip">selected</span>' : ""}</td>
        <td class="num">${fmt(r.mae, 3)}</td>
        <td class="num">${fmt(r.mse, 3)}</td>
        <td class="num">${fmt(r.rmse, 3)}</td>
        <td class="num">${fmt(r.r2, 5)}</td>
      </tr>`).join("");

    const rep = (metrics.classification || {}).report || {};
    const cells = [
      ["Accuracy", rep.accuracy],
      ["Macro F1", rep["macro avg"] ? rep["macro avg"]["f1-score"] : null],
      ["Weighted F1", rep["weighted avg"] ? rep["weighted avg"]["f1-score"] : null],
      ["Test rows", rep["macro avg"] ? fmt(rep["macro avg"].support) : null],
    ];
    $("#classMetrics").innerHTML = cells.map(([label, v]) => `
      <div class="metric-pill"><span>${escapeHtml(label)}</span><strong>${v === null || v === undefined ? "Not calculated" : (typeof v === "string" ? v : fmt(v, 3))}</strong></div>`).join("");
  }

  function renderCharts(metrics) {
    const scatter = metrics.actual_vs_predicted || [];
    if (scatter.length) {
      const lo = Math.min(...scatter.map((p) => Math.min(p.actual, p.predicted)));
      const hi = Math.max(...scatter.map((p) => Math.max(p.actual, p.predicted)));
      AS.chart("chartActualPred", {
        type: "scatter",
        data: {
          datasets: [
            { data: scatter.map((p) => ({ x: p.actual, y: p.predicted })), backgroundColor: "#177D65", pointRadius: 3, pointHoverRadius: 5 },
            { type: "line", data: [{ x: lo, y: lo }, { x: hi, y: hi }], borderColor: "#B7791F", borderWidth: 1.5, borderDash: [5, 4], pointRadius: 0, fill: false },
          ],
        },
        options: {
          plugins: { tooltip: { callbacks: { label: (c) => c.dataset.type === "line" ? "" : `actual ${fmt(c.parsed.x, 1)} · predicted ${fmt(c.parsed.y, 1)}` } } },
          scales: {
            x: { title: { display: true, text: "Actual AQI", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
            y: { title: { display: true, text: "Predicted AQI", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
          },
        },
      });

      const residuals = scatter.map((p) => ({ x: p.predicted, y: p.actual - p.predicted }));
      AS.chart("chartResiduals", {
        type: "scatter",
        data: { datasets: [{ data: residuals, backgroundColor: "#7C9A63", pointRadius: 3 }] },
        options: {
          plugins: { tooltip: { callbacks: { label: (c) => `predicted ${fmt(c.parsed.x, 1)} · residual ${fmt(c.parsed.y, 2)}` } } },
          scales: {
            x: { title: { display: true, text: "Predicted AQI", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
            y: { title: { display: true, text: "Actual − predicted", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
          },
        },
      });
    }

    const imp = (metrics.feature_importance || []).slice(0, 10);
    if (imp.length) {
      AS.chart("chartImportance", {
        type: "bar",
        data: {
          labels: imp.map((f) => f.feature),
          datasets: [{ data: imp.map((f) => f.importance), backgroundColor: imp.map((f) =>
            f.feature === "AQI_rolling_3" ? "#B7791F" : "#177D65"), borderRadius: 4, barPercentage: 0.72 }],
        },
        options: {
          indexAxis: "y",
          plugins: { tooltip: { callbacks: { label: (c) => `importance ${fmt(c.parsed.x, 3)}` } } },
          scales: {
            x: { grid: { color: "#EDF1EE" }, title: { display: true, text: "Impurity-based importance", font: { size: 10 } } },
            y: { grid: { display: false }, ticks: { font: { size: 10 } } },
          },
        },
      });
    }

    const labels = (metrics.classification || {}).labels || [];
    const cm = (metrics.classification || {}).confusion_matrix || [];
    if (labels.length && cm.length) {
      const max = Math.max(...cm.flat(), 1);
      const head = `<div class="confusion__cell"></div>` +
        labels.map((l) => `<div class="confusion__cell confusion__head">${escapeHtml(l.slice(0, 4))}</div>`).join("");
      const body = cm.map((row, i) =>
        `<div class="confusion__cell confusion__head" title="${escapeHtml(labels[i])}">${escapeHtml(labels[i].slice(0, 4))}</div>` +
        row.map((v) => {
          const alpha = v === 0 ? 0.04 : 0.12 + 0.72 * (v / max);
          return `<div class="confusion__cell" style="background:rgba(23,125,101,${alpha});color:${alpha > 0.5 ? "#fff" : "#182520"}">${v}</div>`;
        }).join("")).join("");
      $("#confusionMatrix").innerHTML = `<div class="confusion" style="grid-template-columns:70px repeat(${labels.length}, minmax(0,1fr))">${head}${body}</div>
        <p class="note">Rows are the actual band, columns the predicted band. Categories are derived from AQI values with the same rule-based mapping used at prediction time, so this matrix measures band agreement, not an independent classifier.</p>`;
    }
  }

  function renderDocs(metrics, info) {
    const leakage = metrics.leakage_warning || info.leakage_warning;
    $("#modelLimits").innerHTML = `
      <ul>
        <li><strong>Dataset provenance.</strong> The observations are simulated for this project, not measured by CPCB or MPCB stations. Nothing here should be quoted as an environmental measurement.</li>
        <li><strong>Target leakage.</strong> ${escapeHtml(leakage || "Not assessed.")}</li>
        <li><strong>Metrics are optimistic.</strong> A test R² of ${fmt((metrics.comparison && metrics.comparison[0] ? metrics.comparison[0].r2 : null), 4)} reflects a target that is partly present in the inputs; expect far weaker results on genuinely unseen stations or dates.</li>
        <li><strong>Temporal split.</strong> The split is random, not chronological, so neighbouring observations of the same station appear in both train and test. That inflates scores for a time series.</li>
        <li><strong>Coverage.</strong> 27 station identities over three months of 2023. No station outside these coordinates is represented, and there is no real-time feed.</li>
        <li><strong>Missing observations.</strong> The training data has no gaps, so the model has never been tested on partially missing inputs.</li>
        <li><strong>Geography.</strong> Encodings for line and station are specific to this dataset; the model cannot generalise to a new station without refitting.</li>
        <li><strong>No forecasting claim.</strong> The model estimates AQI from concurrent readings. It was not trained or validated to predict future AQI.</li>
      </ul>`;
    $("#modelFuture").innerHTML = `
      <ul>
        <li>Replace the simulated dataset with a live CPCB/MPCB feed and record provenance per observation.</li>
        <li>Drop the lagged AQI features and retrain so the model learns from pollutants and meteorology alone.</li>
        <li>Use a chronological split and report per-station errors.</li>
        <li>Add meteorology — wind speed, mixing height, humidity — which drives Mumbai's winter inversion.</li>
        <li>Move to a proper time-series model (gradient boosting on lags, or SARIMAX) once forecasting is the goal.</li>
        <li>Extend station coverage beyond the three suburban lines and add zone classification for noise limits.</li>
        <li>Add anomaly detection for sudden station-level spikes and sensor faults.</li>
      </ul>`;
    const v = info.versions || {};
    $("#techSpec").innerHTML = spec([
      ["Python", escapeHtml(v.python || NA)],
      ["scikit-learn", escapeHtml(v.scikit_learn || NA)],
      ["Backend", "FastAPI + Uvicorn, pandas aggregation layer"],
      ["Frontend", "HTML, CSS, vanilla JavaScript, Chart.js, Leaflet"],
      ["Model version", escapeHtml(info.model_version || NA)],
      ["Trained at", escapeHtml((info.trained_at || NA).replace("T", " "))],
      ["Artifacts", "best_aqi_model.pkl, aqi_scaler.pkl, le_line.pkl, le_station.pkl, le_aqi_cat.pkl, le_noise_cat.pkl"],
      ["Reproduce", "python src/train.py — rebuilds every artifact from data/raw"],
    ]);
  }

  async function renderForecastModel() {
    try {
      const info = await AS.api("/model/forecast-info");
      if (!info.available) {
        $("#forecastModelChip").textContent = "not built";
        $("#forecastModelDoc").innerHTML = `<p class="note">${escapeHtml(info.reason)}</p>`;
        return;
      }
      $("#forecastModelChip").textContent = `horizon ${info.horizon_days} day · experimental`;
      $("#forecastModelDoc").innerHTML = `
        <p><strong>Why a second model.</strong> The estimation model consumes same-day pollutant
        readings and a trailing AQI mean, so it cannot produce a genuine next-day forecast.
        This one is fitted separately on lagged AQI and the previous day's readings only.</p>
        <p><strong>${escapeHtml(info.algorithm)}</strong> · ${escapeHtml(String(info.hyperparameters.n_estimators))} trees ·
        ${info.features.length} features: <code>${info.features.map(escapeHtml).join("</code>, <code>")}</code></p>
        <p><strong>Chronological split</strong> — train ${escapeHtml(info.split.train.from)} → ${escapeHtml(info.split.train.to)}
        (${fmt(info.split.train.rows)} rows), validation ${escapeHtml(info.split.validation.from)} → ${escapeHtml(info.split.validation.to)}
        (${fmt(info.split.validation.rows)}), test ${escapeHtml(info.split.test.from)} → ${escapeHtml(info.split.test.to)}
        (${fmt(info.split.test.rows)}). No shuffling: the model is always scored on later dates than it trained on.</p>
        <p><strong>Target.</strong> ${escapeHtml(info.target_definition)}.</p>`;

      const r = info.results || {};
      const row = (label, v, t) => `
        <tr>
          <td>${escapeHtml(label)}</td>
          <td class="num">${v ? fmt(v.mae, 2) : "—"}</td>
          <td class="num">${v ? fmt(v.r2, 3) : "—"}</td>
          <td class="num">${t ? fmt(t.mae, 2) : "—"}</td>
          <td class="num">${t ? fmt(t.rmse, 2) : "—"}</td>
          <td class="num">${t ? fmt(t.r2, 3) : "—"}</td>
        </tr>`;
      $("#forecastMetricsTable tbody").innerHTML =
        row("Random Forest (forecast)", r.validation && r.validation.random_forest, r.test && r.test.random_forest) +
        row("Persistence — yesterday's AQI", r.validation && r.validation.persistence_baseline, r.test && r.test.persistence_baseline) +
        row("3-day moving average", r.validation && r.validation.rolling3_baseline, r.test && r.test.rolling3_baseline);

      const rf = r.test && r.test.random_forest;
      const persist = r.test && r.test.persistence_baseline;
      $("#forecastMetricsNote").textContent = (rf && persist)
        ? (rf.mae > persist.mae
            ? `On the held-out test block the forecaster's MAE (${fmt(rf.mae, 2)}) is worse than the previous-day baseline (${fmt(persist.mae, 2)}). The forecast is therefore labelled experimental and no accuracy claim is made.`
            : `On the held-out test block the forecaster's MAE (${fmt(rf.mae, 2)}) is better than the previous-day baseline (${fmt(persist.mae, 2)}). The test block is only ${fmt(info.split.test.rows)} rows, so treat this as weak evidence.`)
        : "Test metrics not available.";
    } catch (err) {
      $("#forecastModelChip").textContent = "unavailable";
      $("#forecastModelDoc").innerHTML = `<p class="note">${escapeHtml(err.message || "Forecast model information unavailable.")}</p>`;
    }
  }

  async function renderEngine() {
    try {
      const bp = await AS.api("/aqi/breakpoints");
      const labels = ["Good", "Moderate", "Poor", "Unhealthy", "Severe", "Hazardous"];
      const available = new Set(bp.available_in_dataset);
      $("#engineChip").textContent = `${Object.keys(bp.pollutants).length} pollutants · ${available.size} in dataset`;
      $("#engineDoc").innerHTML = `
        <p>Concentrations are converted to CPCB sub-indices (2014 breakpoints, linear
        interpolation within a band); the index is the maximum sub-index. This runs entirely
        outside the ML path and never accepts noise.</p>
        <p><strong>Partial index.</strong> The CPCB framework covers eight pollutants. This
        dataset carries four (PM2.5, PM10, NO2, SO2), so results are a partial index, not the
        official CPCB AQI.</p>
        <p>A single morning reading is not a 24-hour average, which the CPCB bands assume.</p>`;
      $("#breakpointTable tbody").innerHTML = Object.entries(bp.pollutants).map(([key, p]) => `
        <tr${available.has(key) ? "" : ' style="opacity:.55"'}>
          <td><strong>${escapeHtml(p.label)}</strong> <span class="mono">${escapeHtml(p.unit)}</span>${available.has(key) ? "" : ' <span class="chip chip--muted">absent</span>'}</td>
          <td>${escapeHtml(p.averaging)}</td>
          ${p.bands.map((b) => `<td class="num">${b[1]}</td>`).join("")}
        </tr>`).join("");
      $("#engineNote").textContent = "Upper concentration bound of each band. Rows dimmed are pollutants the dataset does not contain, so they never contribute to a calculated index here. Category labels: " + labels.join(", ") + ".";
    } catch (err) {
      $("#engineChip").textContent = "unavailable";
      $("#engineDoc").innerHTML = `<p class="note">${escapeHtml(err.message || "Engine information unavailable.")}</p>`;
    }
  }

        renderDocs(metrics, info);
        await Promise.all([renderForecastModel(), renderEngine()]);   // new line
        icons();


  AS.views.model = {
    async render() {
      AS.loading(true);
      try {
        const [info, metrics] = await Promise.all([AS.api("/model/info"), AS.api("/model/metrics")]);
        renderOverview(info, metrics);
        renderSpecs(info, metrics);
        renderMetrics(metrics);
        renderCharts(metrics);
        renderDocs(metrics, info);
        icons();
      } catch (err) {
        AS.toast(err.message || "Model documentation failed", "error");
      } finally {
        AS.loading(false);
      }
    },
  };
})();
