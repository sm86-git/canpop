/**
 * Dashboard controller: state management, URL hash sync, data loading,
 * KPI ribbon rendering, and tab orchestration.
 */

import { fmtInt, fmtSignedInt, fmtSignedPct, parsePeriodYears } from "./theme.js";
import { analyses, wireViews, syncViews, renderOverview, renderComparison } from "./views.js";
import { renderTabBalance } from "./tab_balance.js";
import { renderTabMigration } from "./tab_migration.js";
import { renderTabEconomy } from "./tab_economy.js";
import { renderTabSocial } from "./tab_social.js";
import { renderTabSignals } from "./tab_signals.js";

const VALID_TABS = new Set(["balance", "migration", "economy", "social", "signals"]);
const SORT_COLUMNS = new Set(["rank", "geo", "births", "deaths", "tot", "tot_pct", "churn"]);
const VIEW_OPTIONS = [
  // URL key, state property, default, alternate
  ["scale", "scale", "pct", "count"],
  ["trend", "trendWindow", "recent", "all"],
  ["corridors", "corridorView", "heatmap", "bars"],
  ["afford", "affordMetric", "cpi", "income"],
  ["housing", "backlogMode", "units", "ratio"],
  ["gdp", "gdpTrendWindow", "recent", "all"],
];

const state = {
  tab: "balance",
  period: "2025/2026",
  includeTerritories: false,
  focusGeo: "",
  ...Object.fromEntries(VIEW_OPTIONS.map(([, prop, defaultValue]) => [prop, defaultValue])),
  tableSort: { key: "rank", dir: "asc" },
};

const datasets = {
  manifest: null,
  balance: null,
  migration: null,
  economy: null,
  social: null,
};

async function fetchJson(path) {
  const resp = await fetch(`./${path}`, { cache: "no-cache" });
  if (!resp.ok) throw new Error(`Failed to fetch ${path} (HTTP ${resp.status})`);
  return resp.json();
}

const dateLabel = (month) => new Date(month + "-01T00:00:00Z").toLocaleDateString(
  "en-US", { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" }
);

function selectMode(mode, period) {
  const supportsWindows = datasets.quarterly && supportsQuarterly(state.tab);
  const windowData = supportsWindows && ["rolling", "quarter"].includes(mode)
    ? datasets.quarterly[mode] : null;
  state.mode = windowData ? mode : "annual";
  datasets.balance = windowData ? { ...datasets.annual, ...windowData } : datasets.annual;
  const { periods, latest_period: latest } = datasets.balance;
  state.period = periods.includes(period) ? period : latest;
  const select = document.getElementById("period-select");
  if (select) {
    select.innerHTML = "";
    for (const key of [...periods].reverse()) {
      const option = document.createElement("option");
      option.value = key;
      option.textContent = mode === "rolling" && windowData ? "Year to " + key : key;
      select.appendChild(option);
    }
  }
  const slider = document.getElementById("period-slider");
  if (slider) slider.max = String(periods.length - 1);
  const frequency = document.getElementById("frequency");
  if (!frequency) return;
  frequency.hidden = !supportsWindows;
  for (const button of frequency.querySelectorAll("button")) {
    const active = button.dataset.mode === state.mode;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }
  document.getElementById("annual-label").hidden = !!supportsWindows;
  document.getElementById("annual-sources").hidden = !!windowData;
  document.getElementById("quarter-sources").hidden = !windowData;
  document.getElementById("starts-heading").hidden = !windowData;
  document.getElementById("intl-source").textContent = windowData ? "Table 17-10-0040-01" : "Table 17-10-0008-01";
  document.getElementById("churn-source").textContent = windowData ? "Tables 17-10-0020 / 0045" : "Table 17-10-0021-01";
  const pill = document.getElementById("pill-latest");
  pill.dataset.period = latest;
  pill.textContent = latest + " Latest";
  for (const preset of document.querySelectorAll("#preset-pills .pill")) {
    preset.hidden = !periods.includes(preset.dataset.period);
  }
  document.getElementById("btn-trend-recent").textContent = windowData ? "12 quarters" : "Since 2015";
  document.getElementById("btn-trend-all").textContent = "Since " + periods[0].slice(0, 4);
  document.getElementById("trend-note").textContent = state.mode === "quarter"
    ? "Quarterly change, unadjusted for seasonality. Compare the same quarter across years."
    : "12-month population growth. The dashed line marks the selected period.";
}

function supportsQuarterly(tab) {
  return ["balance", "migration"].includes(tab) || state.chart === "npr-share";
}

function selectTab(tab) {
  state.tab = tab;
  if (!supportsQuarterly(tab) && state.mode !== "annual") {
    state.savedWindow = [state.mode, state.period];
    selectMode("annual", state.savedAnnual);
  } else if (supportsQuarterly(tab) && state.savedWindow) {
    selectMode(...state.savedWindow);
    state.savedWindow = null;
  } else {
    selectMode(state.mode, state.period);
  }
}

function readHashState() {
  const params = new URLSearchParams(window.location.hash.slice(1));
  const tab = params.get("tab");
  const period = params.get("period");
  state.tab = VALID_TABS.has(tab) ? tab : "balance";
  const view = params.get("view");
  state.view = ["overview", "compare", "explore"].includes(view) ? view :
    (tab || period ? "explore" : "overview");
  state.chart = state.view === "explore" && analyses.has(params.get("chart")) ? params.get("chart") : "";
  if (state.chart) state.tab = analyses.get(state.chart).tab;
  if (state.view !== "explore") state.tab = "balance";
  state.lastChart = "";
  state.compare = params.getAll("geo");
  state.savedWindow = null;
  state.savedAnnual = null;
  selectMode(params.get("mode") || (period ? "annual" : "rolling"), period);
  state.includeTerritories = params.get("terr") === "1";
  state.focusGeo = params.get("focus") || "";
  for (const [key, prop, defaultValue, alternate] of VIEW_OPTIONS) {
    state[prop] = params.get(key) === alternate ? alternate : defaultValue;
  }
  const [key, dir, extra] = (params.get("sort") || "").split(".");
  state.tableSort = SORT_COLUMNS.has(key) && (dir === "asc" || dir === "desc") && extra === undefined
    ? { key, dir }
    : { key: "rank", dir: "asc" };
}

function writeHashState() {
  const params = new URLSearchParams();
  params.set("view", state.view);
  if (state.view === "explore") {
    params.set("tab", state.tab);
    if (state.chart) params.set("chart", state.chart);
  }
  if (state.view === "compare") state.compare.forEach(geo => params.append("geo", geo));
  params.set("period", state.period);
  if (state.mode !== "annual") params.set("mode", state.mode);
  if (state.includeTerritories) params.set("terr", "1");
  if (state.focusGeo) params.set("focus", state.focusGeo);
  for (const [key, prop, defaultValue] of VIEW_OPTIONS) {
    if (state[prop] !== defaultValue) params.set(key, state[prop]);
  }
  const { key, dir } = state.tableSort;
  if (key !== "rank" || dir !== "asc") params.set("sort", `${key}.${dir}`);
  const hash = `#${params.toString()}`;
  if (window.location.hash !== hash) window.history.replaceState(null, "", hash);
}

function resetShareFeedback() {
  const status = document.getElementById("share-view-status");
  const field = document.getElementById("share-view-url");
  if (status) status.textContent = "";
  if (field) field.hidden = true;
}

function wireShareLink() {
  const button = document.getElementById("btn-copy-view");
  const status = document.getElementById("share-view-status");
  const field = document.getElementById("share-view-url");
  if (!button || !status || !field) return;
  button.disabled = false;
  button.addEventListener("click", async () => {
    const url = window.location.href;
    resetShareFeedback();
    try {
      await window.navigator.clipboard.writeText(url);
      if (window.location.href === url) status.textContent = "View link copied.";
    } catch {
      if (window.location.href !== url) return;
      field.value = url;
      field.hidden = false;
      status.textContent = "Copy the selected link.";
      field.focus();
      field.select();
    }
  });
}

function renderMastheadAndDownloads() {
  const periodObj = datasets.balance.by_period[state.period];
  const provinceSet = new Set(datasets.balance.provinces);
  const activeCount = periodObj
    ? periodObj.rows.filter((r) => state.includeTerritories || provinceSet.has(r.geo)).length
    : 10;
  const [y0, y1] = parsePeriodYears(state.period);
  const scopeText = state.includeTerritories
    ? `${activeCount} provinces & territories`
    : `${activeCount} provinces`;

  const sub = document.getElementById("subtitle");
  if (sub) {
    const range = state.startLabel ? state.startLabel + " – " + state.endLabel : `July 1, ${y0} – July 1, ${y1}`;
    sub.textContent = range;
    document.getElementById("scope").textContent = state.view === "explore" ? scopeText : "";
    const end = periodObj.end || y1 + "-07";
    const status = datasets.manifest.population_status?.[end];
    const notes = {
      preliminary: "Statistics Canada may revise this population estimate as more data become available.",
      updated: "Statistics Canada has revised this population estimate. Further revisions are possible.",
      final: "Statistics Canada classifies this population estimate as final."
    };
    const badge = document.getElementById("estimate");
    badge.open = false;
    badge.hidden = !Object.hasOwn(notes, status);
    if (!badge.hidden) {
      badge.dataset.status = status;
      const label = document.getElementById("estimate-label");
      label.textContent = status[0].toUpperCase() + status.slice(1) + " estimates";
      label.title = notes[status];
      document.getElementById("estimate-note").textContent =
        "Status applies to Canada’s population at the end of this period. " + notes[status];
    }
  }

  const dlRoot = document.getElementById("download-links");
  if (dlRoot && !dlRoot.childElementCount && datasets.manifest?.downloads) {
    const dl = datasets.manifest.downloads;
    if (dl.provinces_png) {
      const a = document.createElement("a");
      a.className = "export-item";
      a.href = `./${dl.provinces_png}`;
      a.download = "";
      a.textContent = `↓ ${datasets.manifest.latest_period} · 250 DPI PNG (Provinces)`;
      dlRoot.appendChild(a);
    }
    if (dl.territories_churn_png) {
      const a = document.createElement("a");
      a.className = "export-item";
      a.href = `./${dl.territories_churn_png}`;
      a.download = "";
      a.textContent = `↓ ${datasets.manifest.latest_period} · 250 DPI PNG (+Territories & Churn)`;
      dlRoot.appendChild(a);
    }
  }
}

function renderKpiRibbon() {
  const root = document.getElementById("kpi-ribbon");
  if (!root || !datasets.balance) return;

  const ca = datasets.balance.by_period[state.period].canada;
  const cards = [
    {label:"Population", value:fmtInt(ca.pop1)},
    {label:"Net change", value:fmtSignedInt(ca.tot)},
    {label:"Growth rate", value:fmtSignedPct(ca.tot_pct, 2, ca.tot)}
  ];

  root.innerHTML = "";
  for (const c of cards) {
    const card = document.createElement("div");
    card.className = "kpi-card";
    const lbl = document.createElement("div");
    lbl.className = "kpi-label";
    lbl.textContent = c.label;
    const val = document.createElement("div");
    val.className = "kpi-value";
    val.textContent = c.value;
    card.append(lbl, val);
    root.appendChild(card);
  }
}

function syncControlsFromState() {
  const periods = datasets.balance.periods;
  const pIdx = Math.max(0, periods.indexOf(state.period));

  const sel = document.getElementById("period-select");
  const slider = document.getElementById("period-slider");
  if (sel) sel.value = state.period;
  if (slider) slider.value = String(pIdx);

  const setPressed = (id, isActive) => {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.toggle("active", isActive);
    el.setAttribute("aria-pressed", String(isActive));
  };

  document.querySelectorAll("#preset-pills .pill").forEach((btn) => {
    const active = btn.dataset.period === state.period;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", String(active));
  });

  setPressed("btn-prov-only", !state.includeTerritories);
  setPressed("btn-with-terr", state.includeTerritories);
  setPressed("btn-scale-pct", state.scale === "pct");
  setPressed("btn-scale-count", state.scale === "count");
  setPressed("btn-trend-recent", state.trendWindow === "recent");
  setPressed("btn-trend-all", state.trendWindow === "all");
  setPressed("btn-corridor-heatmap", state.corridorView === "heatmap");
  setPressed("btn-corridor-bars", state.corridorView === "bars");
  setPressed("btn-afford-cpi", state.affordMetric === "cpi");
  setPressed("btn-afford-income", state.affordMetric === "income");
  setPressed("btn-backlog-units", state.backlogMode === "units");
  setPressed("btn-backlog-ratio", state.backlogMode === "ratio");
  setPressed("btn-gdp-recent", state.gdpTrendWindow === "recent");
  setPressed("btn-gdp-all", state.gdpTrendWindow === "all");

  // Populate focus jurisdiction selector for current period + scope
  const focusSel = document.getElementById("focus-select");
  const clearBtn = document.getElementById("btn-clear-focus");
  const periodObj = datasets.balance.by_period[state.period];
  const allJurisdictionsBtn = document.getElementById("btn-with-terr");
  if (allJurisdictionsBtn && periodObj?.rows?.length) {
    allJurisdictionsBtn.textContent = `All (${periodObj.rows.length})`;
  }
  const provinceSet = new Set(datasets.balance.provinces);
  const visibleGeos = (periodObj?.rows || [])
    .filter((r) => state.includeTerritories || provinceSet.has(r.geo))
    .map((r) => r.geo);
  if (state.focusGeo && !visibleGeos.includes(state.focusGeo)) state.focusGeo = "";
  if (focusSel) {
    focusSel.innerHTML = `<option value="">All (none highlighted)</option>`;
    for (const g of visibleGeos) {
      const opt = document.createElement("option");
      opt.value = g;
      opt.textContent = datasets.balance.labels[g] || g;
      focusSel.appendChild(opt);
    }
    focusSel.value = state.focusGeo;
  }
  if (clearBtn) clearBtn.hidden = !state.focusGeo;

  syncViews(state, periodObj);
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.dataset.tabPanel === state.tab);
  });
}

const callbacks = {
  onToggleFocus(geo) {
    state.focusGeo = state.focusGeo === geo ? "" : geo;
    renderAll();
  },
  onJumpPeriod(period) {
    if (datasets.balance.periods.includes(period)) {
      state.period = period;
      renderAll();
    }
  },
};

function renderAll() {
  const current = datasets.balance.by_period[state.period];
  state.startLabel = current.start ? dateLabel(current.start) : "";
  state.endLabel = current.end ? dateLabel(current.end) : "";
  if (state.mode === "annual") state.savedAnnual = state.period;
  const geos = current.rows.map(r => r.geo);
  state.compare = [...new Set(state.compare)].filter(g => geos.includes(g)).slice(0, 4);
  for (const g of ["Ontario", "Alberta", ...geos]) {
    if (state.compare.length >= 2) break;
    if (geos.includes(g) && !state.compare.includes(g)) state.compare.push(g);
  }
  syncControlsFromState();
  writeHashState();
  resetShareFeedback();
  renderMastheadAndDownloads();
  renderKpiRibbon();
  if (state.view === "overview") return renderOverview(datasets.balance, state, callbacks.onToggleFocus);
  if (state.view === "compare") return renderComparison(datasets, state);

  if (state.tab === "balance") {
    const [start, end] = parsePeriodYears(state.period);
    const balancePeriod = document.getElementById("balance-period");
    if (balancePeriod) balancePeriod.textContent = state.startLabel ? state.startLabel + " to " + state.endLabel + "." : `July 1, ${start} to July 1, ${end}.`;
    renderTabBalance(datasets.balance, state, callbacks);
  } else if (state.tab === "migration") {
    const migration = state.startLabel
      ? { ...datasets.migration, flows: datasets.balance.flows } : datasets.migration;
    renderTabMigration(datasets.balance, migration, state, callbacks);
  } else if (state.tab === "economy") {
    renderTabEconomy(datasets.balance, datasets.economy, state, callbacks);
  } else if (state.tab === "social") {
    renderTabSocial(datasets.balance, datasets.social, state, callbacks);
  } else if (state.tab === "signals") {
    renderTabSignals(
      datasets.balance,
      datasets.migration,
      datasets.economy,
      datasets.social,
      state,
      callbacks
    );
  }
}

function wireEvents() {
  document.querySelectorAll("#frequency button").forEach((button) => {
    button.addEventListener("click", () => {
      selectMode(button.dataset.mode, button.dataset.mode === "annual" ? state.savedAnnual : state.period);
      renderAll();
    });
  });

  document.getElementById("period-select")?.addEventListener("change", (e) => {
    state.period = e.target.value;
    renderAll();
  });
  document.getElementById("period-slider")?.addEventListener("input", (e) => {
    state.period = datasets.balance.periods[Number(e.target.value)];
    renderAll();
  });
  document.querySelectorAll("#preset-pills .pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (datasets.balance.periods.includes(btn.dataset.period)) {
        state.period = btn.dataset.period;
        renderAll();
      }
    });
  });

  document.getElementById("btn-prov-only")?.addEventListener("click", () => {
    state.includeTerritories = false;
    renderAll();
  });
  document.getElementById("btn-with-terr")?.addEventListener("click", () => {
    state.includeTerritories = true;
    renderAll();
  });
  document.getElementById("btn-scale-pct")?.addEventListener("click", () => {
    state.scale = "pct";
    renderAll();
  });
  document.getElementById("btn-scale-count")?.addEventListener("click", () => {
    state.scale = "count";
    renderAll();
  });

  document.getElementById("focus-select")?.addEventListener("change", (e) => {
    state.focusGeo = e.target.value;
    renderAll();
  });
  document.getElementById("btn-clear-focus")?.addEventListener("click", () => {
    state.focusGeo = "";
    renderAll();
  });

  const openAnalysis = chart => {
    state.view = "explore";
    state.chart = chart;
    selectTab(analyses.get(chart).tab);
    renderAll();
  };
  wireViews(view => {
    if (view === state.view) return;
    if (view === "explore") return openAnalysis(state.lastChart || "balance");
    if (state.chart) state.lastChart = state.chart;
    state.view = view;
    state.chart = "";
    selectTab("balance");
    renderAll();
  }, openAnalysis, (i, geo) => {
    if (geo) state.compare[i] = geo;
    else if (state.compare.length > 2) state.compare.splice(i, 1);
    renderAll();
  });

  // Panel-local toggles
  document.getElementById("btn-trend-recent")?.addEventListener("click", () => {
    state.trendWindow = "recent";
    renderAll();
  });
  document.getElementById("btn-trend-all")?.addEventListener("click", () => {
    state.trendWindow = "all";
    renderAll();
  });
  document.getElementById("btn-corridor-heatmap")?.addEventListener("click", () => {
    state.corridorView = "heatmap";
    renderAll();
  });
  document.getElementById("btn-corridor-bars")?.addEventListener("click", () => {
    state.corridorView = "bars";
    renderAll();
  });
  document.getElementById("btn-afford-cpi")?.addEventListener("click", () => {
    state.affordMetric = "cpi";
    renderAll();
  });
  document.getElementById("btn-afford-income")?.addEventListener("click", () => {
    state.affordMetric = "income";
    renderAll();
  });
  document.getElementById("btn-backlog-units")?.addEventListener("click", () => {
    state.backlogMode = "units";
    renderAll();
  });
  document.getElementById("btn-backlog-ratio")?.addEventListener("click", () => {
    state.backlogMode = "ratio";
    renderAll();
  });
  document.getElementById("btn-gdp-recent")?.addEventListener("click", () => {
    state.gdpTrendWindow = "recent";
    renderAll();
  });
  document.getElementById("btn-gdp-all")?.addEventListener("click", () => {
    state.gdpTrendWindow = "all";
    renderAll();
  });

  // Sync on browser back/forward hash navigation
  window.addEventListener("hashchange", () => {
    readHashState();
    renderAll();
  });

  // Table header sorting (click + Enter/Space keyboard activation)
  document.querySelectorAll("#balance-table th[data-sort]").forEach((th) => {
    const activateSort = () => {
      const key = th.dataset.sort;
      if (state.tableSort.key === key) {
        state.tableSort.dir = state.tableSort.dir === "asc" ? "desc" : "asc";
      } else {
        state.tableSort = { key, dir: key === "rank" || key === "geo" ? "asc" : "desc" };
      }
      renderAll();
    };
    th.addEventListener("click", activateSort);
    th.addEventListener("keydown", (evt) => {
      if (evt.key === "Enter" || evt.key === " ") {
        evt.preventDefault();
        activateSort();
      }
    });
  });
}

async function init() {
  try {
    if (!window.Plotly) {
      throw new Error("Plotly.js failed to load from CDN. Check network access or ad-blocker settings.");
    }
    datasets.manifest = await fetchJson("data/manifest.json");
    const built = datasets.manifest.built_at_utc;
    const updated = document.getElementById("dashboard-updated");
    if (updated) {
      const time = updated.querySelector("time");
      time.dateTime = built;
      time.textContent = new Date(built).toLocaleDateString("en-US", {
        month: "short", day: "numeric", year: "numeric", timeZone: "America/Toronto",
      });
      time.title = "Dashboard built " + built.slice(0, 16).replace("T", " ") + " UTC";
      updated.hidden = false;
    }
    for (const time of document.querySelectorAll(".build-time")) {
      time.dateTime = built;
      time.textContent = built.slice(0, 16).replace("T", " ") + " UTC";
    }
    const files = datasets.manifest.files || {};

    const loaders = [fetchJson(files.balance.path).then((d) => { datasets.balance = d; })];
    if (files.quarterly) {
      loaders.push(fetchJson(files.quarterly.path).then((d) => { datasets.quarterly = d; }));
    }
    if (files.migration) {
      loaders.push(fetchJson(files.migration.path).then((d) => { datasets.migration = d; }));
    }
    if (files.economy) {
      loaders.push(fetchJson(files.economy.path).then((d) => { datasets.economy = d; }));
    }
    if (files.social) {
      loaders.push(fetchJson(files.social.path).then((d) => { datasets.social = d; }));
    }
    await Promise.all(loaders);

    datasets.annual = datasets.balance;
    if (datasets.economy?.gdp?.years?.length) {
      const gdpYears = datasets.economy.gdp.years;
      const gMin = gdpYears[0];
      const gMax = gdpYears[gdpYears.length - 1];
      const gRec = document.getElementById("btn-gdp-recent");
      if (gRec) gRec.textContent = `2015–${gMax}`;
      const gAll = document.getElementById("btn-gdp-all");
      if (gAll) gAll.textContent = `${gMin}–${gMax}`;
    }

    readHashState();
    const footerBuild = document.getElementById("footer-build");
    if (footerBuild) {
      const kb = (datasets.manifest.total_json_gzip_bytes / 1024).toFixed(1);
      footerBuild.textContent =
        `Built ${datasets.manifest.built_at_utc} · Static JSON bundle: ${kb} KB gzipped · ` +
        "Net international = Immigrants − Net emigration + Net NPRs · Natural = Births − Deaths.";
    }

    wireEvents();
    renderAll();
    wireShareLink();
  } catch (err) {
    const sub = document.getElementById("subtitle");
    if (sub) sub.textContent = `Error loading dashboard data: ${err.message}`;
    console.error(err);
  }
}

window.addEventListener("DOMContentLoaded", init);
