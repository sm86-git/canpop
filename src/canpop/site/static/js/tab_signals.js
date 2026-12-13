/**
 * Tab 5: Structural Signals — second-order multi-year analytics derived client-side
 * from balance.json, migration.json, economy.json, and social.json (zero extra payload):
 *  5A. Rolling 4-Year Cumulative Housing Surplus / Backlog (34100135 vs. ΔPop ÷ 2.4)
 *  5B. 55-Year Working-Age Support Ratio (15–64 per 65+ senior, 17100005)
 *  5C. Real GDP per Capita Dilution & Rebound Trajectory (36100222)
 *  5D. Provincial NPR Permit Composition Share % (17100121)
 */

import {
  FONT_MONO,
  PALETTE,
  baseLayout,
  clampJumpPeriod,
  fmtFixed,
  fmtInt,
  fmtSignedInt,
  formatYearRange,
  mountPlot,
  parsePeriodYears,
  renderEmptyState,
  resolveSecondaryYear,
  rowOpacity,
  setBadge,
} from "./theme.js";

export function renderTabSignals(
  balanceData,
  migrationData,
  economyData,
  socialData,
  state,
  callbacks
) {
  const periodObj = balanceData.by_period[state.period];
  if (!periodObj) return;
  const provinceSet = new Set(balanceData.provinces);
  const rows = periodObj.rows
    .filter((r) => state.includeTerritories || provinceSet.has(r.geo))
    .map((r) => ({ ...r, label: balanceData.labels[r.geo] || r.geo }));

  renderHousingBacklogPanel(balanceData, economyData, rows, state, callbacks);
  renderSupportRatioPanel(balanceData, socialData, state);
  renderGdpTrajectoryPanel(balanceData, economyData, state);
  renderNprSharePanel(balanceData, migrationData, rows, state, callbacks);
}

function renderHousingBacklogPanel(balanceData, economyData, rows, state, callbacks) {
  const el = document.getElementById("chart-housing-backlog");
  const badge = document.getElementById("badge-housing-backlog");
  const titleEl = document.getElementById("housing-backlog-title");
  if (!el || !window.Plotly) return;

  if (!economyData?.housing_starts) {
    setBadge(badge, "unavailable", "Not built");
    renderEmptyState(
      "chart-housing-backlog",
      "Economy dataset not included in this build",
      "Rebuild with --phases 1-4 to compute the rolling 4-year housing backlog."
    );
    return;
  }

  const periods = balanceData.periods;
  const idx = periods.indexOf(state.period);
  if (idx < 3) {
    const earliestValid = periods.length >= 4 ? periods[3] : null;
    setBadge(badge, "unavailable", "Needs 4 consecutive periods");
    renderEmptyState(
      "chart-housing-backlog",
      `Insufficient prior history for 4-year window ending ${state.period}`,
      "Rolling 4-year cumulative housing backlog requires at least 4 consecutive demographic periods.",
      earliestValid,
      callbacks.onJumpPeriod
    );
    return;
  }

  const windowPeriods = periods.slice(idx - 3, idx + 1);
  const housingByPeriod = economyData.housing_starts.by_period;
  const allHaveHousing = windowPeriods.every((p) => Boolean(housingByPeriod[p]));
  if (!allHaveHousing) {
    const hPeriods = economyData.housing_starts.periods || [];
    const latestStart = hPeriods.length ? Number(hPeriods[hPeriods.length - 1].split("/")[0]) : null;
    setBadge(badge, "unavailable", "Incomplete 4-year housing data");
    renderEmptyState(
      "chart-housing-backlog",
      `Housing starts incomplete for ${windowPeriods[0]}–${state.period}`,
      economyData.housing_starts.note,
      clampJumpPeriod(latestStart, periods),
      callbacks.onJumpPeriod
    );
    return;
  }

  if (titleEl) {
    titleEl.textContent = `Rolling 4-Year Cumulative Housing Balance (${windowPeriods[0].slice(0, 4)}–${state.period.slice(5)})`;
  }

  const items = [];
  for (const r of rows) {
    let sumPop = 0;
    let sumStarts = 0;
    let complete = true;
    for (const p of windowPeriods) {
      const pRow = balanceData.by_period[p]?.rows?.find((x) => x.geo === r.geo);
      const hVal = housingByPeriod[p]?.[r.geo];
      if (!pRow || hVal === undefined) {
        complete = false;
        break;
      }
      sumPop += pRow.tot;
      sumStarts += hVal;
    }
    if (!complete) continue;
    const hhDemand = sumPop / 2.4;
    const gap = sumStarts - hhDemand;
    const ratio = hhDemand > 0 ? sumStarts / hhDemand : null;
    items.push({
      geo: r.geo,
      label: r.label,
      sumPop,
      hhDemand,
      sumStarts,
      gap,
      ratio,
    });
  }

  if (!items.length) {
    setBadge(badge, "unavailable", "No housing data for selection");
    renderEmptyState("chart-housing-backlog", "No provincial housing data available", "");
    return;
  }

  const isRatio = state.backlogMode === "ratio";
  const terrExcluded = state.includeTerritories && items.length < rows.length;
  const shrinkingItems = isRatio ? items.filter((d) => d.ratio === null) : [];
  const plotItems = isRatio ? items.filter((d) => d.ratio !== null) : items;

  if (!plotItems.length) {
    setBadge(badge, "lagged", `${windowPeriods[0].slice(0, 4)}–${state.period.slice(5)} (pop declined)`);
    renderEmptyState(
      "chart-housing-backlog",
      `Coverage ratio undefined for ${windowPeriods[0]}–${state.period}`,
      "Selected jurisdictions had net 4-year population decline (positive housing starts represent a net surplus; switch to Units Gap to view)."
    );
    return;
  }

  setBadge(
    badge,
    "aligned",
    `${windowPeriods[0].slice(0, 4)}–${state.period.slice(5)} (4 yrs${terrExcluded ? " · prov. only" : ""})`
  );

  const sorted = [...plotItems].sort((a, b) =>
    isRatio ? b.ratio - a.ratio : b.gap - a.gap
  );

  const trace = {
    type: "bar",
    orientation: "h",
    y: sorted.map((d) => d.label),
    x: sorted.map((d) => (isRatio ? d.ratio : d.gap)),
    customdata: sorted.map((d) => ({
      geo: d.geo,
      label: d.label,
      pop: fmtSignedInt(d.sumPop),
      demand: fmtInt(d.hhDemand),
      starts: fmtInt(d.sumStarts),
      gap: fmtSignedInt(d.gap),
      ratio: d.ratio !== null ? `${fmtFixed(d.ratio, 2)}×` : "—",
    })),
    marker: {
      color: sorted.map((d) =>
        (isRatio ? d.ratio >= 1.0 : d.gap >= 0) ? PALETTE.positive : PALETTE.negative
      ),
      opacity: sorted.map((d) => rowOpacity(d.geo, state.focusGeo)),
      line: { color: PALETTE.barEdge, width: 0.8 },
    },
    hovertemplate:
      "<b>%{customdata.label}</b> (4-Year Cumulative)<br>" +
      "4-Yr Pop Change: %{customdata.pop} (Illustrative Demand ÷ 2.4: %{customdata.demand})<br>" +
      "4-Yr Housing Starts: %{customdata.starts}<br>" +
      "Illustrative Gap: <b>%{customdata.gap}</b> (Coverage: <b>%{customdata.ratio}</b>)<extra></extra>",
  };

  const shapes = isRatio
    ? [
        {
          type: "line",
          x0: 1.0,
          x1: 1.0,
          y0: 0,
          y1: 1,
          yref: "paper",
          line: { color: PALETTE.zeroLine, width: 1.5, dash: "dash" },
        },
      ]
    : [];

  const annotations = shrinkingItems.length
    ? [
        {
          xref: "paper",
          yref: "paper",
          x: 0,
          y: 1.08,
          xanchor: "left",
          showarrow: false,
          font: { size: 10, color: PALETTE.textMuted },
          text: `Omits ${shrinkingItems.map((d) => d.label).join(", ")} (4-yr pop decline; see Units Gap for surplus).`,
        },
      ]
    : [];

  const layout = baseLayout({
    height: Math.max(360, 110 + sorted.length * 28),
    margin: { t: shrinkingItems.length ? 36 : 22, r: 24, b: 48, l: 155 },
    shapes,
    annotations,
    xaxis: {
      title: {
        text: isRatio
          ? "4-Year Coverage Ratio (Housing Starts ÷ Illustrative Demand [ΔPop ÷ 2.4]; 1.0× = parity)"
          : "4-Year Cumulative Balance (Housing Starts − Illustrative Demand [ΔPop ÷ 2.4], units)",
        font: { size: 11, color: PALETTE.textSec },
      },
      ticksuffix: isRatio ? "×" : "",
      zeroline: !isRatio,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.5,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: { autorange: "reversed", tickfont: { size: 11.5 } },
  });

  mountPlot(el, [trace], layout);
  if (typeof el.removeAllListeners === "function") el.removeAllListeners("plotly_click");
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}

function renderSupportRatioPanel(balanceData, socialData, state) {
  const el = document.getElementById("chart-support-ratio");
  const badge = document.getElementById("badge-support-ratio");
  if (!el || !window.Plotly) return;

  if (!socialData?.age) {
    setBadge(badge, "unavailable", "Not built");
    renderEmptyState(
      "chart-support-ratio",
      "Social dataset not included in this build",
      "Rebuild with --phases 1-4 to include Table 17-10-0005-01 age structure."
    );
    return;
  }

  const years = socialData.age.years;
  if (!years.length) {
    setBadge(badge, "unavailable", "No age data");
    renderEmptyState("chart-support-ratio", "Age data unavailable", "");
    return;
  }

  setBadge(badge, "aligned", `${years[0]}–${years[years.length - 1]} (Table 17-10-0005-01)`);

  const labels = balanceData.labels;
  const targetGeos = state.focusGeo
    ? [state.focusGeo]
    : ["Alberta", "Ontario", "Quebec", "Newfoundland and Labrador"];
  const colors = [PALETTE.interprov, PALETTE.intl, PALETTE.natural, PALETTE.negative];

  const seriesOf = (geo) =>
    years.map((y) => {
      const a = socialData.age.by_year[String(y)]?.[geo];
      if (!a || !a.s65 || a.s65 <= 0 || a.s15_64 === null || a.s15_64 === undefined) return null;
      return Number((a.s15_64 / a.s65).toFixed(2));
    });

  const traces = [
    {
      type: "scatter",
      mode: "lines",
      name: "Canada",
      x: years,
      y: seriesOf("Canada"),
      line: { color: PALETTE.text, width: 2.6, dash: "dot" },
      hovertemplate: "<b>Canada</b> (%{x}): <b>%{y:.2f}</b> workers / senior<extra></extra>",
    },
  ];

  targetGeos.forEach((geo, idx) => {
    const display = labels[geo] || geo;
    traces.push({
      type: "scatter",
      mode: "lines",
      name: display,
      x: years,
      y: seriesOf(geo),
      line: {
        color: colors[idx % colors.length],
        width: state.focusGeo === geo ? 3.2 : 2.1,
      },
      hovertemplate: `<b>${display}</b> (%{x}): <b>%{y:.2f}</b> workers / senior<extra></extra>`,
    });
  });

  // Align selected-period marker with Tab 4 age.target_mode ("start_year")
  const [y0] = parsePeriodYears(state.period);
  const shapes = years.includes(y0)
    ? [
        {
          type: "line",
          x0: y0,
          x1: y0,
          y0: 0,
          y1: 1,
          yref: "paper",
          line: { color: PALETTE.textMuted, width: 1.3, dash: "dash" },
        },
      ]
    : [];

  const layout = baseLayout({
    height: 360,
    margin: { t: 40, r: 22, b: 48, l: 56 },
    legend: { orientation: "h", x: 0, y: 1.14, font: { size: 11 } },
    shapes,
    xaxis: {
      title: { text: "Year (July 1)", font: { size: 11, color: PALETTE.textSec } },
      tickfont: { family: FONT_MONO, size: 10.5 },
      showgrid: false,
    },
    yaxis: {
      title: { text: "Working-Age (15–64) per Senior (65+)", font: { size: 11, color: PALETTE.textSec } },
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
  });

  mountPlot(el, traces, layout);
}

function renderGdpTrajectoryPanel(balanceData, economyData, state) {
  const el = document.getElementById("chart-gdp-trajectory");
  const badge = document.getElementById("badge-gdp-trajectory");
  if (!el || !window.Plotly) return;

  if (!economyData?.gdp) {
    setBadge(badge, "unavailable", "Not built");
    renderEmptyState(
      "chart-gdp-trajectory",
      "Economy dataset not included in this build",
      "Rebuild with --phases 1-4 to include Real GDP per capita trajectories."
    );
    return;
  }

  const allYears = economyData.gdp.years || [];
  if (!allYears.length) {
    setBadge(badge, "unavailable", "No GDP data");
    renderEmptyState("chart-gdp-trajectory", "GDP trajectory unavailable", "");
    return;
  }

  const years =
    state.gdpTrendWindow === "recent"
      ? allYears.filter((y) => y >= 2015)
      : allYears;
  setBadge(badge, "aligned", `${years[0]}–${years[years.length - 1]} (Chained 2017 $)`);

  const labels = balanceData.labels;
  const targetGeos = state.focusGeo
    ? [state.focusGeo]
    : ["Alberta", "Ontario", "British Columbia"];
  const colors = [PALETTE.interprov, PALETTE.intl, PALETTE.natural];

  const seriesOf = (geo) =>
    years.map((y) => economyData.gdp.by_year[String(y)]?.[geo]?.pc_yoy ?? null);

  const traces = [
    {
      type: "scatter",
      mode: "lines+markers",
      name: "Canada",
      x: years,
      y: seriesOf("Canada"),
      marker: { size: 5 },
      line: { color: PALETTE.text, width: 2.6, dash: "dot" },
      hovertemplate: "<b>Canada</b> (%{x}): <b>%{y:+.2f}%</b><extra></extra>",
    },
  ];

  targetGeos.forEach((geo, idx) => {
    const display = labels[geo] || geo;
    traces.push({
      type: "scatter",
      mode: "lines+markers",
      name: display,
      x: years,
      y: seriesOf(geo),
      marker: { size: 5 },
      line: {
        color: colors[idx % colors.length],
        width: state.focusGeo === geo ? 3.2 : 2.1,
      },
      hovertemplate: `<b>${display}</b> (%{x}): <b>%{y:+.2f}%</b><extra></extra>`,
    });
  });

  const [, y1] = parsePeriodYears(state.period);
  const shapes = years.includes(y1)
    ? [
        {
          type: "line",
          x0: y1,
          x1: y1,
          y0: 0,
          y1: 1,
          yref: "paper",
          line: { color: PALETTE.textMuted, width: 1.3, dash: "dash" },
        },
      ]
    : [];

  const layout = baseLayout({
    height: 360,
    margin: { t: 40, r: 22, b: 48, l: 56 },
    legend: { orientation: "h", x: 0, y: 1.14, font: { size: 11 } },
    shapes,
    xaxis: {
      title: { text: "Calendar Year", font: { size: 11, color: PALETTE.textSec } },
      tickfont: { family: FONT_MONO, size: 10.5 },
      showgrid: false,
    },
    yaxis: {
      title: { text: "Real GDP per Capita YoY %", font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.6,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
  });

  mountPlot(el, traces, layout);
}

function renderNprSharePanel(balanceData, migrationData, rows, state, callbacks) {
  const el = document.getElementById("chart-npr-share");
  const badge = document.getElementById("badge-npr-share");
  if (!el || !window.Plotly) return;

  if (!migrationData?.npr_permits) {
    setBadge(badge, "unavailable", "Not built");
    renderEmptyState(
      "chart-npr-share",
      "Migration dataset not included in this build",
      "Rebuild with --phases 1-4 to include Table 17-10-0121-01 NPR permit composition."
    );
    return;
  }

  const permits = migrationData.npr_permits;
  const dates = permits.dates || [];
  if (!dates.length) {
    setBadge(badge, "unavailable", "No permit data");
    renderEmptyState("chart-npr-share", "NPR permit data unavailable", "");
    return;
  }

  // Match July 1 of period end year via deterministic resolveSecondaryYear (max_lag = 2, no forward time-travel)
  const julyYears = dates
    .filter((d) => d.endsWith("-07-01"))
    .map((d) => Number(d.slice(0, 4)));
  const alignNpr = resolveSecondaryYear(state.period, julyYears, "end_year", 2);
  if (alignNpr.status === "unavailable") {
    setBadge(badge, "unavailable", alignNpr.badgeText);
    const jumpStart = alignNpr.availableMax !== null ? alignNpr.availableMax - 1 : null;
    renderEmptyState(
      "chart-npr-share",
      `NPR permit composition unavailable for ${state.period}`,
      `Table 17-10-0121-01 July 1 permit breakdowns. ${formatYearRange(alignNpr)}`,
      clampJumpPeriod(jumpStart, balanceData.periods),
      callbacks.onJumpPeriod
    );
    return;
  }

  const matchedDate = `${alignNpr.matchedYear}-07-01`;
  const dateIdx = dates.indexOf(matchedDate);
  setBadge(
    badge,
    alignNpr.status,
    alignNpr.status === "aligned" ? `${matchedDate} (aligned)` : `${matchedDate} (${alignNpr.badgeText})`
  );

  const items = rows
    .map((r) => {
      const s = permits.by_geo[r.geo];
      if (!s) return null;
      const tot = s.total?.[dateIdx];
      const work = s.work_only?.[dateIdx];
      const studyOnly = s.study_only?.[dateIdx];
      const workAndStudy = s.work_and_study?.[dateIdx];
      const asylum = s.asylum?.[dateIdx];
      const other = s.other?.[dateIdx];
      if (
        !tot ||
        tot <= 0 ||
        [work, studyOnly, workAndStudy, asylum, other].some((v) => v === null || v === undefined)
      ) {
        return null;
      }
      const study = studyOnly + workAndStudy;
      return {
        geo: r.geo,
        label: r.label,
        tot,
        workPct: (work / tot) * 100,
        studyPct: (study / tot) * 100,
        asylumPct: (asylum / tot) * 100,
        otherPct: (other / tot) * 100,
        work,
        study,
        asylum,
        other,
      };
    })
    .filter(Boolean)
    .sort((a, b) => b.asylumPct - a.asylumPct);

  if (!items.length) {
    setBadge(badge, "unavailable", `No permit rows (${matchedDate})`);
    renderEmptyState("chart-npr-share", "No NPR permit rows for selection", "");
    return;
  }

  const yLabels = items.map((d) => d.label);
  const opacities = items.map((d) => rowOpacity(d.geo, state.focusGeo));

  const makeShareTrace = (name, pctKey, cntKey, color) => ({
    type: "bar",
    orientation: "h",
    name,
    y: yLabels,
    x: items.map((d) => d[pctKey]),
    customdata: items.map((d) => ({
      geo: d.geo,
      label: d.label,
      pct: `${fmtFixed(d[pctKey], 1)}%`,
      cnt: fmtInt(d[cntKey]),
      tot: fmtInt(d.tot),
    })),
    marker: {
      color,
      opacity: opacities,
      line: { color: PALETTE.barEdge, width: 0.7 },
    },
    hovertemplate:
      `<b>%{customdata.label}</b> (${matchedDate})<br>` +
      `${name}: <b>%{customdata.pct}</b> (%{customdata.cnt} of %{customdata.tot})<extra></extra>`,
  });

  const traces = [
    makeShareTrace("Asylum & protected", "asylumPct", "asylum", PALETTE.permitAsylum),
    makeShareTrace("Study (+ dual)", "studyPct", "study", PALETTE.permitStudy),
    makeShareTrace("Work permit only", "workPct", "work", PALETTE.permitWork),
    makeShareTrace("Other", "otherPct", "other", PALETTE.permitOther),
  ];

  const layout = baseLayout({
    barmode: "stack",
    height: Math.max(360, 110 + items.length * 26),
    margin: { t: 42, r: 22, b: 48, l: 155 },
    legend: { orientation: "h", x: 0, y: 1.15, font: { size: 10.5 } },
    xaxis: {
      title: { text: `Share of Total NPR Stock % (${matchedDate}, ranked by Asylum share)`, font: { size: 11, color: PALETTE.textSec } },
      range: [0, 100.5],
      ticksuffix: "%",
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
