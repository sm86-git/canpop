"""Phase 3 StatCan loaders: Housing starts (34100135), CPI (18100005), GDP (36100222), Income (11100190)."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from canpop.data import (
    PROVINCES,
    _read_statcan_csv,
    ensure_dataset,
)
from canpop.datasets.common import (
    VALID_GEOS,
    assert_latest_provinces_present,
    assert_no_duplicates,
    assert_scalar_units,
    round_or_none,
)

JULY_DATE_RE = re.compile(r"^\d{4}-07(?:-01)?$")


def _housing_quarters(data_dir, refresh):
    zip_path = ensure_dataset("34100135", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "34100135",
        (
            "REF_DATE",
            "GEO",
            "Housing estimates",
            "Type of unit",
            "Seasonal adjustment",
            "SCALAR_FACTOR",
            "VALUE",
        ),
    )
    sub = df.loc[
        (df["Housing estimates"] == "Housing starts")
        & (df["Type of unit"] == "Total units")
        & (df["Seasonal adjustment"] == "Unadjusted")
        & (df["GEO"].isin(VALID_GEOS))
    ].copy()
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["VALUE"])
    if sub.empty:
        raise ValueError(
            "Table 34-10-0135-01 returned no unadjusted total housing starts rows."
        )

    # Validate scalar factor strictly
    scale_map = {"thousands": 1000.0, "units": 1.0}
    scale = sub["SCALAR_FACTOR"].astype(str).str.lower().map(scale_map)
    if scale.isna().any():
        bad = sub.loc[scale.isna(), "SCALAR_FACTOR"].unique().tolist()
        raise ValueError(f"Unexpected SCALAR_FACTOR in 34100135: {bad}")
    sub["units"] = (sub["VALUE"] * scale).round().astype("int64")

    # Map quarterly YYYY-MM to demographic period Y0/Y1 (Jul 1 Y0 -> Jun 30 Y1)
    # Q3 (Y0-07), Q4 (Y0-10) -> Y0/(Y0+1); Q1 (Y1-01), Q2 (Y1-04) -> (Y1-1)/Y1
    dates = sub["REF_DATE"].astype(str)
    invalid = ~dates.str.fullmatch(r"[0-9]{4}-(?:01|04|07|10)(?:-01)?")
    if invalid.any():
        raise ValueError(f"Invalid quarter start in Table 34-10-0135-01: {dates[invalid].iloc[0]}")
    parts = dates.str.split("-", expand=True)
    sub["year"] = parts[0].astype(int)
    sub["month"] = parts[1].astype(int)
    assert_no_duplicates(sub, ["year", "month", "GEO"], "Table 34-10-0135-01")
    return sub


def load_housing_starts_by_period(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Sum quarterly unadjusted housing starts (34100135) onto exact July–June periods (Q3+Q4+Q1+Q2)."""
    sub = _housing_quarters(data_dir, refresh)
    sub["period_start"] = sub["year"].where(sub["month"] >= 7, sub["year"] - 1)
    sub["period"] = (
        sub["period_start"].astype(str) + "/" + (sub["period_start"] + 1).astype(str)
    )

    agg = (
        sub.groupby(["period", "GEO"], as_index=False)
        .agg(housing_starts=("units", "sum"), quarters=("month", "nunique"))
    )
    # Keep only complete 4-quarter July–June years
    agg = agg.loc[agg["quarters"] == 4, ["period", "GEO", "housing_starts"]].rename(
        columns={"GEO": "geo"}
    )
    if agg.empty:
        raise ValueError(
            "Table 34-10-0135-01 returned no complete 4-quarter July–June housing periods."
        )
    # Verify Canada total equals sum of the 10 provinces for all modern periods (>= 1971/1972)
    modern = agg.loc[agg["period"] >= "1971/1972"]
    prov_counts = (
        modern.loc[modern["geo"].isin(PROVINCES)].groupby("period")["geo"].nunique()
    )
    prov_sums = (
        modern.loc[modern["geo"].isin(PROVINCES)]
        .groupby("period")["housing_starts"]
        .sum()
    )
    ca_series = modern.loc[modern["geo"] == "Canada"].set_index("period")["housing_starts"]
    for period, ca_val in ca_series.items():
        if prov_counts.get(period, 0) == len(PROVINCES):
            p_sum = int(prov_sums.loc[period])
            if int(ca_val) != p_sum:
                raise ValueError(
                    f"Table 34-10-0135-01 Canada housing starts ({int(ca_val)}) "
                    f"!= sum of 10 provinces ({p_sum}) in {period}."
                )
    if require_all_provinces:
        assert_latest_provinces_present(agg, "period", "geo", "Table 34-10-0135-01")
    return agg.sort_values(["period", "geo"]).reset_index(drop=True)


def load_cpi_yoy(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Load annual All-items and Shelter CPI YoY % change (18100005) by province & Canada."""
    zip_path = ensure_dataset("18100005", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "18100005",
        ("REF_DATE", "GEO", "Products and product groups", "UOM", "SCALAR_FACTOR", "VALUE"),
    )
    sub = df.loc[
        df["GEO"].isin(VALID_GEOS)
        & df["Products and product groups"].isin(["All-items", "Shelter"])
    ].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "VALUE"])
    if sub.empty:
        raise ValueError(
            "Table 18-10-0005-01 returned no All-items or Shelter CPI rows."
        )
    uoms = sub["UOM"].dropna().astype(str).unique().tolist()
    if len(uoms) != 1:
        raise ValueError(
            f"Mixed or missing UOM base years in Table 18-10-0005-01 CPI series: {uoms!r}."
        )
    scalars = sub["SCALAR_FACTOR"].dropna().astype(str).str.lower().unique().tolist()
    if scalars != ["units"]:
        raise ValueError(
            f"Unexpected SCALAR_FACTOR in Table 18-10-0005-01: {scalars!r} (expected ['units'])."
        )
    sub["year"] = sub["year"].astype(int)
    assert_no_duplicates(
        sub, ["GEO", "year", "Products and product groups"], "Table 18-10-0005-01"
    )

    piv = (
        sub.pivot(
            index=["GEO", "year"],
            columns="Products and product groups",
            values="VALUE",
        )
        .sort_index()
        .reset_index()
    )
    missing_cols = [c for c in ("All-items", "Shelter") if c not in piv.columns]
    if missing_cols:
        raise ValueError(
            f"Table 18-10-0005-01 missing expected CPI group(s): {', '.join(missing_cols)}."
        )

    year_gap = piv.groupby("GEO")["year"].diff()
    piv["all_items_yoy"] = (
        piv.groupby("GEO")["All-items"].pct_change(fill_method=None) * 100.0
    ).where(year_gap == 1)
    piv["shelter_yoy"] = (
        piv.groupby("GEO")["Shelter"].pct_change(fill_method=None) * 100.0
    ).where(year_gap == 1)
    piv = piv.rename(columns={"GEO": "geo"})
    out = piv[["year", "geo", "all_items_yoy", "shelter_yoy"]].dropna(
        subset=["all_items_yoy", "shelter_yoy"], how="all"
    ).reset_index(drop=True)
    if out.empty:
        raise ValueError("Table 18-10-0005-01 produced no consecutive YoY CPI rows.")
    if require_all_provinces:
        latest_complete = out.dropna(subset=["all_items_yoy", "shelter_yoy"])
        assert_latest_provinces_present(
            latest_complete, "year", "geo", "Table 18-10-0005-01"
        )
    return out


def load_real_gdp_per_capita(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    refresh_pop: bool | None = None,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Compute Chained (2017) real GDP per capita & YoY growth (36100222 / 17100009)."""
    zip_gdp = ensure_dataset("36100222", Path(data_dir), refresh=refresh)
    gdp_df = _read_statcan_csv(
        zip_gdp,
        "36100222",
        ("REF_DATE", "GEO", "Prices", "Estimates", "SCALAR_FACTOR", "VALUE"),
    )
    sub = gdp_df.loc[
        (gdp_df["Prices"] == "Chained (2017) dollars")
        & (gdp_df["Estimates"] == "Gross domestic product at market prices")
        & (gdp_df["GEO"].isin(VALID_GEOS))
    ].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "VALUE"])
    if sub.empty:
        raise ValueError(
            "Table 36-10-0222-01 returned no Chained (2017) dollars GDP rows."
        )
    sub["year"] = sub["year"].astype(int)
    assert_no_duplicates(sub, ["year", "GEO"], "Table 36-10-0222-01")

    mult = sub["SCALAR_FACTOR"].astype(str).str.lower().map(
        {"millions": 1_000_000.0, "thousands": 1_000.0, "units": 1.0}
    )
    if mult.isna().any():
        bad = sub.loc[mult.isna(), "SCALAR_FACTOR"].unique().tolist()
        raise ValueError(f"Unexpected SCALAR_FACTOR in 36100222: {bad}")
    sub["gdp_dollars"] = sub["VALUE"] * mult

    # Join with July 1 population from 17100009 (exact YYYY-07 or YYYY-07-01 match)
    should_refresh_pop = refresh if refresh_pop is None else refresh_pop
    zip_pop = ensure_dataset("17100009", Path(data_dir), refresh=should_refresh_pop)
    pop_df = _read_statcan_csv(
        zip_pop, "17100009", ("REF_DATE", "GEO", "SCALAR_FACTOR", "VALUE")
    )
    pop_jul = pop_df.loc[
        pop_df["REF_DATE"].astype(str).str.match(JULY_DATE_RE)
        & pop_df["GEO"].isin(VALID_GEOS)
    ].copy()
    pop_jul["year"] = pop_jul["REF_DATE"].astype(str).str.slice(0, 4).astype(int)
    pop_jul["pop"] = pd.to_numeric(pop_jul["VALUE"], errors="coerce")
    pop_jul = pop_jul.dropna(subset=["pop"])
    assert_scalar_units(pop_jul, "Table 17-10-0009-01")
    if pop_jul.duplicated(subset=["year", "GEO"]).any():
        raise ValueError(
            "Duplicate July (year, GEO) rows detected in Table 17-10-0009-01."
        )

    merged = sub[["year", "GEO", "gdp_dollars"]].merge(
        pop_jul[["year", "GEO", "pop"]], on=["year", "GEO"], how="inner"
    )
    merged = merged.loc[merged["pop"] > 0].sort_values(["GEO", "year"]).copy()
    merged["real_gdp_pc"] = merged["gdp_dollars"] / merged["pop"]
    year_gap = merged.groupby("GEO")["year"].diff()
    merged["real_gdp_pc_yoy"] = (
        merged.groupby("GEO")["real_gdp_pc"].pct_change(fill_method=None) * 100.0
    ).where(year_gap == 1)
    merged["real_gdp_yoy"] = (
        merged.groupby("GEO")["gdp_dollars"].pct_change(fill_method=None) * 100.0
    ).where(year_gap == 1)
    out = merged.rename(columns={"GEO": "geo"})[
        ["year", "geo", "real_gdp_pc", "real_gdp_pc_yoy", "real_gdp_yoy"]
    ].reset_index(drop=True)
    if require_all_provinces:
        latest_complete = out.dropna(subset=["real_gdp_pc_yoy", "real_gdp_yoy"])
        assert_latest_provinces_present(
            latest_complete, "year", "geo", "Table 36-10-0222-01"
        )
    return out


def load_median_after_tax_income(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> tuple[pd.DataFrame, str]:
    """Load median after-tax income for economic families & unattached individuals (11100190)."""
    zip_path = ensure_dataset("11100190", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "11100190",
        (
            "REF_DATE",
            "GEO",
            "Income concept",
            "Economic family type",
            "UOM",
            "SCALAR_FACTOR",
            "VALUE",
        ),
    )
    sub = df.loc[
        (df["Income concept"] == "Median after-tax income")
        & (
            df["Economic family type"]
            == "Economic families and persons not in an economic family"
        )
        & (df["GEO"].isin(VALID_GEOS))
    ].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "VALUE"])
    if sub.empty:
        raise ValueError("Table 11-10-0190-01 returned no median after-tax income rows.")
    sub["year"] = sub["year"].astype(int)
    assert_no_duplicates(sub, ["year", "GEO"], "Table 11-10-0190-01")
    mult = sub["SCALAR_FACTOR"].astype(str).str.lower().map(
        {"units": 1.0, "thousands": 1_000.0}
    )
    if mult.isna().any():
        bad = sub.loc[mult.isna(), "SCALAR_FACTOR"].unique().tolist()
        raise ValueError(f"Unexpected SCALAR_FACTOR in 11100190: {bad}")
    sub["median_income"] = sub["VALUE"] * mult
    uoms = sub["UOM"].dropna().astype(str).unique().tolist()
    if len(uoms) > 1:
        raise ValueError(f"Mixed UOM values in 11100190 median after-tax income: {uoms}")
    uom = uoms[0] if uoms else "constant dollars"
    out = sub.rename(columns={"GEO": "geo"})[
        ["year", "geo", "median_income"]
    ].sort_values(["year", "geo"]).reset_index(drop=True)
    if require_all_provinces:
        assert_latest_provinces_present(out, "year", "geo", "Table 11-10-0190-01")
    return out, uom


def export_economy_payload(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    min_year: int = 1971,
    refresh_pop: bool | None = None,
) -> dict[str, object]:
    """Build compact static JSON payload for Tab 3 (Housing, CPI, Real GDP/capita, Income)."""
    housing_df = load_housing_starts_by_period(data_dir=data_dir, refresh=refresh)
    cpi_df = load_cpi_yoy(data_dir=data_dir, refresh=refresh)
    gdp_df = load_real_gdp_per_capita(
        data_dir=data_dir, refresh=refresh, refresh_pop=refresh_pop
    )
    income_df, income_uom = load_median_after_tax_income(
        data_dir=data_dir, refresh=refresh
    )

    housing_df = housing_df.loc[
        housing_df["period"].str.slice(0, 4).astype(int) >= min_year
    ]
    cpi_df = cpi_df.loc[cpi_df["year"] >= min_year]
    gdp_df = gdp_df.loc[gdp_df["year"] >= min_year]
    income_df = income_df.loc[income_df["year"] >= min_year]

    housing_by_period: dict[str, dict[str, int]] = {}
    for period, grp in housing_df.groupby("period", sort=True):
        housing_by_period[str(period)] = {
            str(r["geo"]): int(r["housing_starts"]) for _, r in grp.iterrows()
        }

    province_set = set(PROVINCES)
    cpi_by_year: dict[str, dict[str, dict[str, float | None]]] = {}
    for yr, grp in cpi_df.groupby("year", sort=True):
        # Include only years that have at least one provincial Shelter CPI YoY value
        has_prov_shelter = grp.loc[
            grp["geo"].isin(province_set), "shelter_yoy"
        ].notna().any()
        if not has_prov_shelter:
            continue
        cpi_by_year[str(int(yr))] = {
            str(r["geo"]): {
                "all": round_or_none(r["all_items_yoy"], 2),
                "shelter": round_or_none(r["shelter_yoy"], 2),
            }
            for _, r in grp.iterrows()
        }

    gdp_by_year: dict[str, dict[str, dict[str, float | None]]] = {}
    for yr, grp in gdp_df.groupby("year", sort=True):
        # Include only years that have non-null YoY real GDP per capita growth
        if not grp["real_gdp_pc_yoy"].notna().any():
            continue
        gdp_by_year[str(int(yr))] = {
            str(r["geo"]): {
                "pc": round_or_none(r["real_gdp_pc"], 0),
                "pc_yoy": round_or_none(r["real_gdp_pc_yoy"], 2),
                "gdp_yoy": round_or_none(r["real_gdp_yoy"], 2),
            }
            for _, r in grp.iterrows()
        }

    income_by_year: dict[str, dict[str, int]] = {}
    for yr, grp in income_df.groupby("year", sort=True):
        income_by_year[str(int(yr))] = {
            str(r["geo"]): int(round(float(r["median_income"])))
            for _, r in grp.iterrows()
        }

    return {
        "schema_version": 1,
        "housing_starts": {
            "table": "34-10-0135-01",
            "mode": "exact_period",
            "periods": sorted(housing_by_period.keys()),
            "by_period": housing_by_period,
            "note": "Exact 4-quarter sum (Q3 + Q4 + Q1 + Q2, July–June); provinces only. ΔPop ÷ 2.4 is an illustrative constant benchmark.",
        },
        "cpi": {
            "table": "18-10-0005-01",
            "target_mode": "start_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in cpi_by_year.keys()),
            "by_year": cpi_by_year,
            "note": "Annual YoY % change in All-items and Shelter CPI (includes mortgage interest cost); provinces only.",
        },
        "gdp": {
            "table": "36-10-0222-01",
            "target_mode": "end_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in gdp_by_year.keys()),
            "by_year": gdp_by_year,
            "note": "Real GDP at market prices (Chained 2017 $) ÷ July 1 pop (17-10-0009-01). Paired on period end year so YoY matches the July-to-July denominator; chained levels are not strictly comparable across provinces.",
        },
        "income": {
            "table": "11-10-0190-01",
            "uom": income_uom,
            "target_mode": "start_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in income_by_year.keys()),
            "by_year": income_by_year,
            "note": f"Median after-tax income ({income_uom}), economic families & unattached individuals.",
        },
    }
