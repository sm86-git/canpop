# Canadian Demographic Balance (`canpop`)

Generates both **publication-grade 250 DPI static charts** and a **free-to-host GitHub Pages interactive 4-tab dashboard** from official Statistics Canada direct CSV tables:

- **Core Demographic Balance:** `17-10-0008-01` (components), `17-10-0009-01` (quarterly population), `17-10-0021-01` (interprovincial gross churn)
- **Corridors & Temporary Residents:** `17-10-0022-01` (origin–destination matrix), `17-10-0121-01` (NPRs by permit type)
- **Housing & Economy:** `34-10-0135-01` (quarterly housing starts), `18-10-0005-01` (All-items & Shelter CPI), `36-10-0222-01` (Chained 2017$ real GDP), `11-10-0190-01` (median after-tax income)
- **Age, Crime & Health:** `17-10-0005-01` (age structure), `13-10-0418-01` (total fertility rate), `35-10-0026-01` (Crime Severity Index), `13-10-0905-01` (CCHS regular healthcare provider access)

## 1. Static Print Chart CLI (`canpop`)

```bash
uv sync --extra dev
uv run canpop                                          # Default: 2025/2026, 10 provinces (250 DPI)
uv run canpop --period 2023/2024                       # Any historical period (1971/1972–2025/2026)
uv run canpop --include-territories --gross-churn      # Include territories + Gross Churn column
uv run canpop --period 2025/2026 --dpi 300 --refresh   # Re-download cached ZIPs and render at 300 DPI
```

## 2. Interactive Multi-Panel Static Dashboard (`canpop-build-site`)

```bash
uv run canpop-build-site --phases 1-4                  # Build ./site/ (JSON + 250 DPI PNGs + Plotly.js UI)
uv run canpop-build-site --phases 1-4 --serve          # Build & preview locally at http://127.0.0.1:8000/
```

## 3. Free Hosting on GitHub Pages

1. Push this repository to GitHub (default branch `main`).
2. In your repository go to **Settings → Pages → Build and deployment → Source** and select **GitHub Actions**.

[deploy-pages.yml](.github/workflows/deploy-pages.yml) automatically downloads fresh Statistics Canada ZIPs, runs the full `pytest -v -W error` reconciliation suite, builds `./site/`, and deploys to GitHub Pages on every push to `main`, on manual dispatch, and on a monthly schedule.
