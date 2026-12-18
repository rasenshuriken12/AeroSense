/* ==========================================================================
   AeroSense — Noise Pollution Intelligence
   ========================================================================== */
(function () {
  "use strict";
  const { $, fmt, shortDate, escapeHtml, icons } = AS.utils;

  function kpis(data) {
    const k = data.kpis;
    const band = k.avg_noise_arithmetic !== null ? AS.bands.noiseBand(k.avg_noise_arithmetic) : null;
    const cards = [
      { label: "Average noise (arithmetic)", icon: "audio-lines", value: fmt(k.avg_noise_arithmetic, 1), unit: "dB(A)",
        foot: band ? `<span class="pill" data-color="${band.color}">${band.label}</span>` : "" },
      { label: "Energy-equivalent average", icon: "waves", value: fmt(k.avg_noise_energy_equivalent, 1), unit: "dB(A) Leq",
        foot: `<span>Logarithmic mean of the same readings</span>` },
      { label: "Loudest reading", icon: "arrow-up-right", value: fmt(k.max_noise, 1), unit: "dB(A)",
        foot: `<span>Quietest ${fmt(k.min_noise, 1)} dB(A)</span>` },
      { label: "Stations monitored", icon: "map-pin", value: fmt(k.stations), unit: "stations",
        foot: `<span>${fmt(k.observations)} observations</span>` },
    ];
    $("#noiseKpis").innerHTML = cards.map((c) => `
      <article class="kpi">
        <div class="kpi__label"><i data-lucide="${c.icon}"></i>${escapeHtml(c.label)}</div>
        <div class="kpi__value"><strong>${c.value}</strong><span>${escapeHtml(c.unit)}</span></div>
        <div class="kpi__foot">${c.foot}</div>
      </article>`).join("");
    icons();
  }

  function charts(data) {
    AS.chart("chartNoiseLine", {
      type: "line",
      data: {
        labels: data.trend.map((p) => shortDate(p.date)),
        datasets: [{
          data: data.trend.map((p) => p.value),
          borderColor: "#7C9A63", borderWidth: 2, pointRadius: 0, tension: 0.3, fill: true,
          backgroundColor: (ctx) => AS.gradient(ctx.chart.ctx, "#7C9A63"),
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          label: (c) => `${fmt(c.parsed.y, 1)} dB(A) · ${data.trend[c.dataIndex].n} obs`,
        } } },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 7 } },
          y: { grid: { color: "#EDF1EE" }, title: { display: true, text: "dB(A)", font: { size: 10 } } },
        },
        interaction: { intersect: false, mode: "index" },
      },
    });

    const rows = data.station_comparison.slice(0, 14);
    AS.chart("chartNoiseBars", {
      type: "bar",
      data: {
        labels: rows.map((r) => r.station + (rows.filter((x) => x.station === r.station).length > 1 ? ` (${r.line[0]})` : "")),
        datasets: [{
          data: rows.map((r) => r.mean),
          backgroundColor: rows.map((r) => AS.colorFor(AS.bands.noiseBand(r.mean).color)),
          borderRadius: 4, barPercentage: 0.72,
        }],
      },
      options: {
        indexAxis: "y",
        plugins: { tooltip: { callbacks: {
          label: (c) => `${fmt(c.parsed.x, 1)} dB(A) · ${rows[c.dataIndex].n} obs`,
        } } },
        scales: {
          x: { grid: { color: "#EDF1EE" }, min: 50, title: { display: true, text: "Mean dB(A)", font: { size: 10 } } },
          y: { grid: { display: false }, ticks: { font: { size: 10 } } },
        },
      },
    });

    AS.chart("chartNoiseCat", {
      type: "bar",
      data: {
        labels: data.categories.map((c) => c.category),
        datasets: [{
          data: data.categories.map((c) => c.count),
          backgroundColor: data.categories.map((c) => AS.colorFor(c.color)),
          borderRadius: 5, barPercentage: 0.6,
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          label: (c) => `${fmt(c.parsed.y)} obs (${data.categories[c.dataIndex].share}%)`,
        } } },
        scales: { x: { grid: { display: false } }, y: { grid: { color: "#EDF1EE" }, ticks: { maxTicksLimit: 5 } } },
      },
    });

    AS.chart("chartScatter", {
      type: "scatter",
      data: {
        datasets: [{
          data: data.scatter.map((p) => ({ x: p.noise, y: p.aqi, station: p.station, n: p.n })),
          backgroundColor: "#177D65", pointRadius: 5, pointHoverRadius: 7,
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          label: (c) => `${c.raw.station}: ${fmt(c.raw.x, 1)} dB(A), AQI ${fmt(c.raw.y, 1)}`,
        } } },
        scales: {
          x: { title: { display: true, text: "Mean noise dB(A)", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
          y: { title: { display: true, text: "Mean AQI", font: { size: 10 } }, grid: { color: "#EDF1EE" } },
        },
      },
    });
  }

  function renderRank(data) {
    const host = $("#noiseRank");
    if (!data.hotspots.length) {
      AS.emptyState(host, "Not enough data", "No station has 20 or more observations in this window.", "bar-chart-3");
      return;
    }
    const max = Math.max(...data.hotspots.map((h) => h.value), 1);
    host.innerHTML = data.hotspots.map((h, i) => `
      <div class="rank-row">
        <span class="rank-row__idx">${i + 1}</span>
        <span class="rank-row__name">${escapeHtml(h.station)} <em>${escapeHtml(h.id)} · ${escapeHtml(h.line)}</em></span>
        <span class="rank-row__bar"><i style="width:${(h.value / max) * 100}%;background:#7C9A63"></i></span>
        <span class="rank-row__val">${fmt(h.value, 1)}<span style="font-weight:500;color:#77837D"> dB(A)</span></span>
      </div>`).join("");
    $("#noiseMethodNote").textContent = data.notes.mean_method + " " + data.notes.categories;
  }

  AS.views.noise = {
    async render() {
      AS.loading(true);
      try {
        const data = await AS.api("/noise?" + AS.qs());
        kpis(data);
        charts(data);
        renderRank(data);
        const r = data.correlation.pearson_r;
        $("#corrChip").textContent = r === null ? "r not available"
          : `r = ${r} · ${data.correlation.n_stations} stations`;
      } catch (err) {
        AS.toast(err.message || "Noise view failed", "error");
      } finally {
        AS.loading(false);
      }
    },
  };
})();
