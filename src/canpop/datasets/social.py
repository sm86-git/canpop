"""Phase 4 StatCan loaders: Age structure (17100005), Fertility (13100418), CSI (35100026), Health (13100905)."""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from canpop.data import (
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

SGC_BRACKET_RE = re.compile(r"\s*\[\d+\]$")


def load_age_structure(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Load July 1 age shares (0–14, 15–64, 65+) and median age (17100005)."""
    zip_path = ensure_dataset("17100005", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "17100005",
        ("REF_DATE", "GEO", "Gender", "Age group", "SCALAR_FACTOR", "VALUE"),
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
    assert_scalar_units(sub, "Table 17-10-0005-01")
    sub["year"] = sub["year"].astype(int)
    assert_no_duplicates(sub, ["year", "GEO", "Age group"], "Table 17-10-0005-01")

    piv = sub.pivot(
        index=["year", "GEO"],
        columns="Age group",
        values="VALUE",
    ).reset_index()

    missing_age_cols = [c for c in needed_ages if c not in piv.columns]
    if missing_age_cols:
        raise ValueError(
            f"Table 17-10-0005-01 missing expected age group(s): {', '.join(missing_age_cols)}."
        )

    piv = piv.loc[
        piv["All ages"].notna()
        & (piv["All ages"] > 0)
        & piv[["0 to 14 years", "15 to 64 years", "65 years and older"]].notna().all(axis=1)
    ].copy()
    if piv.empty:
        raise ValueError(
            "Table 17-10-0005-01 returned no rows with complete age-band populations."
        )
    piv["share_0_14"] = piv["0 to 14 years"] / piv["All ages"] * 100.0
    piv["share_15_64"] = piv["15 to 64 years"] / piv["All ages"] * 100.0
    piv["share_65_plus"] = piv["65 years and older"] / piv["All ages"] * 100.0
    seniors = piv["65 years and older"]
    piv["support_ratio"] = piv["15 to 64 years"] / seniors.where(seniors > 0)
    share_sum = piv["share_0_14"] + piv["share_15_64"] + piv["share_65_plus"]
    if ((share_sum - 100.0).abs() > 0.1).any():
        bad_idx = (share_sum - 100.0).abs().idxmax()
        raise ValueError(
            f"Table 17-10-0005-01 age shares do not sum to 100% for "
            f"{piv.loc[bad_idx, 'GEO']} {piv.loc[bad_idx, 'year']} "
            f"(sum={share_sum.loc[bad_idx]:.3f}%)."
        )
    piv = piv.rename(columns={"GEO": "geo", "Median age": "median_age"})
    out = piv[
        ["year", "geo", "share_0_14", "share_15_64", "share_65_plus", "median_age", "support_ratio"]
    ].sort_values(["year", "geo"]).reset_index(drop=True)
    if require_all_provinces:
        assert_latest_provinces_present(out, "year", "geo", "Table 17-10-0005-01")
    return out


def load_fertility_rate(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Load annual Total Fertility Rate per female (13100418)."""
    zip_path = ensure_dataset("13100418", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "13100418",
        ("REF_DATE", "GEO", "Characteristics", "SCALAR_FACTOR", "VALUE"),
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
    assert_scalar_units(sub, "Table 13-10-0418-01")
    sub["year"] = sub["year"].astype(int)
    assert_no_duplicates(sub, ["year", "geo"], "Table 13-10-0418-01")
    out = sub[["year", "geo", "tfr"]].sort_values(["year", "geo"]).reset_index(drop=True)
    if require_all_provinces:
        assert_latest_provinces_present(out, "year", "geo", "Table 13-10-0418-01")
    return out


def load_crime_severity(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Load Overall and Violent Crime Severity Index (35100026) by province/territory & Canada."""
    zip_path = ensure_dataset("35100026", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "35100026",
        ("REF_DATE", "GEO", "Statistics", "UOM", "SCALAR_FACTOR", "VALUE"),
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
    assert_scalar_units(sub, "Table 35-10-0026-01")
    uoms = sub["UOM"].dropna().astype(str).unique().tolist()
    if uoms != ["Index"]:
        raise ValueError(f"Unexpected UOM in Table 35-10-0026-01: {uoms!r} (expected ['Index']).")
    sub["year"] = sub["year"].astype(int)
    assert_no_duplicates(sub, ["year", "geo", "Statistics"], "Table 35-10-0026-01")

    piv = sub.pivot(
        index=["year", "geo"],
        columns="Statistics",
        values="VALUE",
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
    out = piv[["year", "geo", "csi", "violent_csi"]].sort_values(["year", "geo"]).reset_index(drop=True)
    if require_all_provinces:
        latest_complete = out.dropna(subset=["csi", "violent_csi"])
        assert_latest_provinces_present(
            latest_complete, "year", "geo", "Table 35-10-0026-01"
        )
    return out


def load_health_access(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Load CCHS % with/without a regular healthcare provider & 95% CIs (13100905, 18+, both sexes)."""
    zip_path = ensure_dataset("13100905", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "13100905",
        (
            "REF_DATE",
            "GEO",
            "Age group",
            "Sex",
            "Indicators",
            "Characteristics",
            "UOM",
            "SCALAR_FACTOR",
            "VALUE",
        ),
    )
    wanted_chars = [
        "Percent",
        "Low 95% confidence interval, percent",
        "High 95% confidence interval, percent",
    ]
    sub = df.loc[
        (df["Age group"] == "Total, 18 years and over")
        & (df["Sex"] == "Both sexes")
        & (df["Indicators"] == "Has a regular healthcare provider")
        & (df["Characteristics"].isin(wanted_chars))
    ].copy()
    sub["geo"] = sub["GEO"].astype(str).replace(
        {"Canada (excluding territories)": "Canada"}
    )
    sub = sub.loc[sub["geo"].isin(VALID_GEOS)].copy()
    sub["year"] = pd.to_numeric(sub["REF_DATE"], errors="coerce")
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    sub = sub.dropna(subset=["year", "VALUE"])
    if sub.empty:
        raise ValueError("Table 13-10-0905-01 returned no regular-healthcare-provider rows.")
    assert_scalar_units(sub, "Table 13-10-0905-01")
    uoms = sub["UOM"].dropna().astype(str).unique().tolist()
    if uoms != ["Percent"]:
        raise ValueError(
            f"Unexpected UOM in Table 13-10-0905-01: {uoms!r} (expected ['Percent'])."
        )
    sub["year"] = sub["year"].astype(int)
    assert_no_duplicates(sub, ["year", "geo", "Characteristics"], "Table 13-10-0905-01")

    piv = sub.pivot(
        index=["year", "geo"],
        columns="Characteristics",
        values="VALUE",
    ).reset_index()
    if "Percent" not in piv.columns:
        raise ValueError("Table 13-10-0905-01 missing expected 'Percent' characteristic.")
    piv = piv.dropna(subset=["Percent"]).copy()
    if piv.empty:
        raise ValueError("Table 13-10-0905-01 returned no regular-healthcare-provider rows.")

    piv["with_provider_pct"] = piv["Percent"]
    piv["without_provider_pct"] = 100.0 - piv["with_provider_pct"]
    if "High 95% confidence interval, percent" in piv.columns:
        piv["without_ci_low"] = 100.0 - piv["High 95% confidence interval, percent"]
    else:
        piv["without_ci_low"] = float("nan")
    if "Low 95% confidence interval, percent" in piv.columns:
        piv["without_ci_high"] = 100.0 - piv["Low 95% confidence interval, percent"]
    else:
        piv["without_ci_high"] = float("nan")

    out = piv[
        [
            "year",
            "geo",
            "with_provider_pct",
            "without_provider_pct",
            "without_ci_low",
            "without_ci_high",
        ]
    ].sort_values(["year", "geo"]).reset_index(drop=True)
    if require_all_provinces:
        assert_latest_provinces_present(out, "year", "geo", "Table 13-10-0905-01")
    return out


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
                "s0_14": round_or_none(r["share_0_14"], 2),
                "s15_64": round_or_none(r["share_15_64"], 2),
                "s65": round_or_none(r["share_65_plus"], 2),
                "support_ratio": round_or_none(r["support_ratio"], 2),
                "med": round_or_none(r["median_age"], 1),
            }
            for _, r in grp.iterrows()
        }

    tfr_by_year: dict[str, dict[str, float | None]] = {}
    for yr, grp in tfr_df.groupby("year", sort=True):
        tfr_by_year[str(int(yr))] = {
            str(r["geo"]): round_or_none(r["tfr"], 2) for _, r in grp.iterrows()
        }

    csi_by_year: dict[str, dict[str, dict[str, float | None]]] = {}
    for yr, grp in csi_df.groupby("year", sort=True):
        csi_by_year[str(int(yr))] = {
            str(r["geo"]): {
                "csi": round_or_none(r["csi"], 1),
                "vcsi": round_or_none(r["violent_csi"], 1),
            }
            for _, r in grp.iterrows()
        }

    health_by_year: dict[str, dict[str, dict[str, float | None]]] = {}
    for yr, grp in health_df.groupby("year", sort=True):
        health_by_year[str(int(yr))] = {
            str(r["geo"]): {
                "with_p": round_or_none(r["with_provider_pct"], 1),
                "without_p": round_or_none(r["without_provider_pct"], 1),
                "ci_lo": round_or_none(r["without_ci_low"], 1),
                "ci_hi": round_or_none(r["without_ci_high"], 1),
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
            "note": "Overall and Violent Crime Severity Index (2006 Canada = 100; weights periodically updated).",
        },
        "health": {
            "table": "13-10-0905-01",
            "target_mode": "start_year",
            "max_lag_years": 2,
            "years": sorted(int(y) for y in health_by_year.keys()),
            "by_year": health_by_year,
            "note": "CCHS adults (18+) without a regular healthcare provider with 95% CIs; Canada benchmark excludes territories; 2020 reflects COVID collection changes.",
        },
    }
