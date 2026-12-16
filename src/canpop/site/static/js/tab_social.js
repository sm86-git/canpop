/**
 * Tab 4: Age Structure & Fertility vs. Natural Change (17100005 + 13100418),
 * Crime Severity Index (35100026), and CCHS Healthcare Access (13100905).
 */

import {
  FONT_MONO,
  PALETTE,
  baseLayout,
  clampJumpPeriod,
  fmtFixed,
  fmtSignedPct,
  formatYearRange,
  mountPlot,
  renderEmptyState,
  resolveSecondaryYear,
  rowOpacity,
  setBadge,
} from "./theme.js";

export function renderTabSocial(balanceData, socialData, state, callbacks) {
  if (!socialData) {
    for (const id of ["badge-age", "badge-crime", "badge-health"]) {
      setBadge(document.getElementById(id), "unavailable", "Not built");
    }
    renderEmptyState(
      "chart-age-fertility",
      "Social dataset not included in this build",
      "Rebuild with --phases 1-4 to include Age, Fertility, Crime Severity, and Healthcare Access."
    );
    renderEmptyState("chart-crime", "Social dataset not included", "Rebuild with --phases 1-4 to include Crime Severity Index.");
    renderEmptyState("chart-health", "Social dataset not included", "Rebuild with --phases 1-4 to include Healthcare Access.");
    return;
  }

  const periodObj = balanceData.by_period[state.period];
  if (!periodObj) return;
  const provinceSet = new Set(balanceData.provinces);
  const rows = periodObj.rows
    .filter((r) => state.includeTerritories || provinceSet.has(r.geo))
    .map((r) => ({ ...r, label: balanceData.labels[r.geo] || r.geo }));

  if (!state.chart || state.chart === "age-fertility") renderAgeFertilityPanel(socialData, rows, balanceData.periods, state, callbacks);
  if (!state.chart || state.chart === "crime") renderCrimePanel(socialData.crime, rows, balanceData.periods, state, callbacks);
  if (!state.chart || state.chart === "health") renderHealthPanel(socialData, rows, balanceData.periods, state, callbacks);
}

function renderAgeFertilityPanel(socialData, rows, availablePeriods, state, callbacks) {
  const el = document.getElementById("chart-age-fertility");
  const badge = document.getElementById("badge-age");
  const subEl = document.getElementById("age-fertility-sub");
  if (!el || !window.Plotly) return;

  const alignAge = resolveSecondaryYear(
    state.period,
    socialData.age.years,
    socialData.age.target_mode,
    socialData.age.max_lag_years
  );
  const alignTfr = resolveSecondaryYear(
    state.period,
    socialData.fertility.years,
    socialData.fertility.target_mode,
    socialData.fertility.max_lag_years
  );

  if (alignAge.status === "unavailable") {
    setBadge(badge, "unavailable", alignAge.badgeText);
    renderEmptyState(
      "chart-age-fertility",
      `Age structure unavailable for ${state.period}`,
      `${socialData.age.note} ${formatYearRange(alignAge)}`,
      clampJumpPeriod(alignAge.availableMax, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }

  const ageMap = socialData.age.by_year[String(alignAge.matchedYear)] || {};
  const hasTfr = alignTfr.status !== "unavailable";
  const tfrMap = hasTfr ? socialData.fertility.by_year[String(alignTfr.matchedYear)] || {} : {};

  // Worst-of badge severity: amber (lagged) if TFR is unavailable or either series is lagged
  const combinedStatus =
    !hasTfr || alignAge.status === "lagged" || alignTfr.status === "lagged"
      ? "lagged"
      : "aligned";
  setBadge(
    badge,
    combinedStatus,
    `Age ${alignAge.matchedYear} · TFR ${alignTfr.badgeText}`
  );

  const pts = rows
    .map((r) => {
      const a = ageMap[r.geo];
      if (!a || a.s65 === null || a.s65 === undefined) return null;
      return {
        ...r,
        s65: a.s65,
        s15_64: a.s15_64,
        med: a.med,
        tfr: hasTfr ? tfrMap[r.geo] ?? null : null,
      };
    })
    .filter(Boolean);

  if (!pts.length) {
    setBadge(badge, "unavailable", "No age data for selection");
    renderEmptyState("chart-age-fertility", `No age data for ${state.period}`, socialData.age.note);
    return;
  }

  const makeCustom = (p) => ({
    geo: p.geo,
    label: p.label,
    s65: fmtFixed(p.s65, 1, "%"),
    s15_64: fmtFixed(p.s15_64, 1, "%"),
    med: fmtFixed(p.med, 1, " yrs"),
    tfr: p.tfr !== null ? fmtFixed(p.tfr, 2) : "N/A",
    natPct: fmtSignedPct(p.nat_pct, 2, p.nat),
  });
  const hoverTpl =
    "<b>%{customdata.label}</b><br>" +
    "65+ Share: %{customdata.s65} | Working-age 15–64: %{customdata.s15_64}<br>" +
    "Median Age: %{customdata.med} | TFR: <b>%{customdata.tfr}</b><br>" +
    "Natural Change: <b>%{customdata.natPct}</b><extra></extra>";

  const colorByTfr = hasTfr && pts.some((p) => p.tfr !== null);
  if (subEl) {
    subEl.textContent = colorByTfr
      ? "65+ population share vs. natural change %, colored by Total Fertility Rate (replacement = 2.1)."
      : `65+ population share vs. natural change %, colored by Median Age (TFR ${alignTfr.badgeText}).`;
  }
  const mappedPts = colorByTfr ? pts.filter((p) => p.tfr !== null) : pts;
  const unmappedPts = colorByTfr ? pts.filter((p) => p.tfr === null) : [];

  const traces = [
    {
      type: "scatter",
      mode: "markers+text",
      name: colorByTfr ? "With TFR" : "Jurisdictions",
      showlegend: unmappedPts.length > 0,
      x: mappedPts.map((p) => p.s65),
      y: mappedPts.map((p) => p.nat_pct),
      text: mappedPts.map((p) => p.label),
      textposition: "top center",
      textfont: { size: 10.5, color: PALETTE.text },
      customdata: mappedPts.map(makeCustom),
      marker: {
        size: 13,
        color: colorByTfr ? mappedPts.map((p) => p.tfr) : mappedPts.map((p) => p.med),
        colorscale: [
          [0.0, PALETTE.natural],
          [0.5, PALETTE.interprov],
          [1.0, PALETTE.intl],
        ],
        colorbar: {
          title: { text: colorByTfr ? "Fertility (TFR)" : "Median Age", font: { size: 10.5 } },
          tickfont: { family: FONT_MONO, size: 10 },
          thickness: 12,
        },
        opacity: mappedPts.map((p) => rowOpacity(p.geo, state.focusGeo)),
        line: { color: PALETTE.barEdge, width: 1.1 },
      },
      hovertemplate: hoverTpl,
    },
  ];

  if (unmappedPts.length > 0) {
    traces.push({
      type: "scatter",
      mode: "markers+text",
      name: "TFR unavailable",
      showlegend: true,
      x: unmappedPts.map((p) => p.s65),
      y: unmappedPts.map((p) => p.nat_pct),
      text: unmappedPts.map((p) => p.label),
      textposition: "top center",
      textfont: { size: 10.5, color: PALETTE.textMuted },
      customdata: unmappedPts.map(makeCustom),
      marker: {
        size: 12,
        symbol: "circle-open",
        color: PALETTE.textMuted,
        opacity: unmappedPts.map((p) => rowOpacity(p.geo, state.focusGeo)),
        line: { color: PALETTE.textMuted, width: 2.0 },
      },
      hovertemplate: hoverTpl,
    });
  }

  const layout = baseLayout({
    height: 360,
    margin: { t: unmappedPts.length > 0 ? 38 : 22, r: 24, b: 50, l: 58 },
    legend: { orientation: "h", x: 0, y: 1.13, font: { size: 10.5 } },
    xaxis: {
      title: { text: `Population Aged 65+ Share % (${alignAge.matchedYear})`, font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: {
      title: { text: "Natural Change % (Births − Deaths)", font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.5,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
  });

  mountPlot(el, traces, layout);
  if (typeof el.removeAllListeners === "function") el.removeAllListeners("plotly_click");
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}

function renderCrimePanel(crimeData, rows, availablePeriods, state, callbacks) {
  const el = document.getElementById("chart-crime");
  const badge = document.getElementById("badge-crime");
  if (!el || !window.Plotly) return;

  const figures = document.getElementById("crime-figures");
  if (figures) figures.hidden = true;
  const align = resolveSecondaryYear(
    state.period,
    crimeData.years,
    crimeData.target_mode,
    crimeData.max_lag_years
  );
  setBadge(badge, align.status, align.badgeText);

  if (align.status === "unavailable") {
    renderEmptyState(
      "chart-crime",
      `Crime Severity Index unavailable for ${state.period}`,
      `${crimeData.note} ${formatYearRange(align)}`,
      clampJumpPeriod(align.availableMax, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }

  const yrMap = crimeData.by_year[String(align.matchedYear)] || {};
  const caCsi = yrMap.Canada?.csi ?? null;
  const pts = rows
    .map((r) => {
      const c = yrMap[r.geo];
      if (!c || c.csi === null || c.csi === undefined) return null;
      return { ...r, csi: c.csi, vcsi: c.vcsi };
    })
    .filter(Boolean)
    .sort((a, b) => b.csi - a.csi);

  if (!pts.length) {
    setBadge(badge, "unavailable", `No CSI data (${align.matchedYear})`);
    renderEmptyState("chart-crime", `No CSI data for ${align.matchedYear}`, crimeData.note);
    return;
  }

  if (figures) {
    const tbody = document.getElementById("crime-rows");
    tbody.replaceChildren();
    for (const point of pts) {
      const tr = tbody.insertRow();
      tr.insertCell().textContent = point.geo;
      tr.insertCell().textContent = fmtFixed(point.csi, 1);
      tr.insertCell().textContent = fmtFixed(point.vcsi, 1);
    }
    figures.querySelector("summary").textContent = "View crime severity figures · " + align.matchedYear;
    figures.hidden = false;
  }

  const yLabels = pts.map((p) => p.label);
  const opacities = pts.map((p) => rowOpacity(p.geo, state.focusGeo));

  const traces = [
    {
      type: "bar",
      orientation: "h",
      name: "Overall CSI",
      y: yLabels,
      x: pts.map((p) => p.csi),
      customdata: pts.map((p) => ({
        geo: p.geo,
        label: p.label,
        csi: fmtFixed(p.csi, 1),
        vcsi: fmtFixed(p.vcsi, 1),
        totPct: fmtSignedPct(p.tot_pct, 2, p.tot),
      })),
      marker: {
        color: PALETTE.interprov,
        opacity: opacities,
        line: { color: PALETTE.barEdge, width: 0.7 },
      },
      hovertemplate:
        `<b>%{customdata.label}</b> (${align.matchedYear})<br>` +
        "Overall CSI: <b>%{customdata.csi}</b> | Violent CSI: %{customdata.vcsi}<br>" +
        `Pop Growth (${state.period}): %{customdata.totPct}<extra></extra>`,
    },
    {
      type: "bar",
      orientation: "h",
      name: "Violent CSI",
      y: yLabels,
      x: pts.map((p) => p.vcsi),
      customdata: pts.map((p) => ({ geo: p.geo, label: p.label, vcsi: fmtFixed(p.vcsi, 1) })),
      marker: {
        color: PALETTE.natural,
        opacity: opacities,
        line: { color: PALETTE.barEdge, width: 0.7 },
      },
      hovertemplate: `<b>%{customdata.label}</b> — Violent CSI (${align.matchedYear}): %{customdata.vcsi}<extra></extra>`,
    },
  ];

  const shapes = caCsi !== null
    ? [
        {
          type: "line",
          x0: caCsi,
          x1: caCsi,
          y0: 0,
          y1: 1,
          yref: "paper",
          line: { color: PALETTE.text, width: 1.4, dash: "dash" },
        },
      ]
    : [];
  const annotations = caCsi !== null
    ? [
        {
          x: caCsi,
          y: 1.03,
          yref: "paper",
          text: `Canada: ${caCsi.toFixed(1)}`,
          showarrow: false,
          font: { size: 10, color: PALETTE.text },
        },
      ]
    : [];

  const layout = baseLayout({
    barmode: "group",
    height: Math.max(360, 115 + pts.length * 26),
    margin: { t: 42, r: 22, b: 44, l: 150 },
    legend: { orientation: "h", x: 0, y: 1.15, font: { size: 11 } },
    shapes,
    annotations,
    xaxis: {
      title: { text: `Crime Severity Index (${align.matchedYear}, 2006 Canada = 100)`, font: { size: 11, color: PALETTE.textSec } },
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: { autorange: "reversed", tickfont: { size: 11 } },
  });

  mountPlot(el, traces, layout);
  if (typeof el.removeAllListeners === "function") el.removeAllListeners("plotly_click");
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}

function renderHealthPanel(socialData, rows, availablePeriods, state, callbacks) {
  const el = document.getElementById("chart-health");
  const badge = document.getElementById("badge-health");
  if (!el || !window.Plotly) return;

  const healthData = socialData.health;
  const alignH = resolveSecondaryYear(
    state.period,
    healthData.years,
    healthData.target_mode,
    healthData.max_lag_years
  );
  const alignAge = resolveSecondaryYear(
    state.period,
    socialData.age.years,
    socialData.age.target_mode,
    socialData.age.max_lag_years
  );

  if (alignH.status === "unavailable") {
    setBadge(badge, "unavailable", alignH.badgeText);
    renderEmptyState(
      "chart-health",
      `CCHS Healthcare Access unavailable for ${state.period}`,
      `${healthData.note} ${formatYearRange(alignH)}`,
      clampJumpPeriod(alignH.availableMax, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }
  if (alignAge.status === "unavailable") {
    setBadge(badge, "unavailable", `Age: ${alignAge.badgeText}`);
    renderEmptyState(
      "chart-health",
      `Age structure unavailable for ${state.period}`,
      `${socialData.age.note} ${formatYearRange(alignAge)}`,
      clampJumpPeriod(alignAge.availableMax, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }

  const hMap = healthData.by_year[String(alignH.matchedYear)] || {};
  const ageMap = socialData.age.by_year[String(alignAge.matchedYear)] || {};
  const caWithout = hMap.Canada?.without_p ?? null;

  const pts = rows
    .map((r) => {
      const h = hMap[r.geo];
      const a = ageMap[r.geo];
      if (!h || !a || h.without_p === null || h.without_p === undefined || a.s65 === null || a.s65 === undefined) {
        return null;
      }
      return {
        ...r,
        withoutP: h.without_p,
        withP: h.with_p,
        ciLo: h.ci_lo ?? null,
        ciHi: h.ci_hi ?? null,
        s65: a.s65,
      };
    })
    .filter(Boolean);

  if (!pts.length) {
    setBadge(badge, "unavailable", `No CCHS data (${alignH.matchedYear})`);
    renderEmptyState("chart-health", `No CCHS healthcare access data for ${alignH.matchedYear}`, healthData.note);
    return;
  }

  const terrNote = state.includeTerritories && pts.length < rows.length ? " · provinces only" : "";
  const combinedStatus =
    alignH.status === "lagged" || alignAge.status === "lagged" ? "lagged" : "aligned";
  const ageSuffix = alignAge.status === "lagged" ? ` · Age ${alignAge.badgeText}` : "";
  setBadge(badge, combinedStatus, `${alignH.badgeText}${ageSuffix}${terrNote}`);

  const trace = {
    type: "scatter",
    mode: "markers+text",
    x: pts.map((p) => p.s65),
    y: pts.map((p) => p.withoutP),
    text: pts.map((p) => p.label),
    textposition: "top center",
    textfont: { size: 10.5, color: PALETTE.text },
    customdata: pts.map((p) => ({
      geo: p.geo,
      label: p.label,
      withoutP: fmtFixed(p.withoutP, 1, "%"),
      withP: fmtFixed(p.withP, 1, "%"),
      ciRange:
        p.ciLo !== null && p.ciHi !== null
          ? `95% CI: ${fmtFixed(p.ciLo, 1, "%")}–${fmtFixed(p.ciHi, 1, "%")}`
          : "95% CI: unavailable",
      s65: fmtFixed(p.s65, 1, "%"),
      totPct: fmtSignedPct(p.tot_pct, 2, p.tot),
    })),
    marker: {
      size: 14,
      color: pts.map((p) => p.tot_pct),
      colorscale: [
        [0.0, PALETTE.natural],
        [0.5, PALETTE.intl],
        [1.0, PALETTE.interprov],
      ],
      colorbar: {
        title: { text: "Pop Growth %", font: { size: 10.5 } },
        tickfont: { family: FONT_MONO, size: 10 },
        thickness: 12,
      },
      opacity: pts.map((p) => rowOpacity(p.geo, state.focusGeo)),
      line: { color: PALETTE.barEdge, width: 1.1 },
    },
    hovertemplate:
      "<b>%{customdata.label}</b><br>" +
      `Without Regular Provider (${alignH.matchedYear}): <b>%{customdata.withoutP}</b> (%{customdata.ciRange})<br>` +
      "With Regular Provider: %{customdata.withP}<br>" +
      `65+ Share (${alignAge.matchedYear}): %{customdata.s65}<br>` +
      `Pop Growth (${state.period}): %{customdata.totPct}<extra></extra>`,
  };

  const shapes = caWithout !== null
    ? [
        {
          type: "line",
          x0: 0,
          x1: 1,
          xref: "paper",
          y0: caWithout,
          y1: caWithout,
          line: { color: PALETTE.textMuted, width: 1.3, dash: "dash" },
        },
      ]
    : [];
  const annotations = caWithout !== null
    ? [
        {
          x: 0.99,
          xref: "paper",
          xanchor: "right",
          y: caWithout + 0.6,
          text: `Canada (excl. territories): ${caWithout.toFixed(1)}%`,
          showarrow: false,
          font: { size: 10, color: PALETTE.textMuted },
        },
      ]
    : [];

  const layout = baseLayout({
    height: 360,
    margin: { t: 24, r: 24, b: 50, l: 64 },
    shapes,
    annotations,
    xaxis: {
      title: { text: `Population Aged 65+ Share % (${alignAge.matchedYear})`, font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: {
      title: { text: `% Without Regular Healthcare Provider (${alignH.matchedYear})`, font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
  });

  mountPlot(el, [trace], layout);
  if (typeof el.removeAllListeners === "function") el.removeAllListeners("plotly_click");
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}
