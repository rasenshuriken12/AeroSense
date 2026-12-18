/* ==========================================================================
   AeroSense — Geo Explorer
   ========================================================================== */
(function () {
  "use strict";
  const { $, fmt, escapeHtml, icons } = AS.utils;

  let map = null;
  let layer = null;
  let markers = {};
  let data = null;
  let mode = "aqi";

  function initMap() {
    if (map) return map;
    map = L.map("map", { zoomControl: true, scrollWheelZoom: true })
      .setView([19.11, 72.92], 10);
    L.tileLayer("https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}{r}.png", {
      maxZoom: 19,
      attribution: '&copy; OpenStreetMap contributors &copy; CARTO',
      subdomains: "abcd",
    }).addTo(map);
    layer = L.layerGroup().addTo(map);
    return map;
  }

  function colorForStation(s) {
    if (mode === "noise") return AS.colorFor(s.noise_color);
    return AS.colorFor(s.aqi_color);
  }

  function radiusFor(s) {
    return mode === "noise" ? 7 + Math.max(0, (s.noise - 55) / 6) : 7 + Math.max(0, (s.aqi - 40) / 22);
  }

  function popupHtml(s) {
    return `<div class="popup">
      <div class="popup__head"><strong>${escapeHtml(s.station)}</strong>
        <span class="mono">${escapeHtml(s.id)}</span></div>
      <div class="popup__grid">
        <span>AQI</span><span><strong>${fmt(s.aqi)}</strong> · ${escapeHtml(s.aqi_category)}</span>
        <span>PM2.5</span><span>${fmt(s.pm25, 1)} µg/m³</span>
        <span>PM10</span><span>${fmt(s.pm10, 1)} µg/m³</span>
        <span>NO2</span><span>${fmt(s.no2, 1)} µg/m³</span>
        <span>SO2</span><span>${fmt(s.so2, 1)} µg/m³</span>
        <span>Noise</span><span>${fmt(s.noise, 1)} dB(A) · ${escapeHtml(s.noise_category)}</span>
      </div>
      <div class="popup__time">${escapeHtml(s.line)} line · recorded ${escapeHtml(s.timestamp.replace("T", " ").slice(0, 16))} IST</div>
    </div>`;
  }

  function draw() {
    if (!data) return;
    initMap();
    layer.clearLayers();
    markers = {};
    const valid = data.stations.filter((s) => s.latitude !== null && s.longitude !== null);
    valid.forEach((s) => {
      const marker = L.circleMarker([s.latitude, s.longitude], {
        radius: radiusFor(s),
        color: "#FFFFFF",
        weight: 2,
        fillColor: colorForStation(s),
        fillOpacity: mode === "both" ? 0.92 : 0.88,
      });
      marker.bindPopup(popupHtml(s), { maxWidth: 260 });
      marker.addTo(layer);
      markers[s.id] = marker;
    });
    if (valid.length) {
      map.fitBounds(L.latLngBounds(valid.map((s) => [s.latitude, s.longitude])).pad(0.18), { animate: false });
    }
    renderLegend();
    renderCards(valid);
  }

  function renderLegend() {
    const rows = mode === "noise"
      ? [["Green", "Faint ≤30"], ["Yellow", "Moderate 31–60"], ["Orange", "Loud 61–85"], ["Red", "Very loud 86–110"], ["Purple", "Painful 111+"]]
      : [["Green", "Good ≤50"], ["Yellow", "Moderate 51–100"], ["Orange", "Poor 101–150"], ["Red", "Unhealthy 151–200"], ["Purple", "Severe 201–300"], ["Maroon", "Hazardous 301+"]];
    $("#mapLegend").innerHTML = `<strong>${mode === "noise" ? "Noise band" : "AQI band"}</strong>` +
      rows.map(([c, label]) => `<span class="legend-row"><i class="legend-dot" style="background:${AS.colorFor(c)}"></i>${label}</span>`).join("");
  }

  function renderCards(stations) {
    const host = $("#stationCards");
    $("#geoCount").textContent = `${stations.length} stations · latest reading in window`;
    if (!stations.length) {
      AS.emptyState(host, "No stations", "No station in this window has valid coordinates.", "map-pin-off");
      return;
    }
    host.innerHTML = stations.map((s) => `
      <button class="station-item" data-id="${escapeHtml(s.id)}">
        <strong>${escapeHtml(s.station)}</strong>
        <span class="station-item__vals">
          <span class="pill" data-color="${escapeHtml(s.aqi_color)}">${fmt(s.aqi)}</span>
          <span class="pill" data-color="${escapeHtml(s.noise_color)}">${fmt(s.noise, 0)} dB</span>
        </span>
        <small>${escapeHtml(s.id)} · ${escapeHtml(s.line)} · ${escapeHtml(s.timestamp.replace("T", " ").slice(5, 16))}</small>
      </button>`).join("");
    host.querySelectorAll(".station-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        const marker = markers[btn.dataset.id];
        if (!marker) return;
        map.flyTo(marker.getLatLng(), 14, { duration: 0.6 });
        marker.openPopup();
      });
    });
  }

  function filterCards(q) {
    if (!data) return;
    const term = (q || "").toLowerCase();
    const valid = data.stations.filter((s) => s.latitude !== null && s.longitude !== null &&
      (!term || s.station.toLowerCase().includes(term) || s.line.toLowerCase().includes(term) || s.id.toLowerCase().includes(term)));
    renderCards(valid);
    const match = valid[0];
    if (match && term) map.flyTo([match.latitude, match.longitude], 13, { duration: 0.5 });
  }

  AS.views.geo = {
    async render() {
      AS.loading(true);
      try {
        const res = await AS.api("/stations/latest?" + AS.qs());
        data = res;
        initMap();
        draw();
        setTimeout(() => map && map.invalidateSize(), 60);
      } catch (err) {
        AS.toast(err.message || "Map data failed", "error");
      } finally {
        AS.loading(false);
      }
    },
    init() {
      document.querySelectorAll("#layerToggle button").forEach((btn) => {
        btn.addEventListener("click", () => {
          mode = btn.dataset.layer;
          document.querySelectorAll("#layerToggle button").forEach((b) => b.classList.toggle("is-active", b === btn));
          draw();
        });
      });
      const search = $("#mapSearch");
      if (search) search.addEventListener("input", (e) => filterCards(e.target.value));
    },
  };

  document.addEventListener("DOMContentLoaded", () => AS.views.geo.init());
})();
