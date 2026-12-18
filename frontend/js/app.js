/* ==========================================================================
   AeroSense — application shell, state, API client, routing
   ========================================================================== */
(function () {
  "use strict";

  const VIEWS = {
    overview: { title: "Environmental Overview", subtitle: "Understand air quality and noise pollution across Mumbai." },
    "air-quality": { title: "Air Quality Intelligence", subtitle: "Pollutant behaviour, AQI bands and station ranking." },
    noise: { title: "Noise Pollution Intelligence", subtitle: "Recorded noise levels, loudness bands and the AQI relationship." },
    geo: { title: "Geo Explorer", subtitle: "Where the readings are coming from, station by station." },
    predict: { title: "ML Prediction", subtitle: "Run the trained AQI model on pollutant inputs." },
    data: { title: "Data Explorer", subtitle: "Inspect, filter and export the observation records." },
    model: { title: "About Model", subtitle: "Documentation for the estimator behind the predictions." },
  };

  const AS = {
    state: {
      start: null,
      end: null,
      stations: [],
      granularity: "daily",
      demo: false,
      stationsMeta: [],
      dateRange: null,
    },
    charts: {},
    views: {},
    cache: {},
  };
  window.AS = AS;

  /* ─────────────────────────────── utilities */
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const fmt = (n, digits = 0) =>
    n === null || n === undefined || Number.isNaN(n)
      ? "—"
      : Number(n).toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });

  const shortDate = (iso) => {
    if (!iso) return "—";
    const d = new Date(iso + (iso.length === 10 ? "T00:00:00" : ""));
    return d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "2-digit" });
  };

  const escapeHtml = (s) =>
    String(s === null || s === undefined ? "" : s)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");

  const icons = () => { if (window.lucide) window.lucide.createIcons({ nameAttr: "data-lucide" }); };

  const CATEGORY_COLORS = {
    Green: "#3E8E5A", Yellow: "#D9A31C", Orange: "#DE7C34",
    Red: "#C0503C", Purple: "#7C4D9E", Maroon: "#8A2B33", Grey: "#98A29C",
  };
  AS.colorFor = (name) => CATEGORY_COLORS[name] || CATEGORY_COLORS.Grey;
  AS.utils = { $, $$, fmt, shortDate, escapeHtml, icons, colorFor: AS.colorFor };

  /* ─────────────────────────────── toasts */
  AS.toast = function (message, kind) {
    const host = $("#toasts");
    if (!host) return;
    const el = document.createElement("div");
    el.className = "toast" + (kind ? " toast--" + kind : "");
    const icon = kind === "error" ? "alert-triangle" : kind === "success" ? "check-circle" : "info";
    el.innerHTML = `<i data-lucide="${icon}"></i><span>${escapeHtml(message)}</span>`;
    host.appendChild(el);
    icons();
    setTimeout(() => { el.style.opacity = "0"; el.style.transform = "translateY(6px)"; }, 3600);
    setTimeout(() => el.remove(), 4000);
  };

  /* ─────────────────────────────── demo data */
  const DEMO_KEYS = {
    "stations": "stations",
    "stations/latest": "latest",
    "overview": "overview",
    "noise": "noise",
    "air-quality": "air_quality",
    "observations": "observations",
    "data-quality": "data_quality",
    "model/info": "model_info",
    "model/metrics": "model_metrics",
    "model/forecast-info": "forecast_info",
    "aqi/breakpoints": "aqi_breakpoints",
    "predictions/history": "predictions_history",
  };


  function demoResponse(path) {
    const demo = window.AEROSENSE_DEMO;
    if (!demo) return null;
    const [base, query] = path.split("?");
    const key = base.replace(/^\//, "");
    const slot = DEMO_KEYS[key];
    if (!slot) return null;                       // /predict has no offline equivalent
    const value = demo[slot];
    if (value === undefined) return null;
    if (slot === "air_quality") {
      const pollutant = new URLSearchParams(query || "").get("pollutant") || "PM25";
      return value[pollutant] || value.PM25;
    }
    return value;
  }

  function setDemoMode(on) {
    if (AS.state.demo === on) return;
    AS.state.demo = on;
    const badge = $("#modeBadge");
    if (badge) badge.hidden = !on;
    const dot = $(".status-card__dot");
    const text = $("#datasetStatusText");
    if (on) {
      if (dot) dot.dataset.state = "error";
      if (text) text.textContent = "Demo snapshot";
      AS.toast("Backend not reachable — showing a labelled demo snapshot.", "error");
      icons();
    }
  }

  /* ─────────────────────────────── API */
  AS.api = async function (path, opts) {
    const options = opts || {};
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 12000);
    try {
      const res = await fetch("/api" + path, {
        method: options.method || "GET",
        headers: options.body ? { "Content-Type": "application/json" } : undefined,
        body: options.body ? JSON.stringify(options.body) : undefined,
        signal: controller.signal,
      });
      const text = await res.text();
      const data = text ? JSON.parse(text) : null;
      if (!res.ok) {
        const detail = (data && (data.detail || data.message)) || res.statusText;
        const err = new Error(typeof detail === "string" ? detail : "Request failed");
        err.status = res.status;
        err.detail = detail;
        throw err;
      }
      if (AS.state.demo) setDemoMode(false);
      return data;
    } catch (err) {
      if (err.status) throw err; // real API error, surface it
      const demo = demoResponse(path);
      if (demo) {
        console.warn("[AeroSense] backend unavailable, using demo snapshot for", path, err && err.message);
        setDemoMode(true);
        return demo;
      }
      throw err;
    } finally {
      clearTimeout(timer);
    }
  };

  AS.qs = function (extra) {
    const s = AS.state;
    const p = new URLSearchParams();
    if (s.start) p.set("start", s.start);
    if (s.end) p.set("end", s.end);
    if (s.stations.length) p.set("stations", s.stations.join(","));
    if (s.granularity) p.set("granularity", s.granularity);
    Object.entries(extra || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== "") p.set(k, v);
    });
    return p.toString();
  };

  /* ─────────────────────────────── charts */
  if (window.Chart) {
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.font.size = 11;
    Chart.defaults.color = "#77837D";
    Chart.defaults.borderColor = "#EDF1EE";
    Chart.defaults.plugins.legend.display = false;
    Chart.defaults.plugins.tooltip.backgroundColor = "#16241F";
    Chart.defaults.plugins.tooltip.padding = 10;
    Chart.defaults.plugins.tooltip.cornerRadius = 8;
    Chart.defaults.plugins.tooltip.titleFont = { size: 11, weight: "600" };
    Chart.defaults.plugins.tooltip.bodyFont = { size: 11 };
    Chart.defaults.plugins.tooltip.displayColors = false;
    Chart.defaults.maintainAspectRatio = false;
    Chart.defaults.animation.duration = 320;
  }

  AS.chart = function (canvasId, config) {
    const canvas = document.getElementById(canvasId);
    if (!canvas || !window.Chart) return null;
    if (AS.charts[canvasId]) AS.charts[canvasId].destroy();
    const chart = new Chart(canvas.getContext("2d"), config);
    AS.charts[canvasId] = chart;
    return chart;
  };

  AS.gradient = function (ctx, hex) {
    const g = ctx.createLinearGradient(0, 0, 0, 240);
    g.addColorStop(0, hex + "38");
    g.addColorStop(1, hex + "02");
    return g;
  };

  AS.loading = function (on) {
    const content = $("#content");
    if (content) content.classList.toggle("is-loading", !!on);
  };

  AS.emptyState = function (host, title, body, icon) {
    host.innerHTML = `<div class="state"><i data-lucide="${icon || "inbox"}"></i>
      <strong>${escapeHtml(title)}</strong><p>${escapeHtml(body)}</p></div>`;
    icons();
  };

  /* ─────────────────────────────── routing */
  function currentView() {
    const id = (location.hash || "#overview").slice(1);
    return VIEWS[id] ? id : "overview";
  }

  AS.go = function (id) {
    if (location.hash !== "#" + id) location.hash = id;
    else renderView();
  };

  function renderView() {
    const id = currentView();
    $$(".view").forEach((el) => { el.hidden = el.dataset.view !== id; });
    $$(".nav__item").forEach((el) => el.classList.toggle("is-active", el.dataset.view === id));
    const meta = VIEWS[id];
    $("#pageTitle").textContent = meta.title;
    $("#pageSubtitle").textContent = meta.subtitle;
    document.title = `AeroSense — ${meta.title}`;
    const view = AS.views[id];
    if (view && typeof view.render === "function") {
      view.render().catch((err) => {
        console.error(err);
        AS.toast(err.message || "Could not load this view", "error");
      });
    }
    window.scrollTo({ top: 0, behavior: "instant" in window ? "instant" : "auto" });
  }
  AS.renderView = renderView;

  /* ─────────────────────────────── sidebar */
  function openDrawer() {
    document.body.classList.add("nav-open");
    $("#scrim").hidden = false;
  }
  function closeDrawer() {
    document.body.classList.remove("nav-open");
    $("#scrim").hidden = true;
  }

  function syncSidebarToggle() {
    const btn = $("#sidebarToggle");
    if (!btn) return;
    const collapsed = document.body.classList.contains("is-collapsed");
    btn.setAttribute("aria-expanded", String(!collapsed));
    btn.setAttribute("aria-label", collapsed ? "Expand sidebar" : "Collapse sidebar");
    btn.title = collapsed ? "Expand" : "Collapse";
  }


  function initSidebar() {
    const stored = localStorage.getItem("aerosense:collapsed");
    // phones start collapsed: there is no hamburger any more, the sidebar is
    // always on screen and the top toggle expands it over the content
    if (stored === "1" || (stored === null && window.innerWidth <= 900)) {
      document.body.classList.add("is-collapsed");
    }
    syncSidebarToggle();

    const toggle = $("#sidebarToggle");
    if (toggle) {
      toggle.addEventListener("click", () => {
        document.body.classList.toggle("is-collapsed");
        localStorage.setItem("aerosense:collapsed",
          document.body.classList.contains("is-collapsed") ? "1" : "0");
        syncSidebarToggle();
        setTimeout(() => { Object.values(AS.charts).forEach((c) => c.resize()); }, 260);
      });
    }
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeStations(); });
  }



  /* ─────────────────────────────── filters */
  function closeStations() {
    const panel = $("#stationPanel");
    if (panel) panel.hidden = true;
    $("#stationBtn").setAttribute("aria-expanded", "false");
  }

  function updateStationSummary() {
    const sel = AS.state.stations;
    const total = AS.state.stationsMeta.length;
    $("#stationBtnText").textContent = sel.length === 0 ? "All stations"
      : sel.length === 1 ? sel[0] : `${sel.length} stations`;
    $("#stationCount").textContent = sel.length === 0 ? `All ${total} stations` : `${sel.length} of ${total} selected`;
  }

  function renderStationOptions() {
    const q = ($("#stationSearch").value || "").toLowerCase();
    const list = $("#stationList");
    const items = AS.state.stationsMeta.filter(
      (s) => !q || s.name.toLowerCase().includes(q) || s.line.toLowerCase().includes(q) || s.id.toLowerCase().includes(q));
    if (!items.length) {
      list.innerHTML = '<p class="dropdown__empty">No station matches that search.</p>';
      return;
    }
    list.innerHTML = items.map((s) => `
      <label class="option">
        <input type="checkbox" value="${escapeHtml(s.name)}" ${AS.state.stations.includes(s.name) ? "checked" : ""}>
        <span>${escapeHtml(s.name)}</span>
        <small>${escapeHtml(s.id)} · ${escapeHtml(s.line)}</small>
      </label>`).join("");
    $$("input[type=checkbox]", list).forEach((cb) => {
      cb.addEventListener("change", () => {
        const name = cb.value;
        if (cb.checked) {
          if (!AS.state.stations.includes(name)) AS.state.stations.push(name);
        } else {
          AS.state.stations = AS.state.stations.filter((n) => n !== name);
        }
        updateStationSummary();
        refresh();
      });
    });
  }

  let refreshTimer = null;
  function refresh() {
    clearTimeout(refreshTimer);
    refreshTimer = setTimeout(() => {
      Object.keys(AS.charts).forEach((k) => { AS.charts[k].destroy(); delete AS.charts[k]; });
      AS.cache = {};
      renderView();
    }, 120);
  }
  AS.refresh = refresh;

  function initFilters() {
    $("#startDate").addEventListener("change", (e) => {
      if (e.target.value && AS.state.end && e.target.value > AS.state.end) {
        AS.state.end = e.target.value;
        $("#endDate").value = e.target.value;
      }
      AS.state.start = e.target.value || null;
      refresh();
    });
    $("#endDate").addEventListener("change", (e) => {
      if (e.target.value && AS.state.start && e.target.value < AS.state.start) {
        AS.state.start = e.target.value;
        $("#startDate").value = e.target.value;
      }
      AS.state.end = e.target.value || null;
      refresh();
    });
    $("#granularity").addEventListener("change", (e) => {
      AS.state.granularity = e.target.value;
      refresh();
    });
    $("#resetFilters").addEventListener("click", () => {
      const r = AS.state.dateRange;
      AS.state.start = r ? r.min : null;
      AS.state.end = r ? r.max : null;
      AS.state.stations = [];
      AS.state.granularity = "daily";
      $("#startDate").value = AS.state.start || "";
      $("#endDate").value = AS.state.end || "";
      $("#granularity").value = "daily";
      updateStationSummary();
      renderStationOptions();
      refresh();
    });
    $("#stationBtn").addEventListener("click", (e) => {
      e.stopPropagation();
      const panel = $("#stationPanel");
      panel.hidden = !panel.hidden;
      $("#stationBtn").setAttribute("aria-expanded", String(!panel.hidden));
      if (!panel.hidden) { renderStationOptions(); $("#stationSearch").focus(); }
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest(".filter--stations")) closeStations();
    });
    $("#stationSearch").addEventListener("input", renderStationOptions);
    $("#stationClear").addEventListener("click", () => {
      AS.state.stations = [];
      updateStationSummary();
      renderStationOptions();
      refresh();
    });
    $("#refreshBtn").addEventListener("click", () => {
      AS.cache = {};
      refresh();
      AS.toast("Reloading data", "success");
    });
  }

  /* ─────────────────────────────── boot */
  async function boot() {
    initSidebar();
    initFilters();
    icons();

    try {
      const info = await AS.api("/stations");
      AS.state.stationsMeta = info.stations;
      AS.state.dateRange = info.date_range;
      if (!AS.state.start) AS.state.start = info.date_range.min;
      if (!AS.state.end) AS.state.end = info.date_range.max;
      $("#startDate").value = AS.state.start;
      $("#endDate").value = AS.state.end;
      $("#startDate").min = $("#endDate").min = info.date_range.min;
      $("#startDate").max = $("#endDate").max = info.date_range.max;
      updateStationSummary();
      const dot = $(".status-card__dot");
      if (dot) dot.dataset.state = "ok";
      $("#datasetStatusText").textContent =
        `${fmt(info.count)} stations · ${shortDate(info.date_range.min)} – ${shortDate(info.date_range.max)}`;
    } catch (err) {
      const dot = $(".status-card__dot");
      if (dot) dot.dataset.state = "error";
      $("#datasetStatusText").textContent = "No dataset";
      AS.toast("Could not load stations: " + err.message, "error");
    }

    window.addEventListener("hashchange", renderView);
    renderView();
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
