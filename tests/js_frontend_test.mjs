/**
 * Zero-dependency Node test suite for the 4-tab Plotly.js frontend.
 * Invoked by pytest: `node tests/js_frontend_test.mjs <built_site_dir>`
 */

import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const siteDir = process.argv[2];
if (!siteDir) {
  throw new Error("Usage: node tests/js_frontend_test.mjs <built_site_dir>");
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

// 1. resolveSecondaryYear validation & edge cases
assert.throws(() => theme.resolveSecondaryYear("2025/2026", [2025], "start_year", -1));
assert.throws(() => theme.resolveSecondaryYear("2025/2026", [2025], "mid_year", 2));
assert.equal(theme.clampJumpPeriod(2026, balance.periods), balance.latest_period);
assert.equal(theme.clampJumpPeriod(null, balance.periods), null);
assert.ok(!theme.formatYearRange(theme.resolveSecondaryYear("2025/2026", [])).includes("null"));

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

// 5. Tab 5 spot checks on 2025/2026 & 1971/1972 (insufficient 4-yr window -> clean empty-state -> recovers cleanly)
renderTabSignals(balance, migration, economy, social, { ...baseState, period: "1971/1972" }, noopCallbacks);
assert.equal(elements.get("chart-housing-backlog").querySelectorAll(".empty-state").length, 1);
assert.equal(elements.get("chart-npr-share").querySelectorAll(".empty-state").length, 1);

renderTabSignals(balance, migration, economy, social, baseState, noopCallbacks);
assert.equal(elements.get("chart-housing-backlog").querySelectorAll(".empty-state").length, 0);
assert.equal(elements.get("chart-npr-share").querySelectorAll(".empty-state").length, 0);
const nprShareCall = plotCalls.get("chart-npr-share");
assert.equal(nprShareCall.traces.length, 4);
assert.equal(nprShareCall.traces[0].y[0], "Quebec", "Quebec should rank #1 in Asylum share of NPRs");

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

console.log(
  `JS frontend test suite PASSED (${renders} panel renders across ${balance.periods.length} periods).`
);
