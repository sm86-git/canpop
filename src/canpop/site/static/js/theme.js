/**
 * Shared warm editorial theme, formatting helpers, and deterministic alignment logic.
 */

export const PALETTE = {
  bg: "#FFFFFF",
  canvas: "#F5F6F8",
  interprov: "#D97706",
  intl: "#2563EB",
  natural: "#0D9488",
  residual: "#94A3B8",
  diamond: "#0F172A",
  barEdge: "#334155",
  zeroLine: "#0F172A",
  grid: "#E2E8F0",
  text: "#0F172A",
  textSec: "#475569",
  textMuted: "#64748B",
  negative: "#DC2626",
  positive: "#0F766E",
  permitWork: "#2563EB",
  permitStudy: "#4F46E5",
  permitBoth: "#D97706",
  permitAsylum: "#DC2626",
  permitOther: "#94A3B8",
};

export const FONT_SANS = '"Avenir Next", "Helvetica Neue", -apple-system, sans-serif';
export const FONT_MONO = '"Menlo", "SF Mono", "DejaVu Sans Mono", monospace';

export const PLOTLY_CONFIG = {
  responsive: true,
  displaylogo: false,
  modeBarButtonsToRemove: ["lasso2d", "select2d", "autoScale2d"],
  toImageButtonOptions: {
    format: "png",
    filename: "canadian_demographic_balance",
    scale: 2.5,
  },
};

export function baseLayout(overrides = {}) {
  return {
    paper_bgcolor: PALETTE.bg,
    plot_bgcolor: PALETTE.bg,
    font: { family: FONT_SANS, color: PALETTE.text, size: 12 },
    margin: { t: 24, r: 24, b: 48, l: 64 },
    hoverlabel: {
      bgcolor: "#0F172A",
      bordercolor: "#0F172A",
      font: { family: FONT_SANS, color: "#F8FAFC", size: 12 },
    },
    ...overrides,
  };
}

export function fmtInt(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return Math.round(n).toLocaleString("en-CA");
}

export function fmtSignedInt(n) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const r = Math.round(n);
  if (r > 0) return `+${r.toLocaleString("en-CA")}`;
  if (r < 0) return `−${Math.abs(r).toLocaleString("en-CA")}`;
  return "0";
}

export function fmtSignedPct(val, decimals = 2, signedHint = null) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  if (signedHint !== null) {
    if (signedHint < 0) return `−${Math.abs(val).toFixed(decimals)}%`;
    if (signedHint > 0) return `+${Math.abs(val).toFixed(decimals)}%`;
    return `${(0).toFixed(decimals)}%`;
  }
  if (val < 0) return `−${Math.abs(val).toFixed(decimals)}%`;
  if (val > 0) return `+${val.toFixed(decimals)}%`;
  return `${(0).toFixed(decimals)}%`;
}

export function fmtChurn(val) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  if (val >= 99.95) return `${Math.round(val).toLocaleString("en-CA")}×`;
  return `${val.toFixed(1)}×`;
}

export function fmtCurrency(val) {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `$${Math.round(val).toLocaleString("en-CA")}`;
}

export function fmtFixed(val, digits = 1, suffix = "") {
  if (val === null || val === undefined || Number.isNaN(val)) return "—";
  return `${Number(val).toFixed(digits)}${suffix}`;
}

export function mountPlot(el, traces, layout, config = PLOTLY_CONFIG) {
  if (!el || !window.Plotly) return;
  el.querySelectorAll(".empty-state").forEach((node) => node.remove());
  if (layout.legend?.orientation === "h" && layout.legend.y > 1) {
    layout.legend = { ...layout.legend, y: 1.03, yanchor: "bottom" };
  }
  window.Plotly.react(el, traces, layout, config);
}

export function parsePeriodYears(period) {
  const [y0, y1] = period.split("/").map(Number);
  return [y0, y1];
}

/**
 * Exact mirror of Python canpop.datasets.alignment.resolve_secondary_year().
 */
export function resolveSecondaryYear(period, availableYears, targetMode = "start_year", maxLag = 2) {
  if (maxLag < 0) {
    throw new Error(`maxLag must be >= 0 (got ${maxLag}).`);
  }
  if (targetMode !== "start_year" && targetMode !== "end_year") {
    throw new Error(`Unsupported targetMode: ${targetMode}`);
  }
  const [y0, y1] = parsePeriodYears(period);
  const targetYear = targetMode === "start_year" ? y0 : y1;
  const years = [
    ...new Set((availableYears || []).map(Number).filter((y) => Number.isFinite(y))),
  ].sort((a, b) => a - b);

  if (!years.length) {
    return {
      status: "unavailable",
      targetYear,
      matchedYear: null,
      lagYears: null,
      availableMin: null,
      availableMax: null,
      badgeText: "No published data available",
    };
  }
  const yMin = years[0];
  const yMax = years[years.length - 1];
  if (targetYear < yMin) {
    return {
      status: "unavailable",
      targetYear,
      matchedYear: null,
      lagYears: null,
      availableMin: yMin,
      availableMax: yMax,
      badgeText: `Table starts in ${yMin} (${yMin}–${yMax})`,
    };
  }
  if (years.includes(targetYear)) {
    return {
      status: "aligned",
      targetYear,
      matchedYear: targetYear,
      lagYears: 0,
      availableMin: yMin,
      availableMax: yMax,
      badgeText: `${targetYear} (aligned)`,
    };
  }
  const prior = years.filter((y) => y <= targetYear);
  const best = prior[prior.length - 1];
  const lag = targetYear - best;
  if (lag <= maxLag) {
    const unit = lag === 1 ? "yr" : "yrs";
    return {
      status: "lagged",
      targetYear,
      matchedYear: best,
      lagYears: lag,
      availableMin: yMin,
      availableMax: yMax,
      badgeText: `${best} (${lag} ${unit} lag vs. ${period})`,
    };
  }
  return {
    status: "unavailable",
    targetYear,
    matchedYear: null,
    lagYears: null,
    availableMin: yMin,
    availableMax: yMax,
    badgeText: `Available ${yMin}–${yMax} (>${maxLag} yr gap)`,
  };
}

export function setBadge(el, status, text) {
  if (!el) return;
  el.className = `badge badge-${status}`;
  el.textContent = text;
}

export function formatYearRange(align) {
  if (!align || align.availableMin === null || align.availableMax === null) {
    return "No published years in this dataset.";
  }
  return `Available years: ${align.availableMin}–${align.availableMax}.`;
}

export function clampJumpPeriod(targetStartYear, availablePeriods) {
  if (
    targetStartYear === null ||
    targetStartYear === undefined ||
    !Array.isArray(availablePeriods) ||
    !availablePeriods.length
  ) {
    return null;
  }
  const exact = `${targetStartYear}/${targetStartYear + 1}`;
  if (availablePeriods.includes(exact)) return exact;
  // Pick the closest available period whose start year <= targetStartYear
  let best = null;
  for (const p of availablePeriods) {
    const [y0] = parsePeriodYears(p);
    if (y0 <= targetStartYear) best = p;
  }
  return best || availablePeriods[availablePeriods.length - 1];
}

export function renderEmptyState(containerId, title, detail, jumpPeriod = null, onJump = null) {
  const el = document.getElementById(containerId);
  if (!el) return;
  if (window.Plotly) {
    try { window.Plotly.purge(el); } catch (_) { /* ignore */ }
  }
  el.innerHTML = "";
  const box = document.createElement("div");
  box.className = "empty-state";
  const h = document.createElement("strong");
  h.textContent = title;
  const p = document.createElement("p");
  p.textContent = detail;
  box.appendChild(h);
  box.appendChild(p);
  if (jumpPeriod && onJump) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "pill active";
    btn.textContent = `Jump to ${jumpPeriod}`;
    btn.addEventListener("click", () => onJump(jumpPeriod));
    box.appendChild(btn);
  }
  el.appendChild(box);
}

export function rowOpacity(geo, focusGeo) {
  if (!focusGeo) return 1.0;
  return geo === focusGeo ? 1.0 : 0.28;
}
