# Canadian Demographic Balance (`canpop`)

[![Deploy to GitHub Pages](https://github.com/sm86-git/canpop/actions/workflows/deploy-pages.yml/badge.svg)](https://github.com/sm86-git/canpop/actions/workflows/deploy-pages.yml)
[![Live Dashboard](https://img.shields.io/badge/Live_Dashboard-GitHub_Pages-3B86A8?style=flat)](https://sm86-git.github.io/canpop/)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-1B222A?style=flat)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/License-MIT-C87D44?style=flat)](LICENSE)

**Live interactive 5-tab dashboard:** **[https://sm86-git.github.io/canpop/](https://sm86-git.github.io/canpop/)**

Publication-grade **250 DPI diverging stacked bar charts** and a **zero-server static multi-panel dashboard** built directly from official Statistics Canada CSV tables—no API keys, exact single-person reconciliation across 55 years (`1971/1972`–`2025/2026`), and automatic monthly GitHub Pages refreshes.

![The Canadian Demographic Balance (2025/2026, 10 Provinces)](output/canadian_demographic_balance_2025_2026.png)

*Also generated: [2025/2026 Provinces & Territories with Gross Interprovincial Churn (250 DPI PNG)](output/canadian_demographic_balance_2025_2026_territories_churn.png).*

---

## Why This Project Exists

Headline provincial population growth rates routinely obscure opposing demographic forces:

- A province growing **+0.14%** (British Columbia) because interprovincial inflows offset *negative* net international migration is experiencing a very different reality from one growing **+1.01%** (New Brunswick), where international arrivals overcome steep natural decline (**−2,574**) amid **1,438×** gross-to-net interprovincial churn.
- Connecting population shifts to housing supply, shelter inflation, real GDP per capita, crime severity, and primary healthcare access normally means manually reconciling 13 Statistics Canada tables with inconsistent date conventions (July–July vs. calendar vs. quarterly), mixed scalar units, geography suffix quirks, pre-1991 combined NWT/Nunavut boundaries, and uneven publication lags.

`canpop` automates the entire pipeline with reproducible Python code, strict accounting assertions, explicit lag badges for secondary surveys, and a ~120 KB gzipped static frontend that loads instantaneously on GitHub Pages.

## 2025/2026 At a Glance

1. **Alberta carried 40% of Canada's net growth:** Adding **+76,419** residents (**+1.52%**) out of Canada's **+189,425** (**+0.46%**), Alberta was the only province posting large gains across all three components—international (**+35,457**), interprovincial (**+21,662**), and natural increase (**+19,300**).
2. **Canada's three largest provinces dropped to the bottom as NPR outflows hit:** National growth cooled from **+2.85%** (`+1.14M`) in `2023/2024` to **+0.46%** in `2025/2026` as net non-permanent residents swung from **+703,206** to **−154,614**—pushing Ontario (**+0.28%**, #8), Quebec (**+0.18%**, #9), and British Columbia (**+0.14%**, #10, net international **−987**) to the bottom of the provincial table.
3. **Half of Canada's provinces are in natural decline:** Deaths exceeded births in all four Atlantic provinces (**NS −3,498**, **NL −3,239**, **NB −2,574**, **PEI −152**) plus **Quebec (−1,150)**, leaving permanent international inflows as Eastern Canada's sole growth buffer.

---

## Dashboard Panels & Statistics Canada Sources

All 13 tables download directly from Statistics Canada's public CSV ZIP endpoints and cache locally in `./data/`:

| Dashboard Tab | Panels | Statistics Canada Tables | Coverage & Alignment |
|---|---|---|---|
| **1. Demographic Balance & NPRs** | Diverging stacked balance bar, sortable table, Permanent vs. NPR split, 55-year trajectory | `17-10-0008-01`, `17-10-0009-01`, `17-10-0021-01` | `1971/1972`–`2025/2026` (exact Jul–Jul) |
| **2. Corridors & Permit Mix** | Origin→Destination net heatmap & bilateral bars, gross mobility vs. churn quadrant, quarterly NPR permit mix | `17-10-0022-01`, `17-10-0121-01` | Corridors `1971/1972`–`2025/2026`; NPR permits `2021`–`2026` |
| **3. Housing & Economy** | Housing starts vs. implied household demand (`ΔPop ÷ 2.4`), Shelter CPI / median after-tax income vs. domestic migration, Real GDP per capita YoY vs. pop growth | `34-10-0135-01`, `18-10-0005-01`, `36-10-0222-01`, `11-10-0190-01` | Housing exact 4Q Jul–Jun; CPI `1980`–`2025`; GDP `1982`–`2025`; Income `1976`–`2024` (auto lag badge) |
| **4. Age, Crime & Health** | `65+` share & TFR vs. natural change, Overall & Violent Crime Severity Index, `% without regular healthcare provider` vs. aging & growth | `17-10-0005-01`, `13-10-0418-01`, `35-10-0026-01`, `13-10-0905-01` | Age `1971`–`2026`; TFR `1991`–`2025`; CSI `1998`–`2025`; CCHS Health `2015`–`2024` (auto lag badge) |
| **5. Structural Signals** | Rolling 4-year cumulative housing surplus/backlog, 55-year working-age (`15–64`) per senior (`65+`) support ratio, Real GDP/capita dilution & rebound trajectory, 100%-stacked NPR permit mix | Derived client-side from Tabs 1–4 (zero extra payload) | Full rolling 4-yr & 55-yr windows (`1971`–`2026`) |

---

## Methodology & Verification Invariants

- **Exact Demographic Reconciliation:** For every province, territory, and Canada total across all 55 annual periods (`1971/1972`–`2025/2026`), the pipeline asserts zero unexplained discrepancy between Table `17-10-0009-01` (total population) and Table `17-10-0008-01` (components):

  ```text
  Population Change (Jul Y -> Jul Y+1)
    = Net Interprovincial Migration
    + Net International Migration  (Immigrants - Net Emigration + Net NPRs)
    + Natural Change               (Births - Deaths)
    + StatCan Residual             (0 in postcensal years like 2025/2026)
  ```
- **Cross-Table Migration Equality:** Table `17-10-0021-01` (`In − Out == Net`) and Table `17-10-0022-01` (`Σ Inflows − Σ Outflows`) are verified to match Table `17-10-0008-01` `Net interprovincial migration` to the single person.
- **Historical Territory Continuity:** Periods prior to `1991/1992` automatically use Statistics Canada's combined `Northwest Territories including Nunavut` series and update chart footers accordingly.
- **No Silent Temporal Mismatches:** Secondary calendar-year tables are matched deterministically against the selected demographic period; 1–2 year publication lags display an explicit amber lag badge (e.g. `2024 (1 yr lag vs. 2025/2026)`), and gaps `> 2 years` render an empty-state card with a jump button rather than pairing stale data.

---

## Quick Start

**Prerequisites:** Python `3.11+` and [`uv`](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sm86-git/canpop.git
cd canpop
uv sync
```

### Generate 250+ DPI Print Charts (`canpop`)

```bash
uv run canpop                                          # Default: 2025/2026, 10 provinces (250 DPI)
uv run canpop --period 2023/2024                       # Any July–July period (1971/1972–2025/2026)
uv run canpop --include-territories --gross-churn      # Add Yukon/NT/NU + Gross Churn column
uv run canpop --period 2025/2026 --dpi 300 --refresh   # Re-download cached ZIPs and render at 300 DPI
```

### Build & Preview the Interactive Dashboard (`canpop-build-site`)

```bash
uv run canpop-build-site --phases 1-4                  # Build ./site/ (~120 KB gzipped JSON + 250 DPI PNGs)
uv run canpop-build-site --phases 1-4 --serve          # Build & preview at http://127.0.0.1:8000/
uv run canpop-build-site --phases 1 --serve            # Fast Phase 1 build (uses only 3 core ZIPs)
```

---

## Project Layout

```text
├── .github/workflows/deploy-pages.yml  # Monthly + push-to-main CI test & GitHub Pages deploy
├── src/canpop/
│   ├── data.py                         # Core 17100008/0009/0021 cache, parser & reconciliation
│   ├── chart.py                        # 250+ DPI editorial Matplotlib print chart renderer
│   ├── cli.py                          # `canpop` CLI entry point
│   ├── datasets/                       # Alignment engine + Phase 2–4 StatCan parsers
│   └── site/                           # `canpop-build-site` exporter + static Plotly.js frontend
├── output/                             # Flagship 250 DPI PNG charts
└── tests/                              # 39 reconciliation, alignment, layout, site-build & JS tests
```

---

## Development, Testing & Self-Hosting

```bash
uv sync --extra dev
uv run pytest -v -W error               # Strict warning-free test run across all 55 periods & layouts
```

**Fork & self-host for free on GitHub Pages:**
1. Fork this repository and ensure the default branch is `main`.
2. Go to **Settings → Pages → Build and deployment → Source** and choose **GitHub Actions**.
3. [deploy-pages.yml](.github/workflows/deploy-pages.yml) downloads fresh Statistics Canada ZIPs, runs the full `pytest -v -W error` verification suite, builds `./site/`, and publishes automatically on push, manual dispatch, or the 1st of every month.

## Inspiration

The flagship diverging stacked bar layout is visually inspired by the 50-state **"The Demographic Balance — Where America is growing, shrinking & why"** chart (U.S. Census Bureau Vintage 2025, *MapifyStats / States Demographics*) and the editorial data-journalism aesthetic of the **Financial Times** and **The Economist**—adapted for Canada using official Statistics Canada tables and extended into a 5-tab interactive dashboard.

## License & Data Attribution

- **Code:** Released under the [MIT License](LICENSE).
- **Data:** Sourced from **Statistics Canada** under the [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/reference/licence). Values for the most recent demographic year (`2025/2026`) reflect Statistics Canada preliminary postcensal estimates and are automatically refreshed as revised releases publish.
