# Canadian Demographic Balance (`canpop`)

[![Deploy to GitHub Pages](https://github.com/sm86-git/canpop/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/sm86-git/canpop/actions/workflows/deploy-pages.yml)
[![Live Dashboard](https://img.shields.io/badge/Live_Dashboard-GitHub_Pages-2563EB?style=flat)](https://sm86-git.github.io/canpop/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-0F172A?style=flat)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-0D9488?style=flat)](LICENSE)

[**Open the live dashboard**](https://sm86-git.github.io/canpop/)

Explore population growth across Canada’s provinces and territories using 17 Statistics Canada tables. The dashboard opens on the latest rolling 12 months with all 13 provinces and territories. Choose Provinces (10) under Filters & history to exclude territories. Previously shared links retain their scope. The Python pipeline also generates annual print charts at 250 DPI.

## Find a view

- **[Overview](https://sm86-git.github.io/canpop/#view=overview)** shows the national population, net change and growth rate. Select a jurisdiction in the ranking to compare its trend with Canada’s.
- **[Explore Data](https://sm86-git.github.io/canpop/#view=explore&chart=balance)** groups 17 analyses under six subjects. Choose a subject and use the Analysis menu to switch charts or open the ranked table. Filters & history includes the date slider, historical presets, territory controls and jurisdiction highlight.
- **[Compare Provinces](https://sm86-git.github.io/canpop/#view=compare&geo=Ontario&geo=Alberta)** compares two to four provinces or territories. Each annual measure gives its reference year. A dash indicates unavailable data.

## Read the dates

The bold dates show the population observations at the start and end of the selected window. A quarter ends at the first observation of the next quarter.

| Window | Example | Population change |
|---|---|---:|
| [Rolling 12 months](https://sm86-git.github.io/canpop/#view=overview&mode=rolling&period=2026Q3) | Oct 1, 2025 – Oct 1, 2026 | +136,013 |
| [Quarterly](https://sm86-git.github.io/canpop/#view=overview&mode=quarter&period=2026Q3) | Jul 1, 2026 – Oct 1, 2026 | +61,529 |
| [Annual](https://sm86-git.github.io/canpop/#view=overview&period=2025%2F2026) | Jul 1, 2025 – Jul 1, 2026 | +189,425 |

These examples use the data available at [Statistics Canada’s December 16, 2026 release](https://www150.statcan.gc.ca/n1/daily-quotidien/261216/dq261216a-eng.htm). The linked views reflect subsequent revisions. Annual history begins in 1971/1972, quarterly history in 2021Q3 and rolling history in 2022Q2.

- **Estimate status** applies to the population at the end of the window. Select the badge for details. The build reads final, updated and preliminary ranges from the notes for [Table 17-10-0009-01](https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=1710000901). Where the notes give no recognized status, the badge is omitted.
- **Dashboard updated** shows when the displayed site was built, in Toronto time. The footer gives the exact UTC timestamp. A code-only deployment can change this date. An unchanged weekly check leaves it alone. Statistics Canada’s publication date is separate.

## Data and refresh schedule

Population comes from the two boundary stocks. International migration (17-10-0040-01), births and deaths (17-10-0059-01), interprovincial moves (17-10-0020-01) and bilateral corridors (17-10-0045-01) sum over the selected quarters. Gross quarterly moves can differ from annual counts. The build checks net flows against overlapping annual balances. Housing starts appear in the ranked table only for complete windows. Housing, economy, demographics, quality of life and PNG exports use annual periods.

Every Wednesday at 18:17 UTC the workflow downloads the 17 archives and compares SHA-256 hashes with the last deployment. Identical downloads skip the build and deployment. Manual runs and pushes still rebuild. Run `uv run canpop-build-site --phases 1-4 --refresh --serve` to refresh locally.

## Why This Exists

Headline population growth rates hide opposing drivers underneath. In 2025/2026, British Columbia (+0.14%) grew slightly as interprovincial arrivals (+6,928) and natural increase (+2,113) offset net international outflows (−987), while New Brunswick (+1.01%) grew because international inflows outweighed natural decline (−2,574) alongside 2.8% gross interprovincial mobility (12,218 arrivals and 12,235 departures).

Comparing demographic flows against housing starts, shelter inflation, real GDP per capita, crime severity, and primary healthcare access normally means manually joining 17 Statistics Canada tables with different calendars (July–July, quarterly, and annual), mixed scalar units, geography suffix conventions, and uneven publication lags. `canpop` automates the download, parsing, reconciliation checks, and static site build (~183 KB gzipped JSON payloads, with Plotly.js 2.35.2 loaded from CDN via Subresource Integrity).

## Annual print charts

![Canadian Demographic Balance, 2025/2026, 10 provinces](output/canadian_demographic_balance_2025_2026.png)

[Download the 2025/2026 chart with territories and gross interprovincial churn](output/canadian_demographic_balance_2025_2026_territories_churn.png). The Annual PNG menu always offers the latest July-to-July charts, even when viewing another period.

## 2025/2026 Preliminary Release Snapshot

Figures below reflect Statistics Canada's preliminary postcensal release for July 1, 2025 – July 1, 2026 (see the live dashboard for the latest refreshed values):

1. **Alberta accounted for 40% of national net growth:** Adding +76,419 residents (+1.52%) out of Canada's +189,425 (+0.46%), Alberta was the only province with positive gains across international (+35,457), interprovincial (+21,662), and natural change (+19,300).
2. **Non-permanent resident (NPR) outflows pushed the three largest provinces to the bottom:** National growth slowed from +2.85% (+1.14M) in 2023/2024 to +0.46% in 2025/2026 as net NPRs swung from +703,206 to −154,614—placing Ontario (+0.28%, #8), Quebec (+0.18%, #9), and British Columbia (+0.14%, #10) last among provinces.
3. **Half of Canada's provinces recorded natural decline:** Deaths exceeded births in all four Atlantic provinces (NS −3,498, NL −3,239, NB −2,574, PEI −152) and Quebec (−1,150), leaving permanent international migration as Eastern Canada's main growth buffer.

---

## Explore Data and Statistics Canada sources

All 17 tables download directly from public Statistics Canada CSV ZIP endpoints and cache in `./data/`.

| Subject | Analyses | Statistics Canada tables |
|---|---|---|
| Population | Components, ranked table, growth history | 17-10-0008-01, 17-10-0009-01, 17-10-0021-01, 17-10-0059-01 |
| Migration | Corridors, gross mobility, international flows, permit stocks and composition | 17-10-0020-01, 17-10-0022-01, 17-10-0040-01, 17-10-0045-01, 17-10-0121-01 |
| Housing | Starts, four-year balance, shelter inflation and income | 34-10-0135-01, 18-10-0005-01, 11-10-0190-01 |
| Economy | Real GDP per capita and its history | 36-10-0222-01 |
| Demographics | Aging, fertility and working-age residents per senior | 17-10-0005-01, 13-10-0418-01 |
| Quality of life | Crime severity and healthcare access | 35-10-0026-01, 13-10-0905-01 |

- **Shareable views:** **Copy view link** encodes the view, analysis, comparison jurisdictions, period, jurisdiction scope, highlight, chart options, and table sort in the URL hash (restored against current published StatCan data).
- **Source & period transparency:** The ranked table and GDP comparison display matched periods, direct StatCan table links, and the UTC build timestamp. See the [roadmap](docs/roadmap.md) for planned enhancements.

---

## Methodology & Checks

- **Parser-to-Table Accounting Parity:** For every province, territory, and Canada total across all 55 annual periods (1971/1972–2025/2026), the pipeline asserts that parsed components from Table `17-10-0008-01` sum to the July-to-July population change in Table `17-10-0009-01` (this verifies parser and join accuracy; it does not independently validate Statistics Canada's underlying postcensal estimates):

  ```text
  Population Change (Jul Y -> Jul Y+1)
    = Net Interprovincial Migration
    + Net International Migration  (Immigrants - Net Emigration + Net NPRs)
    + Natural Change               (Births - Deaths)
    + StatCan Residual             (0 in postcensal years)
  ```
- **Cross-Table Migration & Schema Checks:** Tables `17-10-0021-01` (`In − Out == Net`) and `17-10-0022-01` (all directed pairs, arrivals, and departures) reconcile to `17-10-0008-01` across all 55 periods. Loaders reject duplicate keys, missing required categories, unexpected scalar/unit labels, and incomplete latest-year provincial coverage.
- **Temporal Pairing Rules:** Housing starts (`34-10-0135-01`) sum exact July–June quarters (Q3+Q4+Q1+Q2). Real GDP per capita YoY (`36-10-0222-01` ÷ July 1 `17-10-0009-01`) pairs demographic period `Y/(Y+1)` with calendar year `Y+1` (`end_year`) so the denominator matches `Pop_Jul(Y+1) / Pop_Jul(Y)`; if GDP lags, both scatter axes align to the matched GDP year's demographic period. Other annual series (CPI, income, age, TFR, CSI, CCHS) pair on `start_year` (`Y`). Lags of 1–2 years display an amber badge; gaps `> 2 years` show an empty-state card with a jump button.
- **Derived Multi-Year Metrics & Continuity:** Rolling housing balances require four consecutive July–June periods (and omit shrinking or `<0.5%` 4-year growth provinces from `Coverage ×`). Working-age residents per senior (`15–64 ÷ 65+`) is computed from raw counts before rounding and measures age structure, not employment. Periods before 1991/1992 use StatCan's combined `Northwest Territories including Nunavut` series.

## Caveats & Limitations

- **Preliminary estimates & revisions:** The latest demographic year (2025/2026) uses Statistics Canada preliminary postcensal estimates. NPR and emigration components are regularly revised in subsequent releases.
- **Illustrative housing benchmark (`ΔPop ÷ 2.4`):** Dividing population change by a constant 2.4 persons per household is a rough rule-of-thumb benchmark, not a structural demand model. Average household size was ~3.5 in 1971, varies across provinces, and differs across NPR permit cohorts; treat 4-year cumulative figures as illustrative, especially on older periods.
- **Survey scope & series caveats:** CCHS (`13-10-0905-01`) covers provinces only (territories excluded; 95% confidence intervals shown on hover) and reflects COVID-19 collection changes in 2020. Shelter CPI includes mortgage interest cost alongside rent and housing prices. Chained (2017 $) GDP per capita YoY growth is comparable across provinces, whereas chained dollar levels are not strictly comparable cross-sectionally.
- **Co-movement is not causation:** Placing demographic growth alongside housing, inflation, GDP, crime, and healthcare panels surfaces co-movement and regional differences; it does not establish causal relationships.

---

## Quick Start

**Prerequisites:** Python 3.11+ and [`uv`](https://docs.astral.sh/uv/) (plus Node.js if running the JS frontend tests).

```bash
git clone https://github.com/sm86-git/canpop.git
cd canpop
uv sync
```

All 17 StatCan ZIP archives total ~17 MB on disk in `./data/`. Once cached, a full dashboard build takes ~5–10 seconds locally (`--refresh` re-downloads all 17 archives).

### Generate 250+ DPI Print Charts (`canpop`)

```bash
uv run canpop                                          # Default: 2025/2026, 10 provinces (250 DPI)
uv run canpop --period 2023/2024                       # Any July–July period (1971/1972–2025/2026)
uv run canpop --include-territories --gross-churn      # Add Yukon/NT/NU + Gross Churn column
uv run canpop --period 2025/2026 --dpi 300 --refresh   # Re-download cached ZIPs and render at 300 DPI
```

### Build & Preview the Dashboard (`canpop-build-site`)

```bash
uv run canpop-build-site --phases 1-4                  # Build ./site/ (~183 KB gzipped JSON + 250 DPI PNGs)
uv run canpop-build-site --phases 1-4 --serve          # Build & preview at http://127.0.0.1:8000/
uv run canpop-build-site --phases 1 --serve            # Fast Phase 1 build (3 core ZIPs only)
```

Builds stage into a temporary directory before replacing `--out-dir`; use a dedicated output directory.

---

## Project Layout

```text
├── .github/workflows/deploy-pages.yml  # Push, PR, manual & weekly CI test + GitHub Pages deploy
├── src/canpop/
│   ├── data.py                         # Core 17100008/0009/0021 cache, parser & reconciliation
│   ├── chart.py                        # 250+ DPI Matplotlib print chart renderer
│   ├── cli.py                          # `canpop` CLI entry point
│   ├── datasets/                       # Alignment engine, shared validators & Phase 2–4 parsers
│   └── site/                           # `canpop-build-site` exporter + static Plotly.js frontend
├── output/                             # Flagship 250 DPI PNG charts
└── tests/                              # Reconciliation, alignment, fault-injection, build & JS tests
```

---

## Development, Testing & Self-Hosting

```bash
uv sync --extra dev
uv run pytest -v -W error               # Warning-free suite across all 55 periods, loaders & JS
uv run playwright install chromium
uv run canpop-build-site --phases 1-4
uv run pytest -m browser -W error
uv run python -m canpop.site.revisions --previous prev/data --current site/data --out reports
```

`canpop.site.revisions` compares two builds across all JSON bundles (separating StatCan source ZIP hash changes from value changes and failing if historical coverage shrinks; use `--first-release` without a baseline). To verify the latest deployed release artifact locally via `gh`, run `bash scripts/download-pages-baseline.sh <owner/repo> <empty-dir>` and point `CANPOP_BROWSER_SITE` at `<empty-dir>/site` with `uv run pytest -m browser`.

**Fork & self-host on GitHub Pages:**
1. Fork this repository with default branch `main`.
2. In **Settings → Pages → Build and deployment → Source**, choose **GitHub Actions**.
3. Run [deploy-pages.yml](.github/workflows/deploy-pages.yml) once manually via **Actions → Run workflow** on `main` with `first_release: true` to establish the initial baseline. Subsequent pushes to `main`, manual dispatches, and weekly runs that detect changed archives automatically refresh StatCan ZIPs, check revisions and Chromium rendering, retain a SHA-256-verified release bundle for 90 days, and deploy to Pages. *(Note: GitHub pauses scheduled workflows after 60 days without repo activity; if the latest release artifact expires past 90 days, automated runs fail closed until you re-bootstrap via `workflow_dispatch` with `first_release: true`.)*

## License & Data Attribution

- **Code:** Released under the [MIT License](LICENSE).
- **Data:** Sourced from **Statistics Canada** under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence). Build timestamps and exact source ZIP SHA-256 checksums for the live site are published in `data/manifest.json`.
