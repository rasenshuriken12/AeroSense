/* ==========================================================================
   AeroSense — Overview
   ========================================================================== */
(function () {
  "use strict";
  const { $, fmt, shortDate, escapeHtml, colorFor, icons } = AS.utils;

  const AQI_BANDS = [[50, "Good", "Green"], [100, "Moderate", "Yellow"], [150, "Poor", "Orange"],
                     [200, "Unhealthy", "Red"], [300, "Severe", "Purple"], [Infinity, "Hazardous", "Maroon"]];
  const NOISE_BANDS = [[30, "Faint", "Green"], [60, "Moderate", "Yellow"], [85, "Loud", "Orange"],
                       [110, "Very Loud", "Red"], [Infinity, "Painful/Harmful", "Purple"]];

  AS.bandFor = function (value, bands) {
    for (const [limit, label, color] of bands) if (value <= limit) return { label, color };
    return { label: "—", color: "Grey" };
  };
  const aqiBand = (v) => AS.bandFor(v, AQI_BANDS);
  const noiseBand = (v) => AS.bandFor(v, NOISE_BANDS);

  function kpiCard({ label, icon, value, unit, delta, deltaLabel, status, statusColor }) {
    let deltaHtml = "";
    if (delta !== null && delta !== undefined) {
      const dir = delta > 0.05 ? "is-up" : delta < -0.05 ? "is-down" : "is-flat";
      const arrow = delta > 0.05 ? "arrow-up-right" : delta < -0.05 ? "arrow-down-right" : "minus";
      deltaHtml = `<span class="kpi__delta ${dir}"><i data-lucide="${arrow}"></i>${delta > 0 ? "+" : ""}${fmt(delta, 1)}</span>`;
    }
    return `<article class="kpi">
      <div class="kpi__label"><i data-lucide="${icon}"></i>${escapeHtml(label)}</div>
      <div class="kpi__value"><strong>${value}</strong>${unit ? `<span>${unit}</span>` : ""}</div>
      <div class="kpi__foot">
        ${deltaHtml}
        ${deltaLabel ? `<span>${escapeHtml(deltaLabel)}</span>` : ""}
        ${status ? `<span class="pill" data-color="${statusColor || "Grey"}">${escapeHtml(status)}</span>` : ""}
      </div>
    </article>`;
  }

  function renderKpis(data) {
    const k = data.kpis;
    const hasPrev = k.prev_avg_aqi !== null && k.prev_avg_aqi !== undefined;
    const band = k.avg_aqi !== null ? aqiBand(k.avg_aqi) : null;
    const nband = k.avg_noise !== null ? noiseBand(k.avg_noise) : null;
    const deltaLabel = hasPrev ? `vs ${fmt(k.prev_avg_aqi, 1)} previous period` : "No earlier period in the dataset";

    $("#kpiGrid").innerHTML = [
      kpiCard({ label: "Average AQI", icon: "activity", value: fmt(k.avg_aqi, 1), unit: "index",
        delta: k.delta_aqi, deltaLabel, status: band ? band.label : null, statusColor: band ? band.color : "Grey" }),
      kpiCard({ label: "Average noise", icon: "audio-lines", value: fmt(k.avg_noise, 1), unit: "dB(A)",
        delta: k.delta_noise, deltaLabel: hasPrev ? `vs ${fmt(k.prev_avg_noise, 1)} dB(A)` : "Arithmetic mean of readings",
        status: nband ? nband.label : null, statusColor: nband ? nband.color : "Grey" }),
      kpiCard({ label: "Monitoring stations", icon: "map-pin", value: fmt(k.stations), unit: "stations",
        deltaLabel: `${fmt(k.station_names)} distinct station names` }),
      kpiCard({ label: "Observations", icon: "database", value: fmt(k.observations), unit: "records",
        deltaLabel: hasPrev ? `${fmt(k.prev_observations)} in previous period` : "Recorded observations in view" }),
    ].join("");
    icons();
  }

  function trendChart(canvasId, points, color, unit) {
    const labels = points.map((p) => shortDate(p.date));
    return AS.chart(canvasId, {
      type: "line",
      data: {
        labels,
        datasets: [{
          data: points.map((p) => p.value),
          borderColor: color,
          borderWidth: 2,
          pointRadius: 0,
          pointHoverRadius: 3,
          tension: 0.32,
          fill: true,
          backgroundColor: (ctx) => AS.gradient(ctx.chart.ctx, color),
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          label: (c) => `${fmt(c.parsed.y, 1)} ${unit} · ${points[c.dataIndex].n} obs`,
          title: (items) => shortDate(points[items[0].dataIndex].date),
        } } },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 8, autoSkip: true } },
          y: { grid: { color: "#EDF1EE" }, ticks: { maxTicksLimit: 5 }, beginAtZero: false },
        },
        interaction: { intersect: false, mode: "index" },
      },
    });
  }

  function mixChart(canvasId, rows, unitLabel) {
    if (!rows.length) return;
    AS.chart(canvasId, {
      type: "doughnut",
      data: {
        labels: rows.map((r) => r.category),
        datasets: [{
          data: rows.map((r) => r.count),
          backgroundColor: rows.map((r) => AS.colorFor(r.color)),
          borderColor: "#fff",
          borderWidth: 2,
          hoverOffset: 4,
        }],
      },
      options: {
        cutout: "62%",
        plugins: {
          legend: { display: true, position: "right",
            labels: { boxWidth: 8, boxHeight: 8, usePointStyle: true, pointStyle: "circle", padding: 10, font: { size: 11 } } },
          tooltip: { callbacks: { label: (c) => {
            const r = rows[c.dataIndex];
            return `${r.category}: ${fmt(r.count)} ${unitLabel} (${r.share}%)`;
          } } },
        },
      },
    });
  }

  function renderPollutants(pollutants) {
    const max = Math.max(...Object.values(pollutants).map((p) => p.mean || 0), 1);
    $("#pollutantList").innerHTML = Object.entries(pollutants).map(([key, p]) => `
      <div class="pollutant">
        <span class="pollutant__name">${escapeHtml(p.label)}</span>
        <span class="pollutant__val">${fmt(p.mean, 1)} <em style="font-style:normal;color:#77837D;font-weight:500">${escapeHtml(p.unit)}</em></span>
        <span class="pollutant__meta"><span>min ${fmt(p.min, 1)}</span><span>max ${fmt(p.max, 1)}</span></span>
        <span class="pollutant__track"><i style="width:${Math.max(3, (p.mean / max) * 100)}%"></i></span>
      </div>`).join("");
  }

  function renderHotspots(hostId, rows, unit, colorFn) {
    const host = $("#" + hostId);
    if (!rows.length) {
      AS.emptyState(host, "Not enough data", "No station has 20 or more observations in this window.", "bar-chart-3");
      return;
    }
    const max = Math.max(...rows.map((r) => r.value), 1);
    host.innerHTML = rows.map((r, i) => `
      <div class="rank-row">
        <span class="rank-row__idx">${i + 1}</span>
        <span class="rank-row__name">${escapeHtml(r.station)} <em>${escapeHtml(r.id)} · ${escapeHtml(r.line)}</em></span>
        <span class="rank-row__bar"><i style="width:${(r.value / max) * 100}%;background:${colorFn ? colorFn(r.value) : "#177D65"}"></i></span>
        <span class="rank-row__val">${fmt(r.value, 1)}<span style="font-weight:500;color:#77837D"> ${unit}</span></span>
      </div>`).join("");
  }

  function renderRecent(rows) {
    const tbody = $("#recentTable tbody");
    if (!rows.length) {
      tbody.innerHTML = '<tr><td colspan="7" class="empty-cell">No observations in this window</td></tr>';
      return;
    }
    tbody.innerHTML = rows.map((r) => `
      <tr>
        <td><strong>${escapeHtml(r.station)}</strong> <span class="mono">${escapeHtml(r.id)}</span></td>
        <td>${escapeHtml(r.line)}</td>
        <td class="mono">${escapeHtml(r.timestamp.replace("T", " ").slice(0, 16))}</td>
        <td class="num">${fmt(r.aqi)}</td>
        <td><span class="pill" data-color="${escapeHtml(r.aqi_color)}">${escapeHtml(r.aqi_category)}</span></td>
        <td class="num">${fmt(r.noise, 1)}</td>
        <td><span class="pill" data-color="${escapeHtml(r.noise_category === "Loud" ? "Orange" : r.noise_category === "Moderate" ? "Yellow" : "Green")}">${escapeHtml(r.noise_category)}</span></td>
      </tr>`).join("");
  }

  AS.views.overview = {
    async render() {
      AS.loading(true);
      try {
        const data = await AS.api("/overview?" + AS.qs());
        renderKpis(data);
        $("#aqiTrendChip").textContent = `${data.aqi_trend.length} ${AS.state.granularity} points`;
        $("#noiseTrendChip").textContent = `${data.noise_trend.length} ${AS.state.granularity} points`;
        trendChart("chartAqiTrend", data.aqi_trend, "#177D65", "AQI");
        trendChart("chartNoiseTrend", data.noise_trend, "#7C9A63", "dB(A)");
        mixChart("chartAqiMix", data.aqi_categories, "obs");
        mixChart("chartNoiseMix", data.noise_categories, "obs");
        renderPollutants(data.pollutants);
        renderHotspots("aqiHotspots", data.aqi_hotspots, "AQI", (v) => AS.colorFor(aqiBand(v).color));
        renderHotspots("noiseHotspots", data.noise_hotspots, "dB(A)", () => "#7C9A63");
        renderRecent(data.recent);
        AS.lastOverview = data;
      } catch (err) {
        AS.toast(err.message || "Overview failed to load", "error");
      } finally {
        AS.loading(false);
      }
    },
  };

  AS.bands = { aqiBand, noiseBand, AQI_BANDS, NOISE_BANDS };
})();
