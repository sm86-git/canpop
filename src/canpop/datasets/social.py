"""Phase 4 StatCan loaders: Age structure (17100005), Fertility (13100418), CSI (35100026), Health (13100905)."""

from __future__ import annotations

import math
import re
from pathlib import Path

import pandas as pd

from canpop.data import (
    PROVINCES,
    TERRITORIES,
    TERRITORY_COMBINED,
    _read_statcan_csv,
    ensure_dataset,
)

VALID_GEOS = set(PROVINCES) | set(TERRITORIES) | {TERRITORY_COMBINED, "Canada"}
SGC_BRACKET_RE = re.compile(r"\s*\[\d+\]$")


def _round_or_none(val: object, digits: int = 2) -> float | None:
    if val is None or pd.isna(val):
        return None
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def load_age_structure(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
) -> pd.DataFrame:
    """Load July 1 age shares (0–14, 15–64, 65+) and median age (17100005)."""
    zip_path = ensure_dataset("17100005", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "17100005",
        ("REF_DATE", "GEO", "Gender", "Age group", "VALUE"),
    )
    needed_ages = [
        "All ages",
        "0 to 14 years",
        "15 to 64 years",
        "65 years and older",
        "Median age",
    ]
    sub = df.loc[
        (df["Gender"] == "Total - gender")
        & (df["Age group"].isin(needed_ages))
        & (df["GEO"].isin(VALID_GEOS))
    ].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "VALUE"])
    if sub.empty:
        raise ValueError("Table 17-10-0005-01 returned no matching age-structure rows.")
    sub["year"] = sub["year"].astype(int)

    piv = sub.pivot_table(
        index=["year", "GEO"],
        columns="Age group",
        values="VALUE",
        aggfunc="first",
    ).reset_index()

    missing_age_cols = [c for c in needed_ages if c not in piv.columns]
    if missing_age_cols:
        raise ValueError(
            f"Table 17-10-0005-01 missing expected age group(s): {', '.join(missing_age_cols)}."
        )

    piv = piv.loc[piv["All ages"].notna() & (piv["All ages"] > 0)].copy()
    piv["share_0_14"] = piv["0 to 14 years"] / piv["All ages"] * 100.0
    piv["share_15_64"] = piv["15 to 64 years"] / piv["All ages"] * 100.0
    piv["share_65_plus"] = piv["65 years and older"] / piv["All ages"] * 100.0
    piv = piv.rename(columns={"GEO": "geo", "Median age": "median_age"})
    return piv[
        ["year", "geo", "share_0_14", "share_15_64", "share_65_plus", "median_age"]
    ].sort_values(["year", "geo"]).reset_index(drop=True)


def load_fertility_rate(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
) -> pd.DataFrame:
    """Load annual Total Fertility Rate per female (13100418)."""
    zip_path = ensure_dataset("13100418", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "13100418",
        ("REF_DATE", "GEO", "Characteristics", "VALUE"),
    )
    sub = df.loc[df["Characteristics"] == "Total fertility rate per female"].copy()
    sub["geo"] = (
        sub["GEO"]
        .astype(str)
        .str.replace(", place of residence of mother", "", regex=False)
    )
    sub = sub.loc[sub["geo"].isin(VALID_GEOS)].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["tfr"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "tfr"])
    if sub.empty:
        raise ValueError("Table 13-10-0418-01 returned no Total Fertility Rate rows.")
    sub["year"] = sub["year"].astype(int)
    return sub[["year", "geo", "tfr"]].sort_values(["year", "geo"]).reset_index(drop=True)


def load_crime_severity(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
) -> pd.DataFrame:
    """Load Overall and Violent Crime Severity Index (35100026) by province/territory & Canada."""
    zip_path = ensure_dataset("35100026", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "35100026",
        ("REF_DATE", "GEO", "Statistics", "VALUE"),
    )
    needed_stats = ["Crime severity index", "Violent crime severity index"]
    sub = df.loc[df["Statistics"].isin(needed_stats)].copy()
    # Keep only Canada and provincial/territorial rows (2-digit SGC code in brackets)
    geo_raw = sub["GEO"].astype(str)
    is_prov_or_ca = (geo_raw == "Canada") | geo_raw.str.contains(r"\[\d{2}\]$", regex=True)
    sub = sub.loc[is_prov_or_ca].copy()
    sub["geo"] = sub["GEO"].astype(str).str.replace(SGC_BRACKET_RE, "", regex=True)
    sub = sub.loc[sub["geo"].isin(VALID_GEOS)].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "VALUE"])
    if sub.empty:
        raise ValueError("Table 35-10-0026-01 returned no Crime Severity Index rows.")
    sub["year"] = sub["year"].astype(int)

    piv = sub.pivot_table(
        index=["year", "geo"],
        columns="Statistics",
        values="VALUE",
        aggfunc="first",
    ).reset_index()
    for stat_col in needed_stats:
        if stat_col not in piv.columns:
            raise ValueError(
                f"Table 35-10-0026-01 missing expected statistic: {stat_col!r}."
            )
    piv = piv.rename(
        columns={
            "Crime severity index": "csi",
            "Violent crime severity index": "violent_csi",
        }
    )
    return piv[["year", "geo", "csi", "violent_csi"]].sort_values(["year", "geo"]).reset_index(drop=True)


def load_health_access(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
) -> pd.DataFrame:
    """Load CCHS % with and without a regular healthcare provider (13100905, 18+, both sexes)."""
    zip_path = ensure_dataset("13100905", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "13100905",
        ("REF_DATE", "GEO", "Age group", "Sex", "Indicators", "Characteristics", "VALUE"),
    )
    sub = df.loc[
        (df["Age group"] == "Total, 18 years and over")
        & (df["Sex"] == "Both sexes")
        & (df["Indicators"] == "Has a regular healthcare provider")
        & (df["Characteristics"] == "Percent")
    ].copy()
    sub["geo"] = sub["GEO"].astype(str).replace(
        {"Canada (excluding territories)": "Canada"}
    )
    sub = sub.loc[sub["geo"].isin(VALID_GEOS)].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["with_provider_pct"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "with_provider_pct"])
    if sub.empty:
        raise ValueError("Table 13-10-0905-01 returned no regular-healthcare-provider rows.")
    sub["year"] = sub["year"].astype(int)
    sub["without_provider_pct"] = 100.0 - sub["with_provider_pct"]
    return sub[["year", "geo", "with_provider_pct", "without_provider_pct"]].sort_values(
        ["year", "geo"]
    ).reset_index(drop=True)


def export_social_payload(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    min_year: int = 1971,
) -> dict[str, object]:
    """Build compact static JSON payload for Tab 4 (Age, Fertility, Crime Severity, Health Access)."""
    age_df = load_age_structure(data_dir=data_dir, refresh=refresh)
    tfr_df = load_fertility_rate(data_dir=data_dir, refresh=refresh)
    csi_df = load_crime_severity(data_dir=data_dir, refresh=refresh)
    health_df = load_health_access(data_dir=data_dir, refresh=refresh)

    age_df = age_df.loc[age_df["year"] >= min_year]
    tfr_df = tfr_df.loc[tfr_df["year"] >= min_year]
    csi_df = csi_df.loc[csi_df["year"] >= min_year]
    health_df = health_df.loc[health_df["year"] >= min_year]

    age_by_year: dict[str, dict[str, dict[str, float | None]]] = {}
    for yr, grp in age_df.groupby("year", sort=True):
        age_by_year[str(int(yr))] = {
            str(r["geo"]): {
                "s0_14": _round_or_none(r["share_0_14"], 2),
                "s15_64": _round_or_none(r["share_15_64"], 2),
                "s65": _round_or_none(r["share_65_plus"], 2),
                "med": _round_or_none(r["median_age"], 1),
            }
            for _, r in grp.iterrows()
        }

    tfr_by_year: dict[str, dict[str, float | None]] = {}
    for yr, grp in tfr_df.groupby("year", sort=True):
        tfr_by_year[str(int(yr))] = {
            str(r["geo"]): _round_or_none(r["tfr"], 2) for _, r in grp.iterrows()
        }

    csi_by_year: dict[str, dict[str, dict[str, float | None]]] = {}
    for yr, grp in csi_df.groupby("year", sort=True):
        csi_by_year[str(int(yr))] = {
            str(r["geo"]): {
                "csi": _round_or_none(r["csi"], 1),
                "vcsi": _round_or_none(r["violent_csi"], 1),
            }
            for _, r in grp.iterrows()
        }

    health_by_year: dict[str, dict[str, dict[str, float | None]]] = {}
    for yr, grp in health_df.groupby("year", sort=True):
        health_by_year[str(int(yr))] = {
            str(r["geo"]): {
                "with_p": _round_or_none(r["with_provider_pct"], 1),
                "without_p": _round_or_none(r["without_provider_pct"], 1),
            }
            for _, r in grp.iterrows()
        }

    return {
        "schema_version": 1,
        "age": {
            "table": "17-10-0005-01",
            "target_mode": "start_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in age_by_year.keys()),
            "by_year": age_by_year,
            "note": "July 1 population age shares (0–14, 15–64, 65+) and median age.",
        },
        "fertility": {
            "table": "13-10-0418-01",
            "target_mode": "start_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in tfr_by_year.keys()),
            "by_year": tfr_by_year,
            "note": "Total fertility rate (births per female); replacement level = 2.1.",
        },
        "crime": {
            "table": "35-10-0026-01",
            "target_mode": "start_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in csi_by_year.keys()),
            "by_year": csi_by_year,
            "note": "Overall and Violent Crime Severity Index (2006 Canada = 100).",
        },
        "health": {
            "table": "13-10-0905-01",
            "target_mode": "start_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in health_by_year.keys()),
            "by_year": health_by_year,
            "note": "CCHS adults (18+) without a regular healthcare provider; territories excluded from annual CCHS provincial table.",
        },
    }
