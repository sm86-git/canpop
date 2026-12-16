/**
 * Tab 3: Housing Starts vs. Household Formation (34100135),
 * Shelter CPI / Median After-Tax Income vs. Domestic Migration (18100005 / 11100190),
 * and Real GDP per Capita vs. Population Growth (36100222).
 */

import {
  FONT_MONO,
  PALETTE,
  baseLayout,
  clampJumpPeriod,
  fmtCurrency,
  fmtFixed,
  fmtInt,
  fmtSignedPct,
  formatYearRange,
  mountPlot,
  renderEmptyState,
  resolveSecondaryYear,
  rowOpacity,
  setBadge,
} from "./theme.js";

export function renderTabEconomy(balanceData, economyData, state, callbacks) {
  const periodNote = document.getElementById("gdp-period");
  if (periodNote) periodNote.textContent = "";
  const gdpSources = document.getElementById("gdp-sources");
  if (gdpSources) gdpSources.hidden = !economyData;
  if (!economyData) {
    for (const id of ["badge-housing", "badge-afford", "badge-gdp"]) {
      setBadge(document.getElementById(id), "unavailable", "Not built");
    }
    renderEmptyState(
      "chart-housing",
      "Economy dataset not included in this build",
      "Rebuild with --phases 1-4 to include Housing, CPI, Income, and GDP tables."
    );
    renderEmptyState("chart-afford", "Economy dataset not included", "Rebuild with --phases 1-4 to include CPI and Income.");
    renderEmptyState("chart-gdp", "Economy dataset not included", "Rebuild with --phases 1-4 to include Provincial GDP.");
    return;
  }

  const periodObj = balanceData.by_period[state.period];
  if (!periodObj) return;
  const provinceSet = new Set(balanceData.provinces);
  const rows = periodObj.rows
    .filter((r) => state.includeTerritories || provinceSet.has(r.geo))
    .map((r) => ({ ...r, label: balanceData.labels[r.geo] || r.geo }));

  if (!state.chart || state.chart === "housing") renderHousingPanel(economyData.housing_starts, rows, balanceData.periods, state, callbacks);
  if (!state.chart || state.chart === "afford") renderAffordPanel(economyData, rows, balanceData.periods, state, callbacks);
  if (!state.chart || state.chart === "gdp") renderGdpPanel(economyData.gdp, balanceData, state, callbacks, periodNote);
}

function renderHousingPanel(housingData, rows, availablePeriods, state, callbacks) {
  const el = document.getElementById("chart-housing");
  const badge = document.getElementById("badge-housing");
  if (!el || !window.Plotly) return;

  const periodMap = housingData.by_period[state.period];
  if (!periodMap) {
    const periods = housingData.periods || [];
    const latest = periods.length ? periods[periods.length - 1] : null;
    const jumpTarget = latest ? clampJumpPeriod(Number(latest.split("/")[0]), availablePeriods) : null;
    setBadge(
      badge,
      "unavailable",
      latest ? `Available ${periods[0]}–${latest}` : "No housing data"
    );
    renderEmptyState(
      "chart-housing",
      `Housing starts unavailable for ${state.period}`,
      housingData.note,
      jumpTarget,
      callbacks.onJumpPeriod
    );
    return;
  }

  const pts = rows
    .filter((r) => periodMap[r.geo] !== undefined && r.pop0 > 0)
    .map((r) => {
      const starts = periodMap[r.geo];
      const startsPer1k = (starts / r.pop0) * 1000.0;
      const demandPer1k = (r.tot / 2.4 / r.pop0) * 1000.0;
      return { ...r, starts, startsPer1k, demandPer1k };
    });

  if (!pts.length) {
    setBadge(badge, "unavailable", "No housing data for selection");
    renderEmptyState("chart-housing", `No housing starts for ${state.period}`, housingData.note);
    return;
  }

  const terrExcluded = state.includeTerritories && pts.length < rows.length;
  setBadge(
    badge,
    "aligned",
    terrExcluded ? `${state.period} (provinces only)` : `${state.period} (exact 4Q)`
  );

  const maxAxis = Math.max(
    ...pts.map((p) => Math.max(p.startsPer1k, p.demandPer1k, 1)),
    2
  ) * 1.12;
  const minX = Math.min(0, ...pts.map((p) => p.demandPer1k)) - 0.3;

  const trace = {
    type: "scatter",
    mode: "markers+text",
    x: pts.map((p) => p.demandPer1k),
    y: pts.map((p) => p.startsPer1k),
    text: pts.map((p) => p.label),
    textposition: "top center",
    textfont: { size: 10.5, color: PALETTE.text },
    customdata: pts.map((p) => ({
      geo: p.geo,
      label: p.label,
      starts: fmtInt(p.starts),
      starts1k: fmtFixed(p.startsPer1k, 2),
      demand1k: fmtFixed(p.demandPer1k, 2),
      totPct: fmtSignedPct(p.tot_pct, 2, p.tot),
    })),
    marker: {
      size: 13,
      color: pts.map((p) =>
        p.startsPer1k >= p.demandPer1k ? PALETTE.positive : PALETTE.negative
      ),
      opacity: pts.map((p) => rowOpacity(p.geo, state.focusGeo)),
      line: { color: PALETTE.barEdge, width: 1.1 },
    },
    hovertemplate:
      "<b>%{customdata.label}</b><br>" +
      "Housing Starts: %{customdata.starts} (%{customdata.starts1k} / 1k pop)<br>" +
      "Illustrative Demand (ΔPop ÷ 2.4): %{customdata.demand1k} / 1k pop<br>" +
      "Pop Growth: %{customdata.totPct}<extra></extra>",
  };

  const layout = baseLayout({
    height: 360,
    margin: { t: 22, r: 24, b: 50, l: 58 },
    shapes: [
      {
        type: "line",
        x0: Math.max(0, minX),
        y0: Math.max(0, minX),
        x1: maxAxis,
        y1: maxAxis,
        line: { color: PALETTE.textMuted, width: 1.3, dash: "dash" },
      },
    ],
    annotations: [
      {
        x: maxAxis * 0.82,
        y: maxAxis * 0.87,
        text: "1:1 supply parity",
        showarrow: false,
        font: { size: 10, color: PALETTE.textMuted },
      },
    ],
    xaxis: {
      title: { text: "Illustrative Household Demand (ΔPop ÷ 2.4 per 1,000)", font: { size: 11, color: PALETTE.textSec } },
      range: [minX, maxAxis],
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: {
      title: { text: "Housing Starts per 1,000 pop", font: { size: 11, color: PALETTE.textSec } },
      range: [0, maxAxis],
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

function renderAffordPanel(economyData, rows, availablePeriods, state, callbacks) {
  const el = document.getElementById("chart-afford");
  const badge = document.getElementById("badge-afford");
  const titleEl = document.getElementById("afford-title");
  const subEl = document.getElementById("afford-sub");
  if (!el || !window.Plotly) return;

  const isCpi = state.affordMetric === "cpi";
  const ds = isCpi ? economyData.cpi : economyData.income;
  const align = resolveSecondaryYear(state.period, ds.years, ds.target_mode, ds.max_lag_years);

  if (titleEl) {
    titleEl.textContent = isCpi
      ? "Shelter Inflation vs. Net Interprovincial Migration"
      : "Median After-Tax Income vs. Net Interprovincial Migration";
  }
  if (subEl) subEl.textContent = ds.note;

  if (align.status === "unavailable") {
    setBadge(badge, align.status, align.badgeText);
    renderEmptyState(
      "chart-afford",
      `${isCpi ? "Shelter CPI" : "Income"} data unavailable for ${state.period}`,
      `${ds.note} ${formatYearRange(align)}`,
      clampJumpPeriod(align.availableMax, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }

  const yrMap = ds.by_year[String(align.matchedYear)] || {};
  const pts = rows
    .map((r) => {
      const entry = yrMap[r.geo];
      const xVal = isCpi ? entry?.shelter : entry;
      if (xVal === null || xVal === undefined) return null;
      return { ...r, xVal, allCpi: isCpi ? entry?.all : null };
    })
    .filter(Boolean);

  if (!pts.length) {
    setBadge(badge, "unavailable", `No provincial ${isCpi ? "Shelter CPI" : "income"} (${align.matchedYear})`);
    renderEmptyState(
      "chart-afford",
      `Provincial ${isCpi ? "Shelter CPI" : "income"} unavailable for ${align.matchedYear}`,
      ds.note,
      clampJumpPeriod(align.availableMax, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }

  const terrNote = state.includeTerritories && pts.length < rows.length ? " · provinces only" : "";
  setBadge(badge, align.status, `${align.badgeText}${terrNote}`);

  const trace = {
    type: "scatter",
    mode: "markers+text",
    x: pts.map((p) => p.xVal),
    y: pts.map((p) => p.inter_pct),
    text: pts.map((p) => p.label),
    textposition: "top center",
    textfont: { size: 10.5, color: PALETTE.text },
    customdata: pts.map((p) => ({
      geo: p.geo,
      label: p.label,
      xFmt: isCpi ? fmtSignedPct(p.xVal, 2) : fmtCurrency(p.xVal),
      extra: isCpi ? `All-items CPI: ${fmtSignedPct(p.allCpi, 2)}` : `Units: ${ds.uom}`,
      interPct: fmtSignedPct(p.inter_pct, 2, p.inter),
    })),
    marker: {
      size: 13,
      color: pts.map((p) => (p.inter >= 0 ? PALETTE.intl : PALETTE.interprov)),
      opacity: pts.map((p) => rowOpacity(p.geo, state.focusGeo)),
      line: { color: PALETTE.barEdge, width: 1.1 },
    },
    hovertemplate:
      "<b>%{customdata.label}</b><br>" +
      `${isCpi ? "Shelter CPI YoY" : "Median After-Tax Income"} (${align.matchedYear}): %{customdata.xFmt}<br>` +
      "%{customdata.extra}<br>" +
      "Net Interprovincial: %{customdata.interPct}<extra></extra>",
  };

  const layout = baseLayout({
    height: 360,
    margin: { t: 22, r: 24, b: 50, l: 58 },
    xaxis: {
      title: {
        text: isCpi
          ? `Shelter CPI Annual Change % (${align.matchedYear})`
          : `Median After-Tax Income (${align.matchedYear}, ${ds.uom})`,
        font: { size: 11, color: PALETTE.textSec },
      },
      ticksuffix: isCpi ? "%" : "",
      tickprefix: isCpi ? "" : "$",
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: {
      title: { text: `Net Interprovincial Migration % (${state.period})`, font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.5,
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

function renderGdpPanel(gdpData, balanceData, state, callbacks, periodNote) {
  const availablePeriods = balanceData.periods;
  const el = document.getElementById("chart-gdp");
  const badge = document.getElementById("badge-gdp");
  if (!el || !window.Plotly) return;

  const align = resolveSecondaryYear(state.period, gdpData.years, gdpData.target_mode, gdpData.max_lag_years);
  const jumpStart =
    align.availableMax !== null
      ? gdpData.target_mode === "end_year"
        ? align.availableMax - 1
        : align.availableMax
      : null;

  if (align.status === "unavailable") {
    setBadge(badge, align.status, align.badgeText);
    renderEmptyState(
      "chart-gdp",
      `Provincial GDP unavailable for ${state.period}`,
      `${gdpData.note} ${formatYearRange(align)}`,
      clampJumpPeriod(jumpStart, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }

  // Match both axes to the population used in the GDP per capita denominator.
  const period = `${align.matchedYear - 1}/${align.matchedYear}`;
  const rows = balanceData.by_period[period]?.rows || [];
  const yrMap = gdpData.by_year[String(align.matchedYear)] || {};
  const pts = rows
    .filter((r) => state.includeTerritories || balanceData.provinces.includes(r.geo))
    .map((r) => {
      const g = yrMap[r.geo];
      if (!g || g.pc_yoy === null || g.pc_yoy === undefined) return null;
      return { ...r, label: balanceData.labels[r.geo] || r.geo, gdpPc: g.pc, gdpPcYoy: g.pc_yoy, gdpYoy: g.gdp_yoy };
    })
    .filter(Boolean);

  if (!pts.length) {
    setBadge(badge, "unavailable", `YoY unavailable (${align.matchedYear})`);
    renderEmptyState(
      "chart-gdp",
      `YoY Real GDP per capita unavailable for ${align.matchedYear}`,
      "A matching population period and consecutive GDP observations are required.",
      clampJumpPeriod(jumpStart, availablePeriods),
      callbacks.onJumpPeriod
    );
    return;
  }

  const selected = period === state.period ? "" : `GDP lags the selected period (${state.period}). `;
  if (periodNote) {
    periodNote.textContent = selected + `GDP per capita compares ${align.matchedYear} vs. ${align.matchedYear - 1}. ` +
      `Population growth covers ${period} (July to July).`;
  }
  setBadge(badge, align.status, `${period} · GDP ${align.badgeText}`);

  const trace = {
    type: "scatter",
    mode: "markers+text",
    x: pts.map((p) => p.tot_pct),
    y: pts.map((p) => p.gdpPcYoy),
    text: pts.map((p) => p.label),
    textposition: "top center",
    textfont: { size: 10.5, color: PALETTE.text },
    customdata: pts.map((p) => ({
      geo: p.geo,
      label: p.label,
      popPct: fmtSignedPct(p.tot_pct, 2, p.tot),
      pc: fmtCurrency(p.gdpPc),
      pcYoy: fmtSignedPct(p.gdpPcYoy, 2),
      gdpYoy: fmtSignedPct(p.gdpYoy, 2),
    })),
    marker: {
      size: pts.map((p) => Math.min(34, 10 + Math.max(0, (p.gdpPc - 35000) / 3500))),
      color: pts.map((p) => (p.gdpPcYoy >= 0 ? PALETTE.positive : PALETTE.negative)),
      opacity: pts.map((p) => rowOpacity(p.geo, state.focusGeo)),
      line: { color: PALETTE.barEdge, width: 1.1 },
    },
    hovertemplate:
      "<b>%{customdata.label}</b><br>" +
      `Real GDP/Capita (${align.matchedYear}, 2017$): <b>%{customdata.pc}</b><br>` +
      "Real GDP/Capita YoY: <b>%{customdata.pcYoy}</b><br>" +
      "Headline Real GDP YoY: %{customdata.gdpYoy}<br>" +
      `Population Growth (${period}): %{customdata.popPct}<extra></extra>`,
  };

  const layout = baseLayout({
    height: 360,
    margin: { t: 22, r: 28, b: 50, l: 60 },
    xaxis: {
      title: { text: `Annual Population Growth % (${period})`, font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.4,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: {
      title: { text: `Real GDP per Capita YoY % (${align.matchedYear})`, font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.4,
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
