/**
 * Zero-dependency Node test suite for the 5-tab Plotly.js frontend.
 * Invoked by pytest: `node tests/js_frontend_test.mjs <built_site_dir>`
 */

import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const siteDir = process.argv[2];
const vectorsPath = process.argv[3];
if (!siteDir) {
  throw new Error("Usage: node tests/js_frontend_test.mjs <built_site_dir> [alignment_vectors.json]");
}

// Minimal DOM shim supporting createElement, textContent, innerHTML, className,
// attributes, querySelectorAll, remove, and getElementById.
class FakeElement {
  constructor(tag, id = "") {
    this.tagName = tag.toUpperCase();
    this.id = id;
    this.className = "";
    this.textContent = "";
    this.children = [];
    this.parent = null;
    this.dataset = {};
    this.attributes = {};
    this.listeners = {};
    this.tabIndex = -1;
    this.hidden = false;
  }

  set innerHTML(val) {
    this.children = [];
    this.textContent = String(val || "");
  }

  get innerHTML() {
    return this.textContent;
  }

  appendChild(child) {
    child.parent = this;
    this.children.push(child);
    return child;
  }

  append(...nodes) {
    for (const n of nodes) this.appendChild(n);
  }

  remove() {
    if (!this.parent) return;
    this.parent.children = this.parent.children.filter((c) => c !== this);
    this.parent = null;
  }

  setAttribute(k, v) {
    this.attributes[k] = String(v);
  }

  getAttribute(k) {
    return this.attributes[k];
  }

  addEventListener(evt, fn) {
    (this.listeners[evt] ||= []).push(fn);
  }

  on(evt, fn) {
    this.addEventListener(evt, fn);
  }

  removeAllListeners(evt) {
    if (evt) delete this.listeners[evt];
    else this.listeners = {};
  }

  querySelectorAll(sel) {
    const out = [];
    const wantClass = sel.startsWith(".") ? sel.slice(1) : null;
    const walk = (node) => {
      for (const c of node.children) {
        if (wantClass && c.className.split(/\s+/).includes(wantClass)) {
          out.push(c);
        }
        walk(c);
      }
    };
    walk(this);
    return out;
  }
}

const elements = new Map();
const requiredIds = [
  "chart-balance",
  "balance-tbody",
  "chart-npr-split",
  "chart-trend",
  "chart-corridors",
  "corridor-title",
  "corridor-sub",
  "chart-churn-quadrant",
  "chart-npr-permits",
  "npr-permit-title",
  "npr-permit-sub",
  "chart-housing",
  "badge-housing",
  "chart-afford",
  "badge-afford",
  "afford-title",
  "afford-sub",
  "chart-gdp",
  "badge-gdp",
  "gdp-period",
  "gdp-sources",
  "balance-period",
  "chart-age-fertility",
  "badge-age",
  "age-fertility-sub",
  "chart-crime",
  "badge-crime",
  "chart-health",
  "badge-health",
  "chart-housing-backlog",
  "badge-housing-backlog",
  "housing-backlog-title",
  "chart-support-ratio",
  "badge-support-ratio",
  "chart-gdp-trajectory",
  "badge-gdp-trajectory",
  "chart-npr-share",
  "badge-npr-share",
];
for (const id of requiredIds) {
  elements.set(id, new FakeElement("div", id));
}

const plotCalls = new Map();
globalThis.document = {
  getElementById: (id) => elements.get(id) || null,
  createElement: (tag) => new FakeElement(tag),
  querySelectorAll: () => [],
};
globalThis.window = {
  Plotly: {
    react(el, traces, layout) {
      plotCalls.set(el.id, { traces, layout });
    },
    purge(el) {
      plotCalls.delete(el.id);
    },
  },
};

const jsRoot = path.resolve(siteDir, "js");
const importMod = (name) => import(pathToFileURL(path.join(jsRoot, name)).href);

const theme = await importMod("theme.js");
const { renderTabBalance } = await importMod("tab_balance.js");
const { renderTabMigration } = await importMod("tab_migration.js");
const { renderTabEconomy } = await importMod("tab_economy.js");
const { renderTabSocial } = await importMod("tab_social.js");
const { renderTabSignals } = await importMod("tab_signals.js");

const readJson = (rel) =>
  JSON.parse(fs.readFileSync(path.join(siteDir, "data", rel), "utf8"));
const balance = readJson("balance.json");
const migration = readJson("migration.json");
const economy = readJson("economy.json");
const social = readJson("social.json");

// 1. resolveSecondaryYear validation, edge cases, and Python <-> JS parity vectors
assert.throws(() => theme.resolveSecondaryYear("2025/2026", [2025], "start_year", -1));
assert.throws(() => theme.resolveSecondaryYear("2025/2026", [2025], "mid_year", 2));
assert.equal(theme.clampJumpPeriod(2026, balance.periods), balance.latest_period);
assert.equal(theme.clampJumpPeriod(null, balance.periods), null);
assert.ok(!theme.formatYearRange(theme.resolveSecondaryYear("2025/2026", [])).includes("null"));

if (vectorsPath) {
  const vectors = JSON.parse(fs.readFileSync(vectorsPath, "utf8"));
  for (const v of vectors) {
    const got = theme.resolveSecondaryYear(v.period, v.years, v.target_mode, v.max_lag);
    assert.deepEqual(
      {
        status: got.status,
        target_year: got.targetYear,
        matched_year: got.matchedYear,
        lag_years: got.lagYears,
        available_min: got.availableMin,
        available_max: got.availableMax,
        badge_text: got.badgeText,
      },
      v.expected,
      `Python/JS alignment parity drift on ${JSON.stringify(v)}`
    );
  }
}

// 2. Phase-1-only missing secondary datasets set "Not built" badges (never stuck "Loading…")
const baseState = {
  period: balance.latest_period,
  includeTerritories: false,
  scale: "pct",
  focusGeo: "",
  trendWindow: "recent",
  corridorView: "heatmap",
  affordMetric: "cpi",
  backlogMode: "units",
  gdpTrendWindow: "recent",
  tableSort: { key: "rank", dir: "asc" },
};
const noopCallbacks = { onToggleFocus: () => {}, onJumpPeriod: () => {} };

renderTabEconomy(balance, null, baseState, noopCallbacks);
for (const id of ["badge-housing", "badge-afford", "badge-gdp"]) {
  assert.equal(elements.get(id).textContent, "Not built", `${id} should be Not built`);
  assert.ok(elements.get(id).className.includes("badge-unavailable"));
}
renderTabSocial(balance, null, baseState, noopCallbacks);
for (const id of ["badge-age", "badge-crime", "badge-health"]) {
  assert.equal(elements.get(id).textContent, "Not built", `${id} should be Not built`);
  assert.ok(elements.get(id).className.includes("badge-unavailable"));
}
renderTabSignals(balance, null, null, null, baseState, noopCallbacks);
for (const id of [
  "badge-housing-backlog",
  "badge-support-ratio",
  "badge-gdp-trajectory",
  "badge-npr-share",
]) {
  assert.equal(elements.get(id).textContent, "Not built", `${id} should be Not built`);
  assert.ok(elements.get(id).className.includes("badge-unavailable"));
}

// 3. Pre-1991 Tab 4 check (1985/1986): amber badge, Median Age subtitle, valid jump button
const state1985 = { ...baseState, period: "1985/1986", includeTerritories: true };
renderTabSocial(balance, social, state1985, noopCallbacks);
assert.ok(
  elements.get("badge-age").className.includes("badge-lagged"),
  `Expected amber badge on 1985/1986 Tab 4 Age/TFR, got: ${elements.get("badge-age").className}`
);
assert.ok(
  elements.get("age-fertility-sub").textContent.includes("Median Age"),
  "Expected Median Age fallback subtitle on 1985/1986"
);
assert.equal(elements.get("chart-crime").querySelectorAll(".empty-state").length, 1);
assert.equal(elements.get("chart-health").querySelectorAll(".empty-state").length, 1);

// Verify empty-state -> Plotly transition removes stale .empty-state nodes cleanly
renderTabSocial(balance, social, { ...baseState, period: balance.latest_period }, noopCallbacks);
assert.equal(elements.get("chart-crime").querySelectorAll(".empty-state").length, 0);
assert.equal(elements.get("chart-health").querySelectorAll(".empty-state").length, 0);

// 4. 1995/1996 + Territories: NWT & Nunavut have null TFR -> split into 2 traces, zero null in colorscale
renderTabSocial(
  balance,
  social,
  { ...baseState, period: "1995/1996", includeTerritories: true },
  noopCallbacks
);
const ageCall95 = plotCalls.get("chart-age-fertility");
assert.equal(ageCall95.traces.length, 2, "Expected separate 'TFR unavailable' trace for 1995/1996");
assert.ok(
  ageCall95.traces[0].marker.color.every((v) => v !== null && Number.isFinite(v)),
  "Primary TFR colorscale must contain zero nulls"
);
assert.equal(ageCall95.traces[1].name, "TFR unavailable");

// 5. Tab 5 spot checks on 2025/2026, 1971/1972, and 1997/1998 (shrinking-pop Coverage ×)
renderTabSignals(balance, migration, economy, social, { ...baseState, period: "1971/1972" }, noopCallbacks);
assert.equal(elements.get("chart-housing-backlog").querySelectorAll(".empty-state").length, 1);
assert.equal(elements.get("chart-npr-share").querySelectorAll(".empty-state").length, 1);

// 1997/1998 & 2000/2001 Coverage ×: shrinking & near-flat (<0.5% 4-yr growth) provinces must be omitted (no 71x/460x axis blowout)
renderTabSignals(
  balance,
  migration,
  economy,
  social,
  { ...baseState, period: "1997/1998", backlogMode: "ratio" },
  noopCallbacks
);
const backlog97 = plotCalls.get("chart-housing-backlog");
assert.ok(
  !backlog97.traces[0].y.includes("Newfoundland & Lab.") && !backlog97.traces[0].y.includes("New Brunswick"),
  "Shrinking NL and near-flat NB must be omitted in Coverage × mode"
);
assert.ok(
  backlog97.traces[0].x.every((v) => v !== null && Number.isFinite(v) && v < 10),
  "Coverage × bars must contain only finite bounded positive ratios"
);
assert.ok(
  (backlog97.layout.annotations || []).some((a) => a.text.includes("Newfoundland")),
  "Expected omission note for shrinking/near-flat provinces in Coverage × mode"
);

renderTabSignals(
  balance,
  migration,
  economy,
  social,
  { ...baseState, period: "2000/2001", backlogMode: "ratio" },
  noopCallbacks
);
const backlog00 = plotCalls.get("chart-housing-backlog");
assert.ok(
  !backlog00.traces[0].y.includes("Nova Scotia"),
  "Near-zero-growth Nova Scotia (460x) must be omitted in 2000/2001 Coverage × mode"
);

// Newer period than housing starts must jump to latest valid 4-yr window, not 1974/1975
const cappedHousing = {
  ...economy,
  housing_starts: {
    ...economy.housing_starts,
    periods: economy.housing_starts.periods.filter((p) => p <= "2024/2025"),
    by_period: Object.fromEntries(
      Object.entries(economy.housing_starts.by_period).filter(([p]) => p <= "2024/2025")
    ),
  },
};
renderTabSignals(balance, migration, cappedHousing, social, { ...baseState, period: "2025/2026" }, noopCallbacks);
const jumpBtnText = elements.get("chart-housing-backlog").querySelectorAll(".pill")[0]?.textContent || "";
assert.equal(jumpBtnText, "Jump to 2024/2025", "Newer-period housing gap must jump to latest valid window");

// Pin 2025/2026 spot checks so future StatCan releases don't break historical assertions
renderTabSignals(balance, migration, economy, social, { ...baseState, period: "2025/2026" }, noopCallbacks);
assert.equal(elements.get("chart-housing-backlog").querySelectorAll(".empty-state").length, 0);
assert.equal(elements.get("chart-npr-share").querySelectorAll(".empty-state").length, 0);
const nprShareCall = plotCalls.get("chart-npr-share");
assert.equal(nprShareCall.traces.length, 4);
assert.equal(nprShareCall.traces[0].y[0], "Quebec", "Quebec should rank #1 in Asylum share of NPRs in 2025/2026");

// Tab 5B Support Ratio cursor must align with Tab 4 Age start_year (2025 on 2025/2026), while Tab 5C GDP cursor aligns on end_year (2025 on 2024/2025)
const supportCall = plotCalls.get("chart-support-ratio");
assert.equal(supportCall.layout.shapes[0].x0, 2025, "Support Ratio cursor must match Tab 4 start_year");

// Tab 5D NPR Share must enforce max_lag=2 and never time-travel forward on missing dates
const trimmedMigration = {
  ...migration,
  npr_permits: {
    ...migration.npr_permits,
    dates: ["2021-07-01", "2026-07-01"],
  },
};
renderTabSignals(balance, trimmedMigration, economy, social, { ...baseState, period: "2021/2022" }, noopCallbacks);
const nprLagBadge = elements.get("badge-npr-share").textContent;
assert.equal(
  nprLagBadge.startsWith("2021-07-01"),
  true,
  "Missing 2022-07-01 must lag backward to 2021-07-01, never jump forward to 2026-07-01"
);
assert.ok(
  !nprLagBadge.includes("((") && !nprLagBadge.includes("))"),
  `Lagged NPR Share badge must not contain nested parentheses: ${nprLagBadge}`
);

// Corridor heatmap highlights focused jurisdiction with row+column border shapes
renderTabMigration(balance, migration, { ...baseState, corridorView: "heatmap", focusGeo: "Alberta" }, noopCallbacks);
assert.equal(
  (plotCalls.get("chart-corridors").layout.shapes || []).length,
  2,
  "Focused jurisdiction should draw row and column highlight shapes on corridor heatmap"
);
const staleMigration = {
  ...migration,
  npr_permits: {
    ...migration.npr_permits,
    dates: ["2021-07-01", "2022-07-01"],
  },
};
renderTabSignals(balance, staleMigration, economy, social, { ...baseState, period: "2025/2026" }, noopCallbacks);
assert.equal(
  elements.get("chart-npr-share").querySelectorAll(".empty-state").length,
  1,
  "NPR permit gap > 2 years must render empty-state card"
);

// 6. Full 55-period × 5-tab × 2-scope sweep: zero runtime TypeErrors
let renders = 0;
for (const period of balance.periods) {
  for (const includeTerritories of [false, true]) {
    const s = { ...baseState, period, includeTerritories };
    renderTabBalance(balance, s, noopCallbacks);
    renderTabMigration(balance, migration, { ...s, corridorView: "heatmap" }, noopCallbacks);
    renderTabMigration(balance, migration, { ...s, corridorView: "bars" }, noopCallbacks);
    renderTabEconomy(balance, economy, { ...s, affordMetric: "cpi" }, noopCallbacks);
    renderTabEconomy(balance, economy, { ...s, affordMetric: "income" }, noopCallbacks);
    renderTabSocial(balance, social, s, noopCallbacks);
    renderTabSignals(balance, migration, economy, social, { ...s, backlogMode: "units" }, noopCallbacks);
    renderTabSignals(balance, migration, economy, social, { ...s, backlogMode: "ratio" }, noopCallbacks);
    renders += 8;
  }
}

// Check the rendered values for every quarterly endpoint, including scoped corridors.
const quarterly = readJson("quarterly.json");
for (const mode of ["quarter", "rolling"]) {
  const series = { ...balance, ...quarterly[mode] };
  for (const period of series.periods) {
    const entry = series.by_period[period];
    for (const includeTerritories of [false, true]) {
      const state = { ...baseState, period, mode, includeTerritories, startLabel: entry.start };
      const rows = entry.rows.filter(r => includeTerritories || balance.provinces.includes(r.geo));
      for (const scale of ["pct", "count"]) {
        renderTabBalance(series, { ...state, scale }, noopCallbacks);
        const total = plotCalls.get("chart-balance").traces.at(-1);
        assert.deepEqual(total.x, rows.map(r => scale === "pct" ? r.tot_pct : r.tot));
        const trend = plotCalls.get("chart-trend").traces[0];
        assert.ok(trend.x.includes(period) && trend.x.length <= 12);
        assert.equal(trend.y[trend.x.indexOf(period)], entry.canada.tot_pct);
        renders++;
      }
      renderTabMigration(series, { ...migration, flows: series.flows }, state, noopCallbacks);
      const matrix = plotCalls.get("chart-corridors").traces[0];
      assert.equal(matrix.z.length, rows.length);
      for (const [i, row] of matrix.z.entries()) {
        assert.equal(row[i], null);
        for (const [j, value] of row.entries()) {
          if (i !== j) assert.equal(value + matrix.z[j][i], 0);
        }
        if (includeTerritories) {
          const geo = rows.find(r => migration.labels[r.geo] === matrix.y[i]);
          assert.equal(row.reduce((sum, n) => sum + n, 0) + geo.inter, 0);
        }
      }
      renders++;
    }
  }
}

// Force lag even after newer GDP is published. The x-axis must describe the
// population actually used to compute each point's GDP per capita growth.
const through2025 = { ...economy, gdp: { ...economy.gdp, years: [2025] } };
for (const period of ["2024/2025", "2025/2026"]) {
  renderTabEconomy(balance, through2025, { ...baseState, period }, noopCallbacks);
  const { traces: [points], layout } = plotCalls.get("chart-gdp");
  assert.equal(points.x.length, 10);
  for (const [i, { geo }] of points.customdata.entries()) {
    const { gdp_yoy, pc_yoy } = economy.gdp.by_year["2025"][geo];
    const implied = 100 * ((100 + gdp_yoy) / (100 + pc_yoy) - 1);
    assert.ok(Math.abs(points.x[i] - implied) < 0.05, `${period} population mismatch for ${geo}`);
  }
  assert.ok(layout.xaxis.title.text.includes("2024/2025"));
  assert.ok(points.hovertemplate.includes("2024/2025"));
  const note = elements.get("gdp-period").textContent;
  assert.ok(note.includes("2024/2025"), note);
  assert.ok(note.includes("2025 vs. 2024"), note);
  assert.equal(note.includes("2025/2026"), period === "2025/2026");
}
for (const dataset of [through2025, null]) {
  renderTabEconomy(balance, dataset, { ...baseState, period: "1971/1972" }, noopCallbacks);
  assert.equal(elements.get("gdp-period").textContent, "");
}

// A missing year must never turn a four-year window into a five-year span.
const gap = { ...balance, periods: balance.periods.filter(p => p !== "2023/2024"),
  by_period: { ...balance.by_period } };
delete gap.by_period["2023/2024"];
const end2026 = { ...baseState, period: "2025/2026" };
renderTabSignals(balance, migration, economy, social, end2026, noopCallbacks);
assert.ok(elements.get("housing-backlog-title").textContent.includes("2022–2026"));
renderTabSignals(gap, migration, economy, social, end2026, noopCallbacks);
assert.equal(plotCalls.has("chart-housing-backlog"), false);
assert.equal(elements.get("chart-housing-backlog").querySelectorAll(".empty-state").length, 1);
assert.ok(!elements.get("housing-backlog-title").textContent.includes("2022–2026"));

const support = plotCalls.get("chart-support-ratio").traces[0];
assert.equal(support.y[support.x.indexOf(1971)], 7.81);
assert.ok(support.hovertemplate.includes("working-age residents"));

// Start the controller with a historical URL. Download labels should identify
// the flagship files' actual year even while the charts show a different year.
elements.set("download-links", new FakeElement("div"));
const manifest = readJson("manifest.json");
const dashboardUrl = "https://example.test/canpop/";
const controls = [
  "btn-trend-all", "btn-corridor-bars", "btn-afford-income",
  "btn-backlog-ratio", "btn-gdp-all", "btn-scale-count",
  "btn-copy-view", "share-view-status", "share-view-url", "focus-select",
];
for (const id of controls) {
  const element = new FakeElement("div", id);
  element.classList = { toggle() {} };
  elements.set(id, element);
}
const fallback = elements.get("share-view-url");
fallback.hidden = true;
let selectedFallback = false;
fallback.focus = () => {};
fallback.select = () => { selectedFallback = true; };

const listeners = {};
window.location = new URL(dashboardUrl + "#period=1985/1986");
window.history = {
  replaceState(_state, _title, hash) {
    window.location.hash = hash;
  },
};
window.addEventListener = (name, fn) => { listeners[name] = fn; };
globalThis.fetch = async (url) => ({ ok: true, json: () => readJson(path.basename(url)) });
await importMod("app.js");
await listeners.DOMContentLoaded();
assert.match(elements.get("balance-period").textContent, /July 1, 1985 to July 1, 1986/);
const links = elements.get("download-links").children;
assert.equal(links.length, 2);
for (const link of links) assert.ok(link.textContent.includes(manifest.latest_period));

// A link must round-trip chart options and sort order, including old links
// that never specified those settings.
const shared = "#tab=signals&period=2024/2025&terr=1&scale=count&focus=New+Brunswick"
  + "&trend=all&corridors=bars&afford=income&housing=ratio&gdp=all&sort=births.desc";
window.location.hash = shared;
listeners.hashchange();
for (const id of controls.slice(0, 6)) {
  assert.equal(elements.get(id).getAttribute("aria-pressed"), "true", id);
}
assert.equal(elements.get("focus-select").value, "New Brunswick");
assert.equal(new URLSearchParams(window.location.hash.slice(1)).get("sort"), "births.desc");
assert.ok(plotCalls.get("chart-housing-backlog").layout.xaxis.title.text.includes("Coverage Ratio"));
assert.equal(plotCalls.get("chart-gdp-trajectory").traces[0].x[0], 1982);

const copy = elements.get("btn-copy-view");
let copied;
window.navigator = { clipboard: { async writeText(url) { copied = url; } } };
await copy.listeners.click[0]();
assert.equal(copied, window.location.href);
assert.equal(elements.get("share-view-status").textContent, "View link copied.");
window.navigator.clipboard.writeText = async () => { throw new Error("Clipboard denied"); };
await copy.listeners.click[0]();
assert.equal(fallback.hidden, false);
assert.equal(fallback.value, copied);
assert.ok(selectedFallback);

window.location.hash = "#tab=migration&period=1985/1986&focus=Nunavut&housing=bogus&sort=invalid.asc";
listeners.hashchange();
assert.equal(fallback.hidden, true);
for (const id of controls.slice(0, 6)) {
  assert.equal(elements.get(id).getAttribute("aria-pressed"), "false", id);
}
assert.equal(elements.get("focus-select").value, "");
assert.equal(new URLSearchParams(window.location.hash.slice(1)).get("sort"), null);
assert.equal(plotCalls.get("chart-corridors").traces[0].type, "heatmap");

elements.get("btn-corridor-bars").listeners.click[0]();
assert.equal(new URLSearchParams(window.location.hash.slice(1)).get("corridors"), "bars");
assert.equal(plotCalls.get("chart-corridors").traces[0].type, "bar");

console.log(
  `JS frontend test suite PASSED (${renders} panel renders across annual and quarterly windows).`
);
