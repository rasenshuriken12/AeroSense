/* ==========================================================================
   AeroSense — Data Explorer
   ========================================================================== */
(function () {
  "use strict";
  const { $, $$, fmt, escapeHtml, icons } = AS.utils;

  const state = { page: 1, pageSize: 25, search: "", aqi: "", noise: "", sortBy: "Timestamp_IST", sortDir: "desc" };

  const COLUMNS = [
    { key: "line_id", label: "Line / ID", sortable: false, cls: "mono" },
    { key: "station", label: "Station", sortable: true },
    { key: "line", label: "Line", sortable: true },
    { key: "timestamp", label: "Timestamp (IST)", sortable: true, cls: "mono", fmt: (v) => v.replace("T", " ").slice(0, 16) },
    { key: "aqi", label: "AQI", sortable: true, num: true },
    { key: "aqi_category", label: "AQI band", sortable: false, pill: "aqi_color" },
    { key: "pm25", label: "PM2.5", sortable: true, num: true, digits: 1 },
    { key: "pm10", label: "PM10", sortable: true, num: true, digits: 1 },
    { key: "no2", label: "NO2", sortable: true, num: true, digits: 1 },
    { key: "so2", label: "SO2", sortable: true, num: true, digits: 1 },
    { key: "noise", label: "Noise dB(A)", sortable: true, num: true, digits: 1 },
    { key: "noise_category", label: "Noise band", sortable: false, pill: "noise_color" },
  ];

  const SORT_KEYS = { station: "Station_name", line: "Line", timestamp: "Timestamp_IST", aqi: "AQI_value",
    pm25: "PM25", pm10: "PM10", no2: "NO2", so2: "SO2", noise: "Noise_Level_dBA" };

  function headHtml() {
    return `<tr>${COLUMNS.map((c) => {
      const dir = c.sortable && SORT_KEYS[c.key] === state.sortBy ? ` data-dir="${state.sortDir}"` : "";
      return `<th class="${c.num ? "num" : ""}" ${c.sortable ? `data-sort="${c.key}"${dir}` : ""}>${escapeHtml(c.label)}</th>`;
    }).join("")}</tr>`;
  }

  function bodyHtml(rows) {
    if (!rows.length) return '<tr><td colspan="' + COLUMNS.length + '" class="empty-cell">No records match these filters</td></tr>';
    return rows.map((r) => `<tr>${COLUMNS.map((c) => {
      const raw = r[c.key];
      if (c.pill) {
        return `<td><span class="pill" data-color="${escapeHtml(r[c.pill])}">${escapeHtml(raw)}</span></td>`;
      }
      const value = c.fmt ? c.fmt(raw) : (c.num ? fmt(raw, c.digits || 0) : raw);
      return `<td class="${c.num ? "num" : ""} ${c.cls || ""}">${raw === null || raw === undefined ? "—" : escapeHtml(value)}</td>`;
    }).join("")}</tr>`).join("");
  }

  function dqRow(label, value, note) {
    return `<div class="dq-row"><span>${escapeHtml(label)}</span><strong>${value}</strong><em>${escapeHtml(note || "")}</em></div>`;
  }

  async function loadQuality() {
    try {
      const dq = await AS.api("/data-quality");
      $("#dqKpis").innerHTML = [
        { label: "Total records", icon: "database", value: fmt(dq.total_records), unit: "rows" },
        { label: "Unique stations", icon: "map-pin", value: fmt(dq.unique_stations), unit: "stations" },
        { label: "Duplicate records", icon: "copy", value: fmt(dq.duplicate_records), unit: "rows" },
        { label: "Missing values", icon: "circle-slash", value: fmt(dq.missing_total), unit: "cells" },
      ].map((c) => `<article class="kpi">
          <div class="kpi__label"><i data-lucide="${c.icon}"></i>${escapeHtml(c.label)}</div>
          <div class="kpi__value"><strong>${c.value}</strong><span>${escapeHtml(c.unit)}</span></div>
        </article>`).join("");

      const missing = Object.entries(dq.missing_by_column);
      $("#dqPanel").innerHTML = [
        dqRow("Date range", `${dq.date_min} → ${dq.date_max}`, ""),
        dqRow("Station identities", fmt(dq.unique_stations), `${fmt(dq.unique_station_names)} distinct names (Dadar is on two lines)`),
        dqRow("Valid coordinates", fmt(dq.valid_coordinates), `${fmt(dq.invalid_coordinates)} invalid`),
        dqRow("Duplicate records", fmt(dq.duplicate_records), "key: station + timestamp"),
        ...missing.map(([col, n]) => dqRow(col, fmt(n), n === 0 ? "complete" : "reported, not zero-filled")),
      ].join("");

      $("#coverageList").innerHTML = dq.coverage.slice(0, 27).map((c) => `
        <div class="coverage-row">
          <span class="coverage-row__name" title="${escapeHtml(c.station)} · ${escapeHtml(c.line)}">${escapeHtml(c.station)}</span>
          <span class="coverage-row__track"><i style="width:${c.coverage_pct}%"></i></span>
          <span class="coverage-row__val">${fmt(c.coverage_pct, 0)}%</span>
        </div>`).join("");
      icons();
    } catch (err) {
      AS.toast(err.message || "Data quality failed", "error");
    }
  }

  async function loadTable() {
    const params = AS.qs({
      page: state.page, page_size: state.pageSize, search: state.search,
      aqi_category: state.aqi, noise_category: state.noise,
      sort_by: state.sortBy, sort_dir: state.sortDir,
    });
    try {
      const res = await AS.api("/observations?" + params);
      $("#dataTable thead").innerHTML = headHtml();
      $("#dataTable tbody").innerHTML = bodyHtml(res.rows);
      $("#dataCount").textContent = `${fmt(res.total)} matching records · page ${res.page} of ${res.pages}`;
      $("#pageInfo").textContent = `Showing ${res.total === 0 ? 0 : (res.page - 1) * res.page_size + 1}–${Math.min(res.page * res.page_size, res.total)} of ${fmt(res.total)}`;
      $("#prevPage").disabled = res.page <= 1;
      $("#nextPage").disabled = res.page >= res.pages;
      $$("#dataTable thead th[data-sort]").forEach((th) => {
        th.addEventListener("click", () => {
          const key = SORT_KEYS[th.dataset.sort];
          if (state.sortBy === key) state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
          else { state.sortBy = key; state.sortDir = "desc"; }
          state.page = 1;
          loadTable();
        });
      });
    } catch (err) {
      AS.toast(err.message || "Could not load observations", "error");
    }
  }

  function fillBandFilters() {
    const aqiBands = ["Good", "Moderate", "Poor", "Unhealthy", "Severe", "Hazardous"];
    const noiseBands = ["Faint", "Moderate", "Loud", "Very Loud", "Painful/Harmful"];
    $("#filterAqi").innerHTML = '<option value="">All AQI bands</option>' +
      aqiBands.map((b) => `<option value="${b}">${b}</option>`).join("");
    $("#filterNoise").innerHTML = '<option value="">All noise bands</option>' +
      noiseBands.map((b) => `<option value="${b}">${b}</option>`).join("");
  }

  function exportCsv() {
    const params = AS.qs({ search: state.search, aqi_category: state.aqi, noise_category: state.noise });
    const url = "/api/observations/export?" + params;
    if (AS.state.demo) { AS.toast("CSV export needs the backend", "error"); return; }
    window.location.href = url;
    AS.toast("Preparing CSV of all matching records", "success");
  }

  AS.views.data = {
    async render() {
      AS.loading(true);
      try {
        fillBandFilters();
        await Promise.all([loadQuality(), loadTable()]);
      } finally {
        AS.loading(false);
      }
    },
    init() {
      let t = null;
      $("#dataSearch").addEventListener("input", (e) => {
        clearTimeout(t);
        t = setTimeout(() => { state.search = e.target.value; state.page = 1; loadTable(); }, 260);
      });
      $("#filterAqi").addEventListener("change", (e) => { state.aqi = e.target.value; state.page = 1; loadTable(); });
      $("#filterNoise").addEventListener("change", (e) => { state.noise = e.target.value; state.page = 1; loadTable(); });
      $("#prevPage").addEventListener("click", () => { if (state.page > 1) { state.page -= 1; loadTable(); } });
      $("#nextPage").addEventListener("click", () => { state.page += 1; loadTable(); });
      $("#exportBtn").addEventListener("click", exportCsv);
    },
  };

  document.addEventListener("DOMContentLoaded", () => AS.views.data.init());
})();
