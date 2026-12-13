# Canadian Demographic Balance (`canpop`)

[![Deploy to GitHub Pages](https://github.com/sm86-git/canpop/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/sm86-git/canpop/actions/workflows/deploy-pages.yml)
[![Live Dashboard](https://img.shields.io/badge/Live_Dashboard-GitHub_Pages-3B86A8?style=flat)](https://sm86-git.github.io/canpop/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-1B222A?style=flat)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-C87D44?style=flat)](LICENSE)

Python pipeline and static 5-tab dashboard that breaks down Canadian provincial and territorial population growth from 13 public Statistics Canada CSV tables (1971/1972–2025/2026) and generates 250 DPI print charts.

**Live dashboard:** **[https://sm86-git.github.io/canpop/](https://sm86-git.github.io/canpop/)**

![The Canadian Demographic Balance (2025/2026, 10 Provinces)](output/canadian_demographic_balance_2025_2026.png)

*Also generated: [2025/2026 Provinces & Territories with Gross Interprovincial Churn (250 DPI PNG)](output/canadian_demographic_balance_2025_2026_territories_churn.png).*

---

## Why This Exists

Headline population growth rates hide opposing drivers underneath. In 2025/2026, British Columbia (+0.14%) grew slightly as interprovincial arrivals (+6,928) and natural increase (+2,113) offset net international outflows (−987), while New Brunswick (+1.01%) grew because international inflows outweighed natural decline (−2,574) alongside 2.8% gross interprovincial mobility (12,218 arrivals and 12,235 departures).

Comparing demographic flows against housing starts, shelter inflation, real GDP per capita, crime severity, and primary healthcare access normally means manually joining 13 Statistics Canada tables with different calendars (July–July, quarterly, and annual), mixed scalar units, geography suffix conventions, and uneven publication lags. `canpop` automates the download, parsing, reconciliation checks, and static site build (~120 KB gzipped JSON payloads, with Plotly.js 2.35.2 loaded from CDN via Subresource Integrity).

## 2025/2026 Preliminary Release Snapshot

Figures below reflect Statistics Canada's preliminary postcensal release for July 1, 2025 – July 1, 2026 (see the live dashboard for the latest refreshed values):

1. **Alberta accounted for 40% of national net growth:** Adding +76,419 residents (+1.52%) out of Canada's +189,425 (+0.46%), Alberta was the only province with positive gains across international (+35,457), interprovincial (+21,662), and natural change (+19,300).
2. **Non-permanent resident (NPR) outflows pushed the three largest provinces to the bottom:** National growth slowed from +2.85% (+1.14M) in 2023/2024 to +0.46% in 2025/2026 as net NPRs swung from +703,206 to −154,614—placing Ontario (+0.28%, #8), Quebec (+0.18%, #9), and British Columbia (+0.14%, #10) last among provinces.
3. **Half of Canada's provinces recorded natural decline:** Deaths exceeded births in all four Atlantic provinces (NS −3,498, NL −3,239, NB −2,574, PEI −152) and Quebec (−1,150), leaving permanent international migration as Eastern Canada's main growth buffer.

---

## Dashboard Tabs & Statistics Canada Sources

All 13 tables download directly from Statistics Canada's public CSV ZIP endpoints (no API key required) and cache locally in `./data/`:

| Tab | What It Shows | Statistics Canada Tables |
|---|---|---|
| **1. Demographic Balance & NPRs** | Diverging stacked components bar, sortable table, permanent vs. NPR split, 55-year trajectory | `17-10-0008-01`, `17-10-0009-01`, `17-10-0021-01` |
| **2. Corridors & Permit Mix** | Origin–destination net flow matrix, gross mobility vs. net migration quadrant, quarterly NPR stock by permit type | `17-10-0022-01`, `17-10-0121-01` |
| **3. Housing & Economy** | 4-quarter July–June housing starts vs. illustrative demand, Shelter Consumer Price Index (CPI) / median after-tax income vs. domestic migration, Real GDP per capita vs. population growth | `34-10-0135-01`, `18-10-0005-01`, `36-10-0222-01`, `11-10-0190-01` |
| **4. Age, Crime & Health** | 65+ share & Total Fertility Rate (TFR) vs. natural change, Overall & Violent Crime Severity Index (CSI), Canadian Community Health Survey (CCHS) adults without a regular healthcare provider | `17-10-0005-01`, `13-10-0418-01`, `35-10-0026-01`, `13-10-0905-01` |
| **5. Structural Signals** | Rolling 4-year cumulative housing balance, 55-year working-age (15–64) per senior (65+) support ratio, Real GDP per capita YoY trajectory, 100%-stacked NPR permit mix | Derived client-side from Tabs 1–4 |

---

The ranked Balance table and the GDP comparison show the periods used, links to the underlying Statistics Canada tables and the dashboard build time in UTC. The build time records when the dashboard was generated. Each source has its own publication schedule.

Use **Copy view link** to share the selected tab, period, jurisdiction scope, highlight, chart options, and table sort. The link opens that view using the dashboard's current published data. Statistics Canada revisions can change the values shown for the same period.

See the [dashboard roadmap](docs/roadmap.md) for planned usability work and future features.

## Methodology & Checks

- **Parser-to-Table Accounting Parity:** For every province, territory, and Canada total across all 55 annual periods (1971/1972–2025/2026), the pipeline asserts that parsed components from Table `17-10-0008-01` sum to the July-to-July population change in Table `17-10-0009-01` (this verifies parser and join accuracy; it does not independently validate Statistics Canada's underlying postcensal estimates):

  ```text
  Population Change (Jul Y -> Jul Y+1)
    = Net Interprovincial Migration
    + Net International Migration  (Immigrants - Net Emigration + Net NPRs)
    + Natural Change               (Births - Deaths)
    + StatCan Residual             (0 in postcensal years)
  ```
- **Cross-Table Migration & Schema Checks:** Table `17-10-0021-01` (`In − Out == Net`) and Table `17-10-0022-01` reconcile to `17-10-0008-01` across all 55 periods. Before compressing the matrix, the build requires every directed pair, including explicit zeros, and checks arrivals and departures separately against `17-10-0021-01`. Secondary loaders reject duplicate keys, missing required categories, unexpected scalar/unit labels, and missing provincial coverage in the latest period.
- **Temporal Pairing Rules:** Housing starts (`34-10-0135-01`) sum exact July–June quarters (Q3+Q4+Q1+Q2). Real GDP per capita YoY (`36-10-0222-01` ÷ July 1 `17-10-0009-01`) pairs demographic period `Y/(Y+1)` with calendar year `Y+1` (`end_year`) so the YoY denominator matches `Pop_Jul(Y+1) / Pop_Jul(Y)`. If GDP lags, both scatter axes use the demographic period ending in the matched GDP year. The badge identifies the lag. Other annual secondary series (CPI, income, age, TFR, CSI, CCHS) pair on `start_year` (`Y`). Lags of 1–2 years show an amber lag badge; gaps `> 2 years` show an empty-state card with a jump button.
- **Rolling windows and age ratios:** Housing balances require four consecutive July–June periods. Working-age residents per senior is the count aged 15–64 divided by the count aged 65+, rounded once. It measures age composition, not employment.
- **Historical Territory Continuity:** Periods before 1991/1992 use Statistics Canada's combined `Northwest Territories including Nunavut` series.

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

All 13 StatCan ZIP archives total ~17 MB on disk in `./data/`. Once cached, a full dashboard build takes ~5–10 seconds locally (`--refresh` re-downloads all 13 archives).

### Generate 250+ DPI Print Charts (`canpop`)

```bash
uv run canpop                                          # Default: 2025/2026, 10 provinces (250 DPI)
uv run canpop --period 2023/2024                       # Any July–July period (1971/1972–2025/2026)
uv run canpop --include-territories --gross-churn      # Add Yukon/NT/NU + Gross Churn column
uv run canpop --period 2025/2026 --dpi 300 --refresh   # Re-download cached ZIPs and render at 300 DPI
```

### Build & Preview the Dashboard (`canpop-build-site`)

```bash
uv run canpop-build-site --phases 1-4                  # Build ./site/ (~120 KB gzipped JSON + 250 DPI PNGs)
uv run canpop-build-site --phases 1-4 --serve          # Build & preview at http://127.0.0.1:8000/
uv run canpop-build-site --phases 1 --serve            # Fast Phase 1 build (3 core ZIPs only)
```

---

The builder stages the bundle before publishing. Print links show the latest available period even when viewing historical data. `--skip-pngs` removes only generated PNGs identified by the previous manifest. Use a dedicated output directory for site assets.

## Project Layout

```text
├── .github/workflows/deploy-pages.yml  # Push, PR, manual & monthly CI test + GitHub Pages deploy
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
uv run pytest -v -W error               # Warning-free test run across all 55 periods, loaders & JS
```

To compare two complete builds, pass the directories containing their manifests and payloads.

```bash
uv run python -m canpop.site.revisions --previous previous/data --current site/data --out reports
```

The Markdown report summarizes revisions. The JSON report lists all changed balance values and separates source ZIP hash changes from changes in the published observations. Missing historical coverage fails the comparison. For a first release, use `--first-release` in place of `--previous`.

**Fork & self-host on GitHub Pages:**
1. Fork this repository with default branch `main`.
2. In **Settings → Pages → Build and deployment → Source**, choose **GitHub Actions**.
3. For the **first deployment** on a new fork, run [deploy-pages.yml](.github/workflows/deploy-pages.yml) manually via **Actions → Run workflow** on `main` with **Start a baseline if this repository has never deployed Pages** (`first_release: true`) checked. After that initial baseline exists, `deploy-pages.yml` automatically runs offline checks, refreshes StatCan ZIPs, builds `./site/` (recording UTC build time and per-ZIP SHA-256 hashes in `data/manifest.json`), verifies accounting/revisions and Chromium rendering, and deploys on `push` to `main`, manual dispatch, or the 1st of each month. *(Note: GitHub pauses scheduled workflows on public repos after 60 days without repo activity; if prior artifacts expire past 90 days, trigger `workflow_dispatch` with `first_release: true`.)*

## Inspiration

The flagship diverging stacked bar layout is visually inspired by the 50-state **"The Demographic Balance — Where America is growing, shrinking & why"** chart (U.S. Census Bureau Vintage 2025, *MapifyStats / States Demographics*), adapted for Canada using official Statistics Canada tables and extended into a 5-tab interactive dashboard.

## License & Data Attribution

- **Code:** Released under the [MIT License](LICENSE).
- **Data:** Sourced from **Statistics Canada** under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence). Build timestamps and exact source ZIP SHA-256 checksums for the live site are published in `data/manifest.json`.

### Inspect a release or rehearse recovery

The Pages workflow compares each fresh build against the artifact from the latest successful deployment. It checks the accounting, historical coverage, and Chromium rendering before uploading the candidate site. Each successful build includes a revision report in the Actions summary. The **canpop-release** artifact retains the exact Pages tar archive, its SHA-256 digest, and the reports for up to 90 days, subject to repository retention settings. Preserve a separate copy if you need a longer recovery window. The original short-lived **github-pages** artifact supports the first comparison after upgrading the workflow.

For a repository's first deployment, manually dispatch the workflow on `main` and enable **Start a baseline if this repository has never deployed Pages** (`first_release: true`). An expired or missing artifact for the latest known deployment fails closed on automated runs (never silently falling back to an older run); either recover the original bundle or explicitly re-bootstrap a new baseline via `workflow_dispatch` with `first_release: true`.

To restore and verify the most recent successful bundle locally without refreshing Statistics Canada data, use an authenticated GitHub CLI. Set `recovery_dir` to an empty scratch directory.

```bash
recovery_dir="$(mktemp -d)"
bash scripts/download-pages-baseline.sh sm86-git/canpop "$recovery_dir"
uv run python -m playwright install chromium
CANPOP_BROWSER_SITE="$recovery_dir/site" uv run pytest -q -m browser tests/browser -k release
```

For an older recovery point, download the named **canpop-release** artifact from the intended successful deployment run. Verify `site.tar.sha256` in the download directory with `shasum -a 256 -c site.tar.sha256`, then extract `site.tar` and use its site directory in the same browser command. Keep the source commit and workflow run ID with the recovered bundle. The rehearsal prepares a verified site directory for Pages; it does not change the live deployment.
