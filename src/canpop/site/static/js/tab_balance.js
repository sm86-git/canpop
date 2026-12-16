/**
 * Tab 1: Demographic Balance hero chart, synchronized sortable table,
 * Permanent vs. NPR international split, and multi-year trajectory.
 */

import {
  FONT_MONO,
  PALETTE,
  baseLayout,
  fmtChurn,
  fmtInt,
  fmtSignedInt,
  fmtSignedPct,
  mountPlot,
  parsePeriodYears,
  rowOpacity,
} from "./theme.js";

function sortRows(rows, sortState) {
  const { key, dir } = sortState;
  const mult = dir === "asc" ? 1 : -1;
  return [...rows].sort((a, b) => {
    if (key === "geo") return a.label.localeCompare(b.label) * mult;
    const av = a[key];
    const bv = b[key];
    const aNull = av === null || av === undefined;
    const bNull = bv === null || bv === undefined;
    if (aNull && bNull) return 0;
    if (aNull) return 1;
    if (bNull) return -1;
    return (av - bv) * mult;
  });
}

export function renderTabBalance(balanceData, state, callbacks) {
  const periodObj = balanceData.by_period[state.period];
  if (!periodObj) return;

  const provinceSet = new Set(balanceData.provinces);
  const labels = balanceData.labels;

  // Filter rows by jurisdiction scope and attach display rank (1..N)
  const filtered = periodObj.rows
    .filter((r) => state.includeTerritories || provinceSet.has(r.geo))
    .map((r, idx) => ({
      ...r,
      rank: idx + 1,
      label: labels[r.geo] || r.geo,
      yLabel: `${String(idx + 1).padStart(2, "0")}  ${labels[r.geo] || r.geo}`,
      perm: r.imm - r.emig,
      perm_pct: ((r.imm - r.emig) / r.pop0) * 100.0,
      npr_pct: (r.npr / r.pop0) * 100.0,
    }));

  if (!state.chart || state.chart === "balance") renderBalanceChart(filtered, state, callbacks);
  if (!state.chart || state.chart === "table") renderBalanceTable(filtered, state, callbacks);
  if (!state.chart || state.chart === "npr-split") renderNprSplitChart(filtered, state, callbacks);
  if (!state.chart || state.chart === "trend") renderTrendChart(balanceData, filtered, state);
}

function renderBalanceChart(rows, state, callbacks) {
  const el = document.getElementById("chart-balance");
  if (!el || !window.Plotly) return;

  const isPct = state.scale === "pct";
  const hasResid = rows.some((r) => r.resid !== 0);
  const yLabels = rows.map((r) => r.yLabel);
  const opacities = rows.map((r) => rowOpacity(r.geo, state.focusGeo));

  const valOf = (r, pctKey, cntKey) => (isPct ? r[pctKey] : r[cntKey]);

  const makeBar = (name, pctKey, cntKey, color) => ({
    type: "bar",
    orientation: "h",
    name,
    y: yLabels,
    x: rows.map((r) => valOf(r, pctKey, cntKey)),
    customdata: rows.map((r) => ({
      geo: r.geo,
      label: r.label,
      pct: fmtSignedPct(r[pctKey], 2, r[cntKey]),
      cnt: fmtSignedInt(r[cntKey]),
    })),
    marker: {
      color,
      opacity: opacities,
      line: { color: PALETTE.barEdge, width: 0.9 },
    },
    hovertemplate:
      "<b>%{customdata.label}</b><br>" +
      `${name}: %{customdata.cnt} (%{customdata.pct})<extra></extra>`,
  });

  const traces = [
    makeBar("Net interprovincial", "inter_pct", "inter", PALETTE.interprov),
    makeBar("Net international (incl. NPRs)", "intl_pct", "intl", PALETTE.intl),
    makeBar("Natural change (births − deaths)", "nat_pct", "nat", PALETTE.natural),
  ];
  if (hasResid) {
    traces.push(makeBar("Statistical residual", "resid_pct", "resid", PALETTE.residual));
  }

  // Dark diamond markers for exact Total Net Change
  traces.push({
    type: "scatter",
    mode: "markers",
    name: isPct ? "Total net change (%)" : "Total net change",
    y: yLabels,
    x: rows.map((r) => (isPct ? r.tot_pct : r.tot)),
    customdata: rows.map((r) => ({
      geo: r.geo,
      label: r.label,
      tot: fmtSignedInt(r.tot),
      pct: fmtSignedPct(r.tot_pct, 2, r.tot),
      pop0: fmtInt(r.pop0),
      pop1: fmtInt(r.pop1),
      births: fmtInt(r.births),
      deaths: fmtInt(r.deaths),
      churn: fmtChurn(r.churn),
    })),
    marker: {
      symbol: "diamond",
      size: 10,
      color: PALETTE.diamond,
      opacity: opacities,
      line: { color: PALETTE.bg, width: 1.2 },
    },
    hovertemplate:
      "<b>%{customdata.label} — Total Net Change</b><br>" +
      "Net Change: <b>%{customdata.tot}</b> (<b>%{customdata.pct}</b>)<br>" +
      "Pop: %{customdata.pop0} → %{customdata.pop1}<br>" +
      "Births: %{customdata.births} | Deaths: %{customdata.deaths}<br>" +
      "Gross Churn: %{customdata.churn}<extra></extra>",
  });

  const [y0] = parsePeriodYears(state.period);
  const height = Math.max(410, 125 + rows.length * 34);
  const layout = baseLayout({
    barmode: "relative",
    height,
    margin: { t: 46, r: 22, b: 48, l: 175 },
    legend: {
      orientation: "h",
      x: 0,
      y: 1.13,
      font: { size: 11.5 },
      bgcolor: "rgba(0,0,0,0)",
    },
    xaxis: {
      title: {
        text: isPct
          ? `Contribution as % of ${state.startLabel || `July 1, ${y0}`} population`
          : `Population change (persons, ${state.period})`,
        font: { size: 11.5, color: PALETTE.textSec },
      },
      ticksuffix: isPct ? "%" : "",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.6,
      gridcolor: PALETTE.grid,
      gridwidth: 0.8,
      tickfont: { family: FONT_MONO, size: 11, color: PALETTE.textSec },
    },
    yaxis: {
      autorange: "reversed",
      tickfont: { size: 12, color: PALETTE.text },
      showgrid: false,
    },
  });

  mountPlot(el, traces, layout);
  if (typeof el.removeAllListeners === "function") {
    el.removeAllListeners("plotly_click");
  }
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}

function renderBalanceTable(rows, state, callbacks) {
  const tbody = document.getElementById("balance-tbody");
  if (!tbody) return;
  const sorted = sortRows(rows, state.tableSort);

  document.querySelectorAll("#balance-table th[data-sort]").forEach((th) => {
    const baseLabel = th.dataset.baseLabel || th.textContent.replace(/\s*[▲▼]$/, "");
    th.dataset.baseLabel = baseLabel;
    if (th.dataset.sort === state.tableSort.key) {
      const isAsc = state.tableSort.dir === "asc";
      th.setAttribute("aria-sort", isAsc ? "ascending" : "descending");
      th.textContent = `${baseLabel} ${isAsc ? "▲" : "▼"}`;
    } else {
      th.setAttribute("aria-sort", "none");
      th.textContent = baseLabel;
    }
  });

  tbody.innerHTML = "";
  const makeCell = (text, cls = "", bold = false) => {
    const td = document.createElement("td");
    if (cls) td.className = cls;
    if (bold) {
      const strong = document.createElement("strong");
      strong.textContent = text;
      td.appendChild(strong);
    } else {
      td.textContent = text;
    }
    return td;
  };

  for (const r of sorted) {
    const tr = document.createElement("tr");
    tr.tabIndex = 0;
    if (state.focusGeo) {
      tr.className = r.geo === state.focusGeo ? "focused" : "dimmed";
    }
    const numNeg = r.tot < 0 ? "num neg" : "num";
    tr.appendChild(makeCell(String(r.rank).padStart(2, "0"), "num"));
    tr.appendChild(makeCell(r.label));
    tr.appendChild(makeCell(fmtInt(r.births), "num"));
    tr.appendChild(makeCell(fmtInt(r.deaths), "num"));
    tr.appendChild(makeCell(fmtSignedInt(r.tot), numNeg));
    tr.appendChild(makeCell(fmtSignedPct(r.tot_pct, 2, r.tot), numNeg, true));
    tr.appendChild(makeCell(fmtChurn(r.churn), "num"));
    if (state.startLabel) tr.appendChild(makeCell(r.starts == null ? "—" : fmtInt(r.starts), "num"));
    tr.addEventListener("click", () => callbacks.onToggleFocus(r.geo));
    tr.addEventListener("keydown", (evt) => {
      if (evt.key === "Enter" || evt.key === " ") {
        evt.preventDefault();
        callbacks.onToggleFocus(r.geo);
      }
    });
    tbody.appendChild(tr);
  }
}

function renderNprSplitChart(rows, state, callbacks) {
  const el = document.getElementById("chart-npr-split");
  if (!el || !window.Plotly) return;

  const isPct = state.scale === "pct";
  const yLabels = rows.map((r) => r.label);
  const opacities = rows.map((r) => rowOpacity(r.geo, state.focusGeo));

  const traces = [
    {
      type: "bar",
      orientation: "h",
      name: "Permanent (Immigrants − Net Emig.)",
      y: yLabels,
      x: rows.map((r) => (isPct ? r.perm_pct : r.perm)),
      customdata: rows.map((r) => ({
        geo: r.geo,
        label: r.label,
        imm: fmtInt(r.imm),
        emig: fmtInt(r.emig),
        perm: fmtSignedInt(r.perm),
        pct: fmtSignedPct(r.perm_pct, 2, r.perm),
      })),
      marker: {
        color: PALETTE.intl,
        opacity: opacities,
        line: { color: PALETTE.barEdge, width: 0.8 },
      },
      hovertemplate:
        "<b>%{customdata.label} — Permanent Net</b><br>" +
        "Net Permanent: %{customdata.perm} (%{customdata.pct})<br>" +
        "Immigrants: %{customdata.imm} | Net Emigration: %{customdata.emig}<extra></extra>",
    },
    {
      type: "bar",
      orientation: "h",
      name: "Net Non-Permanent Residents (NPRs)",
      y: yLabels,
      x: rows.map((r) => (isPct ? r.npr_pct : r.npr)),
      customdata: rows.map((r) => ({
        geo: r.geo,
        label: r.label,
        npr: fmtSignedInt(r.npr),
        pct: fmtSignedPct(r.npr_pct, 2, r.npr),
      })),
      marker: {
        color: PALETTE.interprov,
        opacity: opacities,
        line: { color: PALETTE.barEdge, width: 0.8 },
      },
      hovertemplate:
        "<b>%{customdata.label} — Net NPRs</b><br>" +
        "Net NPRs: %{customdata.npr} (%{customdata.pct})<extra></extra>",
    },
  ];

  const layout = baseLayout({
    barmode: "relative",
    height: Math.max(360, 110 + rows.length * 28),
    margin: { t: 40, r: 20, b: 44, l: 150 },
    legend: { orientation: "h", x: 0, y: 1.13, font: { size: 11 } },
    xaxis: {
      title: {
        text: isPct ? "% of starting population" : "Persons",
        font: { size: 11, color: PALETTE.textSec },
      },
      ticksuffix: isPct ? "%" : "",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.4,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: { autorange: "reversed", tickfont: { size: 11.5 } },
  });

  mountPlot(el, traces, layout);
  if (typeof el.removeAllListeners === "function") {
    el.removeAllListeners("plotly_click");
  }
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}

function renderTrendChart(balanceData, currentRows, state) {
  const el = document.getElementById("chart-trend");
  if (!el || !window.Plotly) return;

  let periods = balanceData.periods;
  if (state.trendWindow === "recent") {
    if (state.startLabel) {
      const end = Math.max(12, periods.indexOf(state.period) + 1);
      periods = periods.slice(end - 12, end);
    } else {
      periods = periods.filter((p) => parsePeriodYears(p)[0] >= 2015);
    }
  }
  const labels = balanceData.labels;

  // Show Canada + focused jurisdiction (or top 2 + Ontario + British Columbia by default)
  const targetGeos = state.focusGeo
    ? [state.focusGeo]
    : [
        currentRows[0]?.geo,
        currentRows[1]?.geo,
        "Ontario",
        "British Columbia",
      ].filter((g, i, arr) => g && arr.indexOf(g) === i);

  const lineColors = [PALETTE.interprov, PALETTE.intl, PALETTE.natural, PALETTE.negative];
  const traces = [
    {
      type: "scatter",
      mode: "lines",
      name: "Canada (National)",
      x: periods,
      y: periods.map((p) => balanceData.by_period[p]?.canada?.tot_pct ?? null),
      line: { color: PALETTE.text, width: 2.6, dash: "dot" },
      hovertemplate: "<b>Canada</b> (%{x}): %{y:+.2f}%<extra></extra>",
    },
  ];

  targetGeos.forEach((geo, idx) => {
    const yVals = periods.map((p) => {
      const r = balanceData.by_period[p]?.rows?.find((item) => item.geo === geo);
      return r ? r.tot_pct : null;
    });
    traces.push({
      type: "scatter",
      mode: "lines+markers",
      name: labels[geo] || geo,
      x: periods,
      y: yVals,
      marker: { size: 5 },
      line: {
        color: lineColors[idx % lineColors.length],
        width: state.focusGeo === geo ? 3.2 : 2.1,
      },
      hovertemplate: `<b>${labels[geo] || geo}</b> (%{x}): %{y:+.2f}%<extra></extra>`,
    });
  });

  const shapes = periods.includes(state.period)
    ? [
        {
          type: "line",
          x0: state.period,
          x1: state.period,
          y0: 0,
          y1: 1,
          yref: "paper",
          line: { color: PALETTE.textMuted, width: 1.4, dash: "dash" },
        },
      ]
    : [];

  const layout = baseLayout({
    height: 360,
    margin: { t: 40, r: 20, b: 56, l: 54 },
    legend: { orientation: "h", x: 0, y: 1.13, font: { size: 11 } },
    shapes,
    xaxis: {
      tickangle: -35,
      tickfont: { family: FONT_MONO, size: 10 },
      showgrid: false,
    },
    yaxis: {
      title: { text: state.mode === "quarter" ? "Quarterly growth %" : "12-month growth %", font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
  });

  mountPlot(el, traces, layout);
}
