/**
 * Tab 2: Interprovincial Origin–Destination Corridors (17100022),
 * Gross Mobility vs. Net Interprovincial Quadrant (17100021),
 * and Quarterly NPR Permit-Type Mix (17100121).
 */

import {
  FONT_MONO,
  PALETTE,
  baseLayout,
  fmtChurn,
  fmtFixed,
  fmtInt,
  fmtSignedInt,
  fmtSignedPct,
  mountPlot,
  renderEmptyState,
  rowOpacity,
} from "./theme.js";

export function renderTabMigration(balanceData, migrationData, state, callbacks) {
  if (!migrationData) {
    renderEmptyState(
      "chart-corridors",
      "Migration dataset not included in this build",
      "Rebuild with --phases 1-4 to include Tables 17-10-0022-01 and 17-10-0121-01."
    );
    renderEmptyState("chart-churn-quadrant", "Migration dataset not included", "");
    renderEmptyState("chart-npr-permits", "NPR permit dataset not included", "");
    return;
  }

  const periodObj = balanceData.by_period[state.period];
  if (!periodObj) return;
  const provinceSet = new Set(balanceData.provinces);
  const rows = periodObj.rows
    .filter((r) => state.includeTerritories || provinceSet.has(r.geo))
    .map((r) => ({ ...r, label: balanceData.labels[r.geo] || r.geo }));

  if (!state.chart || state.chart === "corridors") renderCorridors(migrationData, rows, state, callbacks);
  if (!state.chart || state.chart === "churn-quadrant") renderChurnQuadrant(rows, state, callbacks);
  if (!state.chart || state.chart === "npr-permits") renderNprPermits(migrationData, balanceData.labels, state);
}

function renderCorridors(migrationData, rows, state, callbacks) {
  const el = document.getElementById("chart-corridors");
  const titleEl = document.getElementById("corridor-title");
  const subEl = document.getElementById("corridor-sub");
  if (!el || !window.Plotly) return;

  const rawFlows = migrationData.flows[state.period];
  if (!rawFlows || !rows.length) {
    renderEmptyState(
      "chart-corridors",
      `No origin–destination matrix for ${state.period}`,
      "Select another period to inspect bilateral interprovincial flows."
    );
    return;
  }

  const geos = rows.map((r) => r.geo);
  const geoSet = new Set(geos);
  const allGeos = migrationData.geos;
  const labels = migrationData.labels;

  // Build bilateral inflow lookup: flow[orig][dest]
  const flow = {};
  for (const g of geos) flow[g] = {};
  for (const [oi, di, cnt] of rawFlows) {
    const o = allGeos[oi];
    const d = allGeos[di];
    if (geoSet.has(o) && geoSet.has(d)) {
      flow[o][d] = (flow[o][d] || 0) + cnt;
    }
  }

  if (state.corridorView === "heatmap") {
    if (titleEl) titleEl.textContent = `Interprovincial Net Flow Matrix (${state.period})`;
    if (subEl) {
      subEl.textContent =
        "Cell value = Net gain to Column destination from Row origin (Blue = destination gained, red = origin gained).";
    }

    // Order by net interprovincial descending for cleaner structure
    const ordered = [...rows].sort((a, b) => b.inter - a.inter).map((r) => r.geo);
    const shortLabels = ordered.map((g) => labels[g] || g);
    const z = [];
    const custom = [];
    let maxAbs = 1;

    for (const orig of ordered) {
      const zRow = [];
      const cRow = [];
      for (const dest of ordered) {
        if (orig === dest) {
          zRow.push(null);
          cRow.push({ orig: labels[orig], dest: labels[dest], fIn: "—", fOut: "—", net: "—" });
        } else {
          const toDest = flow[orig][dest] || 0;
          const toOrig = flow[dest][orig] || 0;
          const netToDest = toDest - toOrig;
          maxAbs = Math.max(maxAbs, Math.abs(netToDest));
          zRow.push(netToDest);
          cRow.push({
            orig: labels[orig],
            dest: labels[dest],
            fIn: fmtInt(toDest),
            fOut: fmtInt(toOrig),
            net: fmtSignedInt(netToDest),
          });
        }
      }
      z.push(zRow);
      custom.push(cRow);
    }

    const trace = {
      type: "heatmap",
      x: shortLabels,
      y: shortLabels,
      z,
      zmin: -maxAbs,
      zmax: maxAbs,
      customdata: custom,
      colorscale: [
        [0.0, "#DC2626"],
        [0.5, "#F8FAFC"],
        [1.0, "#2563EB"],
      ],
      colorbar: {
        title: { text: "Net to Col", font: { size: 11 } },
        tickfont: { family: FONT_MONO, size: 10 },
        thickness: 12,
      },
      hovertemplate:
        "<b>%{customdata.orig} → %{customdata.dest}</b><br>" +
        "Moves to %{customdata.dest}: %{customdata.fIn}<br>" +
        "Moves to %{customdata.orig}: %{customdata.fOut}<br>" +
        "Net to %{customdata.dest}: <b>%{customdata.net}</b><extra></extra>",
    };

    const focusIdx = state.focusGeo ? ordered.indexOf(state.focusGeo) : -1;
    const shapes = focusIdx >= 0
      ? [
          {
            type: "rect",
            xref: "paper",
            yref: "y",
            x0: 0,
            x1: 1,
            y0: focusIdx - 0.5,
            y1: focusIdx + 0.5,
            line: { color: PALETTE.text, width: 2 },
            fillcolor: "rgba(0,0,0,0)",
          },
          {
            type: "rect",
            xref: "x",
            yref: "paper",
            x0: focusIdx - 0.5,
            x1: focusIdx + 0.5,
            y0: 0,
            y1: 1,
            line: { color: PALETTE.text, width: 2 },
            fillcolor: "rgba(0,0,0,0)",
          },
        ]
      : [];

    const layout = baseLayout({
      height: 450,
      margin: { t: 18, r: 20, b: 105, l: 145 },
      shapes,
      xaxis: { tickangle: -38, tickfont: { size: 10.5 }, title: { text: "Destination", font: { size: 11 } } },
      yaxis: { autorange: "reversed", tickfont: { size: 10.5 }, title: { text: "Origin", font: { size: 11 } } },
    });

    mountPlot(el, [trace], layout);
    if (typeof el.removeAllListeners === "function") {
      el.removeAllListeners("plotly_click");
    }
    return;
  }

  // Bilateral bars mode for focused jurisdiction (or top interprovincial gainer)
  const targetGeo =
    state.focusGeo && geoSet.has(state.focusGeo)
      ? state.focusGeo
      : [...rows].sort((a, b) => b.inter - a.inter)[0].geo;
  const targetLabel = labels[targetGeo] || targetGeo;
  if (titleEl) titleEl.textContent = `Bilateral Net Corridors — ${targetLabel} (${state.period})`;
  if (subEl) {
    subEl.textContent = `Net interprovincial migrants gained/lost by ${targetLabel} against each partner jurisdiction.`;
  }

  const partners = geos
    .filter((g) => g !== targetGeo)
    .map((partner) => {
      const inflow = flow[partner][targetGeo] || 0;
      const outflow = flow[targetGeo][partner] || 0;
      return {
        geo: partner,
        label: labels[partner] || partner,
        inflow,
        outflow,
        net: inflow - outflow,
      };
    })
    .sort((a, b) => b.net - a.net);

  const trace = {
    type: "bar",
    orientation: "h",
    y: partners.map((p) => p.label),
    x: partners.map((p) => p.net),
    customdata: partners.map((p) => ({
      geo: p.geo,
      partner: p.label,
      inflow: fmtInt(p.inflow),
      outflow: fmtInt(p.outflow),
      net: fmtSignedInt(p.net),
    })),
    marker: {
      color: partners.map((p) => (p.net >= 0 ? PALETTE.intl : PALETTE.interprov)),
      line: { color: PALETTE.barEdge, width: 0.8 },
    },
    hovertemplate:
      `<b>${targetLabel} ↔ %{customdata.partner}</b><br>` +
      `Into ${targetLabel}: %{customdata.inflow}<br>` +
      `Out to %{customdata.partner}: %{customdata.outflow}<br>` +
      `Net for ${targetLabel}: <b>%{customdata.net}</b><extra></extra>`,
  };

  const layout = baseLayout({
    height: 450,
    margin: { t: 20, r: 24, b: 48, l: 155 },
    xaxis: {
      title: { text: `Net migrants gained by ${targetLabel}`, font: { size: 11, color: PALETTE.textSec } },
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.5,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: { autorange: "reversed", tickfont: { size: 11.5 } },
  });

  mountPlot(el, [trace], layout);
  if (typeof el.removeAllListeners === "function") {
    el.removeAllListeners("plotly_click");
  }
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}

function renderChurnQuadrant(rows, state, callbacks) {
  const el = document.getElementById("chart-churn-quadrant");
  if (!el || !window.Plotly) return;
  if (!rows.length) {
    renderEmptyState("chart-churn-quadrant", "No interprovincial data", "Select a valid period.");
    return;
  }

  const maxGross = Math.max(...rows.map((r) => (r.in_m || 0) + (r.out_m || 0)), 1);
  const trace = {
    type: "scatter",
    mode: "markers+text",
    x: rows.map((r) => r.gross_pct),
    y: rows.map((r) => r.inter_pct),
    text: rows.map((r) => r.label),
    textposition: "top center",
    textfont: { size: 10.5, color: PALETTE.text },
    customdata: rows.map((r) => ({
      geo: r.geo,
      label: r.label,
      inM: fmtInt(r.in_m),
      outM: fmtInt(r.out_m),
      net: fmtSignedInt(r.inter),
      grossPct: fmtFixed(r.gross_pct, 2, "%"),
      netPct: fmtSignedPct(r.inter_pct, 2, r.inter),
      churn: fmtChurn(r.churn),
    })),
    marker: {
      size: rows.map((r) => 11 + Math.sqrt((r.in_m + r.out_m) / maxGross) * 28),
      color: rows.map((r) => (r.inter >= 0 ? PALETTE.intl : PALETTE.interprov)),
      opacity: rows.map((r) => rowOpacity(r.geo, state.focusGeo)),
      line: { color: PALETTE.barEdge, width: 1.1 },
    },
    hovertemplate:
      "<b>%{customdata.label}</b><br>" +
      "Gross Mobility: %{customdata.grossPct} (In %{customdata.inM} / Out %{customdata.outM})<br>" +
      "Net Interprovincial: %{customdata.net} (%{customdata.netPct})<br>" +
      "Gross Churn Ratio: <b>%{customdata.churn}</b><extra></extra>",
  };

  const layout = baseLayout({
    height: 450,
    margin: { t: 24, r: 28, b: 50, l: 58 },
    xaxis: {
      title: { text: "Gross Interprovincial Mobility ((In + Out) / Pop %)", font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
    yaxis: {
      title: { text: "Net Interprovincial Migration %", font: { size: 11, color: PALETTE.textSec } },
      ticksuffix: "%",
      zeroline: true,
      zerolinecolor: PALETTE.zeroLine,
      zerolinewidth: 1.5,
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
  });

  mountPlot(el, [trace], layout);
  if (typeof el.removeAllListeners === "function") {
    el.removeAllListeners("plotly_click");
  }
  el.on("plotly_click", (evt) => {
    const geo = evt?.points?.[0]?.customdata?.geo;
    if (geo) callbacks.onToggleFocus(geo);
  });
}

function renderNprPermits(migrationData, labels, state) {
  const el = document.getElementById("chart-npr-permits");
  const titleEl = document.getElementById("npr-permit-title");
  const subEl = document.getElementById("npr-permit-sub");
  if (!el || !window.Plotly) return;

  const permits = migrationData.npr_permits;
  if (subEl && permits?.dates?.length) {
    const d0 = permits.dates[0].slice(0, 4);
    const d1 = permits.dates[permits.dates.length - 1].slice(0, 4);
    subEl.textContent = `Tracks Work, Study, Dual Work/Study, and Asylum/Protected-Person stocks (${d0}–${d1}).`;
  }
  const targetGeo =
    state.focusGeo && permits.by_geo[state.focusGeo] ? state.focusGeo : "Canada";
  const series = permits.by_geo[targetGeo];
  if (!series) {
    renderEmptyState(
      "chart-npr-permits",
      "NPR permit breakdown unavailable",
      "Quarterly permit breakdown starts in July 2021 for provinces and split territories."
    );
    return;
  }

  if (titleEl) {
    const display = targetGeo === "Canada" ? "Canada (National)" : labels[targetGeo] || targetGeo;
    titleEl.textContent = `Non-Permanent Resident Stock by Permit Type — ${display}`;
  }

  const colorMap = {
    work_only: PALETTE.permitWork,
    study_only: PALETTE.permitStudy,
    work_and_study: PALETTE.permitBoth,
    asylum: PALETTE.permitAsylum,
    other: PALETTE.permitOther,
  };

  const traces = permits.categories.map((cat) => ({
    type: "scatter",
    mode: "lines",
    stackgroup: "one",
    name: cat.label,
    x: permits.dates,
    y: series[cat.key],
    line: { width: 1.2, color: colorMap[cat.key] || PALETTE.residual },
    fillcolor: colorMap[cat.key] || PALETTE.residual,
    hovertemplate: `<b>${cat.label}</b> (%{x}): %{y:,d}<extra></extra>`,
  }));

  const layout = baseLayout({
    height: 360,
    margin: { t: 42, r: 20, b: 48, l: 74 },
    legend: { orientation: "h", x: 0, y: 1.14, font: { size: 11 } },
    xaxis: {
      tickfont: { family: FONT_MONO, size: 10.5 },
      showgrid: false,
    },
    yaxis: {
      title: { text: "NPR Stock (Persons)", font: { size: 11, color: PALETTE.textSec } },
      gridcolor: PALETTE.grid,
      tickfont: { family: FONT_MONO, size: 10.5 },
    },
  });

  mountPlot(el, traces, layout);
}
