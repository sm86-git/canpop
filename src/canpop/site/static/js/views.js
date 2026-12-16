import {baseLayout, fmtInt, fmtSignedInt, fmtSignedPct, mountPlot} from "./theme.js";

const el = id => document.getElementById(id);
const pct = n => fmtSignedPct(n, Math.abs(n) < 0.005 && n !== 0 ? 4 : 2);
const topics = {
  Population: [
    ["balance", "Growth components", "balance"], ["table", "Ranked table", "balance"],
    ["trend", "Growth over time", "balance"]
  ],
  Migration: [
    ["corridors", "Interprovincial corridors", "migration"], ["churn-quadrant", "Gross mobility", "migration"],
    ["npr-split", "International migration", "balance"], ["npr-permits", "Permit stocks", "migration"],
    ["npr-share", "Permit composition", "signals"]
  ],
  Housing: [
    ["housing", "Housing starts", "economy"], ["housing-backlog", "Four-year housing balance", "signals"],
    ["afford", "Shelter costs and income", "economy"]
  ],
  Economy: [["gdp", "GDP per capita", "economy"], ["gdp-trajectory", "GDP over time", "signals"]],
  Demographics: [["age-fertility", "Aging and fertility", "social"], ["support-ratio", "Working-age residents per senior", "signals"]],
  "Quality of life": [["crime", "Crime severity", "social"], ["health", "Healthcare access", "social"]]
};
export const analyses = new Map(Object.entries(topics).flatMap(([topic, items]) =>
  items.map(([key, label, tab]) => [key, {topic, label, tab}])));

export function wireViews(navigate, choose, changeComparison) {
  if (!el("explorer")) return;
  for (const [topic, entries] of Object.entries(topics)) {
    for (const id of ["topics", "more-topics"]) {
      const button = document.createElement("button");
      button.textContent = topic;
      button.dataset.analysis = entries[0][0];
      button.dataset.topic = topic;
      el(id).append(button);
    }
  }
  document.querySelectorAll("[data-view]").forEach(b => b.onclick = () => navigate(b.dataset.view));
  document.querySelectorAll("[data-analysis]").forEach(b => b.onclick = () => {
    choose(b.dataset.analysis);
    if (!b.closest("#topics")) el("explorer").scrollIntoView({block:"start"});
  });
  el("remove-highlight").onclick = () => el("btn-clear-focus").click();
  el("analysis").onchange = e => choose(e.target.value);
  el("choices").onchange = e => changeComparison(Number(e.target.dataset.index), e.target.value);
  el("choices").onclick = e => {
    if (e.target.matches("button")) changeComparison(Number(e.target.dataset.index), "");
  };
  document.addEventListener("click", e => {
    if (!el("estimate").contains(e.target)) el("estimate").open = false;
    if (!el("filters").contains(e.target)) el("filters").open = false;
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape") {
      el("filters").open = false;
      el("estimate").open = false;
    }
  });
}

export function syncViews(state, current) {
  if (!el("explorer")) return;
  const focus = current.rows.find(r => r.geo === state.focusGeo);
  el("focus-summary").hidden = !focus || state.view === "compare";
  if (focus) {
    el("focus-name").textContent = focus.geo;
    el("focus-values").textContent = [
      fmtInt(focus.pop1) + " residents", fmtSignedInt(focus.tot) + " (" + pct(focus.tot_pct) + ")",
      "Natural change " + fmtSignedInt(focus.nat), "Interprovincial " + fmtSignedInt(focus.inter),
      "International " + fmtSignedInt(focus.intl), "Net NPR " + fmtSignedInt(focus.npr)
    ].join(" · ");
  }
  const explore = state.view === "explore";
  el("panel-root").hidden = el("explorer").hidden = !explore;
  el("overview").hidden = el("intro").hidden = state.view !== "overview";
  el("geo-controls").hidden = state.view === "compare";
  el("compare").hidden = state.view !== "compare";
  el("kpi-ribbon").hidden = state.view !== "overview";
  document.querySelectorAll("[data-view]").forEach(b =>
    b.setAttribute("aria-pressed", b.dataset.view === state.view));
  if (!explore) return;
  const topic = analyses.get(state.chart)?.topic;
  document.querySelectorAll("#topics button").forEach(b =>
    b.setAttribute("aria-pressed", b.dataset.topic === topic));
  const select = el("analysis");
  select.replaceChildren();
  if (!topic) select.add(new Option("All charts from shared view", ""));
  for (const [group, entries] of Object.entries(topics)) {
    const options = document.createElement("optgroup");
    options.label = group;
    for (const [id, label] of entries) options.append(new Option(label, id));
    select.append(options);
  }
  select.value = state.chart;
  for (const id of analyses.keys()) {
    const card = el(id === "table" ? "balance-table" : "chart-" + id).closest("article");
    // Use a single visibility decision for the selected analysis and legacy grouped links.
    card.hidden = state.chart ? id !== state.chart : card.closest("[data-group]").dataset.group !== state.tab;
  }
}

export function renderOverview(data, state, focus) {
  const {period, mode} = state;
  const {canada: ca, rows} = data.by_period[period];
  const i = data.periods.indexOf(period);
  const previous = data.periods[i - (mode === "quarter" ? 4 : 1)];
  const prior = data.by_period[previous]?.canada;
  const direction = ca.tot < 0 ? "fell" : "grew";
  el("headline").textContent = ca.tot
    ? "Canada’s population " + direction + " by " + pct(Math.abs(ca.tot_pct)).slice(1)
    : "Canada’s population held steady";
  if (prior && ca.tot_pct > 0 && prior.tot_pct > 0 && pct(ca.tot_pct) !== pct(prior.tot_pct)) {
    const verb = ca.tot_pct < prior.tot_pct ? "slowed" : "accelerated";
    el("headline").textContent = "Canada’s population growth " + verb + " to " + pct(ca.tot_pct).slice(1);
  }
  el("context").textContent = prior
    ? "Growth was " + pct(prior.tot_pct) + (mode === "rolling" ? " in the 12 months through " : " in ") +
      previous + (mode === "quarter" ? ", the same quarter a year earlier." : ".")
    : "Population change over the selected period.";
  const detail = [
    ["Starting population", fmtInt(ca.pop0)], ["Births", fmtInt(ca.births)],
    ["Deaths", fmtInt(ca.deaths)], ["Immigrants", fmtInt(ca.imm)],
    ["Net emigration", fmtSignedInt(ca.emig)], ["Net non-permanent residents", fmtSignedInt(ca.npr)]
  ];
  if (ca.stock != null) detail.push(["Non-permanent residents at period end", fmtInt(ca.stock)]);
  if (prior) detail.push(["Growth rate change vs. " + previous, fmtSignedPct(ca.tot_pct - prior.tot_pct).replace("%", " pp")]);
  el("detail-list").replaceChildren(...detail.map(([name, value]) => {
    const line = document.createElement("div");
    const term = document.createElement("dt");
    const amount = document.createElement("dd");
    term.textContent = name;
    amount.textContent = value;
    line.append(term, amount);
    return line;
  }));
  const visible = rows.filter(r => state.includeTerritories || data.provinces.includes(r.geo));
  const leader = visible[0];
  el("rank-title").textContent = leader.geo + " had the highest growth rate";
  el("rank-note").textContent = "Population change across " + visible.length +
    (state.includeTerritories ? " provinces and territories" : " provinces") + ". Select a row to highlight it.";
  const max = Math.max(...visible.map(r => r.tot_pct), 0);
  const min = Math.min(...visible.map(r => r.tot_pct), 0);
  const range = max - min || 1;
  const zero = -min / range * 100;
  el("ranking").replaceChildren(...visible.map(r => {
    const b = document.createElement("button");
    b.setAttribute("aria-pressed", r.geo === state.focusGeo);
    const label = document.createElement("span");
    label.textContent = r.geo;
    const track = document.createElement("span");
    track.className = "track";
    track.style.setProperty("--zero", zero + "%");
    const bar = document.createElement("i");
    bar.style.left = (Math.min(r.tot_pct, 0) - min) / range * 100 + "%";
    bar.style.width = Math.abs(r.tot_pct) / range * 100 + "%";
    bar.hidden = r.tot_pct === 0;
    if (r.tot < 0) bar.className = "loss";
    track.append(bar);
    const rate = document.createElement("strong");
    rate.textContent = pct(r.tot_pct);
    const count = document.createElement("span");
    count.textContent = fmtSignedInt(r.tot);
    b.append(label, track, rate, count);
    b.onclick = () => { focus(r.geo); el("ranking").children[visible.indexOf(r)].focus({preventScroll:true}); };
    return b;
  }));
  const parts = [["Natural change", ca.nat], ["Net permanent migration", ca.imm - ca.emig],
    ["Net non-permanent residents", ca.npr]];
  if (ca.resid) parts.push(["Statistical residual", ca.resid]);
  el("drivers-note").textContent = "Net international migration totalled " + fmtSignedInt(ca.intl) +
    ". Moves between provinces cancel out nationally.";
  let running = 0;
  const steps = parts.map(([label, value]) => {
    const start = running;
    running += value;
    return {label, start, value};
  });
  steps.push({label:"Total change", start:0, value:ca.tot});
  const low = Math.min(0, ...steps.map(s => s.start + s.value));
  const high = Math.max(0, ...steps.map(s => s.start + s.value));
  el("drivers").replaceChildren(...steps.map(({label, start, value}) => {
    const row = document.createElement("div");
    const track = document.createElement("span");
    track.className = "track";
    track.style.setProperty("--zero", -low / (high-low || 1) * 100 + "%");
    const bar = document.createElement("i");
    bar.style.left = (start + Math.min(0,value) - low) / (high-low || 1) * 100 + "%";
    bar.style.width = Math.abs(value) / (high-low || 1) * 100 + "%";
    bar.hidden = value === 0;
    if (value < 0) bar.className = "loss";
    track.append(bar);
    const count = document.createElement("strong");
    count.textContent = fmtSignedInt(value);
    row.append(label, track, count);
    return row;
  }));
  const history = data.periods.slice(Math.max(0,i-11), i+1);
  el("history-note").textContent = (mode === "quarter" ? "Quarterly change, unadjusted for seasonality" :
    "12-month growth") + " through " + period + ".";
  const traces = ["Canada", state.focusGeo].filter(Boolean).map((geo, index) => ({
    type:"scatter", mode:"lines+markers", name:geo, x:history,
    y:history.map(p => (index ? data.by_period[p].rows.find(r => r.geo === geo) : data.by_period[p].canada)?.tot_pct ?? null),
    line:{color:index ? "#be632b" : "#136d64",width:3}, marker:{size:7},
    hovertemplate:"%{x} · %{y:.3f}%<extra>%{fullData.name}</extra>"
  }));
  mountPlot(el("national-history"), traces, baseLayout({
    height:295, margin:{t:20,b:65,l:52,r:25}, showlegend:traces.length>1,
    legend:{orientation:"h",y:1.2}, xaxis:{type:"category",nticks:6},
    yaxis:{ticksuffix:"%",rangemode:"tozero",gridcolor:"#e6ebe9"}
  }));
}

export function renderComparison(datasets, state) {
  const {balance, economy, social} = datasets;
  const {rows, start, end} = balance.by_period[state.period];
  const names = rows.map(r => r.geo).sort();
  const selected = state.compare;
  el("choices").replaceChildren();
  for (let i = 0; i < Math.min(4, selected.length+1); i++) {
    const group = document.createElement("div");
    const select = document.createElement("select");
    select.dataset.index = i;
    select.setAttribute("aria-label", "Jurisdiction " + (i+1));
    if (!selected[i]) select.add(new Option("+ Add jurisdiction", ""));
    for (const geo of names) {
      if (geo === selected[i] || !selected.includes(geo)) select.add(new Option(geo, geo));
    }
    select.value = selected[i] || "";
    group.append(select);
    if (selected[i] && selected.length > 2) {
      const remove = document.createElement("button");
      remove.dataset.index = i;
      remove.textContent = "×";
      remove.setAttribute("aria-label", "Remove " + selected[i]);
      group.append(remove);
    }
    el("choices").append(group);
  }
  const table = el("comparison");
  table.replaceChildren();
  const header = table.createTHead().insertRow();
  for (const name of ["Measure", ...selected]) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = name;
    header.append(th);
  }
  const body = table.createTBody();
  const metric = (label, read, format=fmtInt) => {
    const tr = body.insertRow();
    const th = document.createElement("th");
    th.scope = "row";
    th.textContent = label;
    tr.append(th);
    for (const geo of selected) {
      const value = read(rows.find(r => r.geo === geo));
      tr.insertCell().textContent = value == null ? "—" : format(value);
    }
  };
  metric("Population", r => r.pop1);
  metric("Growth rate", r => r.tot_pct, pct);
  for (const [key,label] of [["tot","Net change"],["nat","Natural change"],["inter","Net interprovincial migration"],
    ["intl","Net international migration"],["npr","Of which, net non-permanent residents"]]) {
    metric(label, r => r[key], fmtSignedInt);
  }
  metric("Housing starts", r => start ? r.starts : economy?.housing_starts.by_period[state.period]?.[r.geo]);
  const y0 = Number((start || state.period).slice(0,4));
  const y1 = Number(end?.slice(0,4) || state.period.split("/")[1]);
  const annual = (label, series, field, suffix="", year=y0) => {
    const match = series?.years.filter(y => y <= year && y >= year - (series.max_lag_years ?? 2)).at(-1);
    if (!match) return;
    metric(label + " · " + match, r => {
      const item = series.by_year[match][r.geo];
      return field ? item?.[field] : item;
    }, v => v.toLocaleString("en-CA") + suffix);
  };
  annual("Real GDP per capita ($)", economy?.gdp, "pc", "", y1);
  annual("Median after-tax income ($)", economy?.income);
  annual("Shelter inflation", economy?.cpi, "shelter", "%");
  annual("Population aged 65+", social?.age, "s65", "%");
  annual("Fertility rate", social?.fertility);
  annual("Crime severity index", social?.crime, "csi");
  annual("Adults without a regular provider", social?.health, "without_p", "%");
}
