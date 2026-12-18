/* ==========================================================================
   AeroSense — Air Quality Intelligence
   ========================================================================== */
(function () {
  "use strict";
  const { $, $$, fmt, shortDate, escapeHtml, icons } = AS.utils;
  let activePollutant = "PM25";

  function kpis(data) {
    const s = data.summary;
    const band = s.avg_aqi !== null ? AS.bands.aqiBand(s.avg_aqi) : null;
    const cards = [
      { label: "Average AQI", icon: "activity", value: fmt(s.avg_aqi, 1), unit: "index",
        foot: band ? `<span class="pill" data-color="${band.color}">${band.label}</span>` : "" },
      { label: "Peak AQI", icon: "arrow-up-right", value: fmt(s.max_aqi), unit: "index",
        foot: `<span>Highest recorded reading</span>` },
      { label: "Cleanest reading", icon: "arrow-down-right", value: fmt(s.min_aqi), unit: "index",
        foot: `<span>Lowest recorded reading</span>` },
      { label: "Stations", icon: "map-pin", value: fmt(s.stations), unit: "stations",
        foot: `<span>${fmt(s.observations)} observations in view</span>` },
    ];
    $("#aqKpis").innerHTML = cards.map((c) => `
      <article class="kpi">
        <div class="kpi__label"><i data-lucide="${c.icon}"></i>${escapeHtml(c.label)}</div>
        <div class="kpi__value"><strong>${c.value}</strong><span>${escapeHtml(c.unit)}</span></div>
        <div class="kpi__foot">${c.foot}</div>
      </article>`).join("");
    icons();
  }

  function panels(data) {
    const host = $("#pollutantPanels");
    host.innerHTML = Object.entries(data.pollutants).map(([key, p]) => {
      const pct = p.mean === null ? 0 : Math.min(100, (p.mean / (p.limit * 2)) * 100);
      const over = p.mean !== null && p.mean > p.limit;
      return `<button class="pollutant-card ${key === data.pollutant ? "is-active" : ""}" data-pollutant="${key}">
        <span class="pollutant-card__name">${escapeHtml(p.label)}</span>
        <span class="pollutant-card__val">${fmt(p.mean, 1)} <em>${escapeHtml(p.unit)}</em></span>
        <span class="pollutant-card__track"><i style="width:${Math.max(3, pct)}%;${over ? "background:#C0503C" : ""}"></i></span>
        <span class="pollutant-card__meta">min ${fmt(p.min, 1)} · max ${fmt(p.max, 1)} · ${fmt(p.valid)} readings</span>
      </button>`;
    }).join("");
    $$(".pollutant-card", host).forEach((btn) => {
      btn.addEventListener("click", () => {
        activePollutant = btn.dataset.pollutant;
        AS.views["air-quality"].render();
      });
    });
  }

  function charts(data) {
    const unit = data.unit;
    AS.chart("chartPollutantTrend", {
      type: "line",
      data: {
        labels: data.trend.map((p) => shortDate(p.date)),
        datasets: [{
          label: data.pollutant_label,
          data: data.trend.map((p) => p.value),
          borderColor: "#177D65", borderWidth: 2, pointRadius: 0, pointHoverRadius: 3,
          tension: 0.3, fill: true,
          backgroundColor: (ctx) => AS.gradient(ctx.chart.ctx, "#177D65"),
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          label: (c) => `${fmt(c.parsed.y, 1)} ${unit}`,
          title: (items) => `${data.pollutant_label} · ${shortDate(data.trend[items[0].dataIndex].date)}`,
        } } },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 7 } },
          y: { grid: { color: "#EDF1EE" }, title: { display: true, text: `${data.pollutant_label} (${unit})`, font: { size: 10 } } },
        },
        interaction: { intersect: false, mode: "index" },
      },
    });

    AS.chart("chartPollutantHist", {
      type: "bar",
      data: {
        labels: data.histogram.map((h) => `${fmt(h.bin_start, 0)}–${fmt(h.bin_end, 0)}`),
        datasets: [{
          label: "Observations",
          data: data.histogram.map((h) => h.count),
          backgroundColor: "#A6C96A", borderRadius: 4, barPercentage: 0.92, categoryPercentage: 0.95,
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          title: (items) => `${data.histogram[items[0].dataIndex].bin_start}–${data.histogram[items[0].dataIndex].bin_end} ${unit}`,
          label: (c) => `${fmt(c.parsed.y)} observations`,
        } } },
        scales: {
          x: { grid: { display: false }, ticks: { maxTicksLimit: 8, font: { size: 10 } } },
          y: { grid: { color: "#EDF1EE" }, title: { display: true, text: "Observations", font: { size: 10 } } },
        },
      },
    });

    AS.chart("chartAqiLine", {
      type: "line",
      data: {
        labels: data.aqi_trend.map((p) => shortDate(p.date)),
        datasets: [{
          data: data.aqi_trend.map((p) => p.value),
          borderColor: "#B7791F", borderWidth: 2, pointRadius: 0, tension: 0.3, fill: true,
          backgroundColor: (ctx) => AS.gradient(ctx.chart.ctx, "#B7791F"),
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          label: (c) => `AQI ${fmt(c.parsed.y, 1)} · ${data.aqi_trend[c.dataIndex].n} obs`,
        } } },
        scales: { x: { grid: { display: false }, ticks: { maxTicksLimit: 7 } },
                  y: { grid: { color: "#EDF1EE" }, ticks: { maxTicksLimit: 5 } } },
        interaction: { intersect: false, mode: "index" },
      },
    });

    AS.chart("chartAqiBars", {
      type: "bar",
      data: {
        labels: data.aqi_categories.map((c) => c.category),
        datasets: [{
          data: data.aqi_categories.map((c) => c.count),
          backgroundColor: data.aqi_categories.map((c) => AS.colorFor(c.color)),
          borderRadius: 5, barPercentage: 0.68,
        }],
      },
      options: {
        plugins: { tooltip: { callbacks: {
          label: (c) => `${fmt(c.parsed.y)} obs (${data.aqi_categories[c.dataIndex].share}%)`,
        } } },
        scales: { x: { grid: { display: false }, ticks: { font: { size: 10 } } },
                  y: { grid: { color: "#EDF1EE" }, ticks: { maxTicksLimit: 5 } } },
      },
    });
  }

  function ranking(data) {
    const tbody = $("#aqiRankTable tbody");
    if (!data.station_ranking.length) {
      tbody.innerHTML = '<tr><td colspan="8" class="empty-cell">No station has enough observations in this window</td></tr>';
      return;
    }
    tbody.innerHTML = data.station_ranking.map((r, i) => {
      const band = AS.bands.aqiBand(r.mean);
      return `<tr>
        <td class="mono">${i + 1}</td>
        <td><strong>${escapeHtml(r.station)}</strong> <span class="mono">${escapeHtml(r.id)}</span></td>
        <td>${escapeHtml(r.line)}</td>
        <td class="num">${fmt(r.mean, 1)}</td>
        <td class="num">${fmt(r.min, 1)}</td>
        <td class="num">${fmt(r.max, 1)}</td>
        <td class="num">${fmt(r.n)}</td>
        <td><span class="pill" data-color="${band.color}">${band.label}</span></td>
      </tr>`;
    }).join("");
  }

  AS.views["air-quality"] = {
    async render() {
      AS.loading(true);
      try {
        const data = await AS.api("/air-quality?" + AS.qs({ pollutant: activePollutant }));
        activePollutant = data.pollutant;
        $$("#pollutantTabs button").forEach((b) =>
          b.classList.toggle("is-active", b.dataset.pollutant === data.pollutant));
        kpis(data);
        panels(data);
        charts(data);
        ranking(data);
      } catch (err) {
        AS.toast(err.message || "Air quality view failed", "error");
      } finally {
        AS.loading(false);
      }
    },
    init() {
      $$("#pollutantTabs button").forEach((btn) => {
        btn.addEventListener("click", () => {
          activePollutant = btn.dataset.pollutant;
          AS.views["air-quality"].render();
        });
      });
    },
  };

  document.addEventListener("DOMContentLoaded", () => AS.views["air-quality"].init());
})();
