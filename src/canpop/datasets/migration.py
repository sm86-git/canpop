"""Phase 2 StatCan loaders: Origin–Destination matrix (17100022) & NPR permit types (17100121)."""

from __future__ import annotations

from itertools import permutations
from pathlib import Path

import pandas as pd

from canpop.data import (
    DISPLAY_NAMES,
    PROVINCES,
    TERRITORIES,
    TERRITORY_COMBINED,
    _read_statcan_csv,
    ensure_dataset,
)
from canpop.datasets.common import (
    assert_latest_provinces_present,
    assert_no_duplicates,
    assert_scalar_units,
)

ALL_JURISDICTIONS = set(PROVINCES) | set(TERRITORIES) | {TERRITORY_COMBINED}

# Single source of truth: (StatCan CSV label, compact JSON key, UI display label)
NPR_PERMIT_CATEGORIES: tuple[tuple[str, str, str], ...] = (
    ("Work permit holders only", "work_only", "Work permit only"),
    ("Study permit holders only", "study_only", "Study permit only"),
    ("Work and study permit holders", "work_and_study", "Work & study permits"),
    (
        "Total, asylum claimants, protected persons and related groups",
        "asylum",
        "Asylum & protected persons",
    ),
    ("Other", "other", "Other NPRs"),
)
NPR_TOTAL_LABEL = "Total, non-permanent residents"


def load_origin_destination_all(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Load annual bilateral interprovincial flows (17100022) for all periods."""
    zip_path = ensure_dataset("17100022", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "17100022",
        ("REF_DATE", "GEO", "Geography, province of destination", "SCALAR_FACTOR", "VALUE"),
    )
    out = pd.DataFrame(
        {
            "period": df["REF_DATE"].astype(str),
            "origin": df["GEO"]
            .astype(str)
            .str.replace(", province of origin", "", regex=False),
            "destination": df["Geography, province of destination"]
            .astype(str)
            .str.replace(", province of destination", "", regex=False),
            "SCALAR_FACTOR": df["SCALAR_FACTOR"],
            "migrants": pd.to_numeric(df["VALUE"], errors="coerce"),
        }
    )
    out = out.dropna(subset=["migrants"]).copy()
    out["migrants"] = out["migrants"].round().astype("int64")
    out = out.loc[
        out["origin"].isin(ALL_JURISDICTIONS)
        & out["destination"].isin(ALL_JURISDICTIONS)
        & (out["origin"] != out["destination"])
    ].reset_index(drop=True)
    if out.empty:
        raise ValueError(
            "Table 17-10-0022-01 returned no bilateral interprovincial migration rows."
        )
    assert_scalar_units(out, "Table 17-10-0022-01")
    out = out.drop(columns=["SCALAR_FACTOR"])
    assert_no_duplicates(out, ["period", "origin", "destination"], "Table 17-10-0022-01")
    if require_all_provinces:
        assert_latest_provinces_present(out, "period", "origin", "Table 17-10-0022-01")
        assert_latest_provinces_present(out, "period", "destination", "Table 17-10-0022-01")
    return out


def load_npr_by_permit(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    require_all_provinces: bool = True,
) -> pd.DataFrame:
    """Load quarterly NPR stocks by permit category (17100121) for Canada & jurisdictions."""
    zip_path = ensure_dataset("17100121", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "17100121",
        ("REF_DATE", "GEO", "Non-permanent resident types", "SCALAR_FACTOR", "VALUE"),
    )
    df = df.copy()
    df["VALUE"] = pd.to_numeric(df["VALUE"], errors="coerce")

    valid_geos = ALL_JURISDICTIONS | {"Canada"}
    expected_src_cols = [NPR_TOTAL_LABEL] + [src for src, _, _ in NPR_PERMIT_CATEGORIES]
    sub = df.loc[
        df["GEO"].isin(valid_geos)
        & df["Non-permanent resident types"].isin(expected_src_cols)
    ]
    if sub.empty:
        raise ValueError(
            "Table 17-10-0121-01 returned no non-permanent resident permit rows."
        )
    assert_scalar_units(sub.dropna(subset=["VALUE"]), "Table 17-10-0121-01")
    assert_no_duplicates(
        sub, ["REF_DATE", "GEO", "Non-permanent resident types"], "Table 17-10-0121-01"
    )
    piv = sub.pivot(
        index=["REF_DATE", "GEO"],
        columns="Non-permanent resident types",
        values="VALUE",
    ).reset_index()

    missing_cols = [c for c in expected_src_cols if c not in piv.columns]
    if missing_cols:
        raise ValueError(
            "Table 17-10-0121-01 missing expected NPR permit category column(s): "
            f"{', '.join(missing_cols)}."
        )

    records: list[dict[str, object]] = []
    for _, r in piv.iterrows():
        total_raw = r[NPR_TOTAL_LABEL]
        if pd.isna(total_raw):
            continue
        total_val = int(round(float(total_raw)))
        rec: dict[str, object] = {
            "ref_date": str(r["REF_DATE"]),
            "geo": str(r["GEO"]),
            "total": total_val,
        }
        cat_vals: list[int] = []
        all_present = True
        for src_col, dst_key, _ in NPR_PERMIT_CATEGORIES:
            v = r[src_col]
            if pd.isna(v):
                rec[dst_key] = None
                all_present = False
            else:
                iv = int(round(float(v)))
                rec[dst_key] = iv
                cat_vals.append(iv)
        if all_present and abs(sum(cat_vals) - total_val) > 10:
            raise ValueError(
                f"Table 17-10-0121-01 permit categories do not sum to total for "
                f"{rec['geo']} {rec['ref_date']}: sum={sum(cat_vals)} vs total={total_val}."
            )
        records.append(rec)

    if not records:
        raise ValueError(
            "Table 17-10-0121-01 returned no non-permanent resident permit rows."
        )

    result = pd.DataFrame(records).sort_values(["geo", "ref_date"]).reset_index(drop=True)
    if require_all_provinces:
        cat_keys = [dst_key for _, dst_key, _ in NPR_PERMIT_CATEGORIES]
        complete_rows = result.dropna(subset=cat_keys)
        assert_latest_provinces_present(
            complete_rows, "ref_date", "geo", "Table 17-10-0121-01"
        )
    return result


def _validate_corridors(od: pd.DataFrame, churn: pd.DataFrame) -> None:
    """Check directed cells (including zeros) and both margins before compression."""
    sub = churn.loc[
        churn["GEO"].isin(ALL_JURISDICTIONS)
        & churn["Interprovincial migrants"].isin(["In-migrants", "Out-migrants"])
    ].copy()
    sub["VALUE"] = pd.to_numeric(sub["VALUE"], errors="coerce")
    if "SCALAR_FACTOR" in sub.columns:
        assert_scalar_units(sub.dropna(subset=["VALUE"]), "Table 17-10-0021-01")
    assert_no_duplicates(
        sub, ["REF_DATE", "GEO", "Interprovincial migrants"], "Table 17-10-0021-01"
    )
    reference = sub.pivot(
        index=["REF_DATE", "GEO"], columns="Interprovincial migrants", values="VALUE"
    )
    reference = reference.dropna(how="all")
    table = "Table 17-10-0022-01"
    missing_periods = set(reference.index.get_level_values(0)) ^ set(od["period"])
    if missing_periods:
        raise ValueError(f"{table} period mismatch with 17-10-0021-01: {sorted(missing_periods)}")
    for period, group in od.groupby("period"):
        expected = reference.loc[period]
        pairs = set(zip(group["origin"], group["destination"]))
        differences = set(permutations(expected.index, 2)) ^ pairs
        if differences:
            raise ValueError(f"{table} missing or unexpected corridor in {period}: {min(differences)}")
        for axis, field in (("destination", "In-migrants"), ("origin", "Out-migrants")):
            totals = group.groupby(axis)["migrants"].sum()
            for geo, value in expected[field].items():
                if pd.isna(value) or int(totals[geo]) != int(round(float(value))):
                    raise ValueError(
                        f"{table} {field} mismatch for {geo} in {period}: "
                        f"{totals[geo]} vs {value} in 17-10-0021-01"
                    )


def export_migration_payload(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    *,
    churn_df: pd.DataFrame | None = None,
) -> dict[str, object]:
    """Build compact static JSON payload for Tab 2 (Corridors & NPR permit types)."""
    od_df = load_origin_destination_all(data_dir=data_dir, refresh=refresh)
    if churn_df is None:
        churn_df = _read_statcan_csv(
            ensure_dataset("17100021", Path(data_dir), refresh=refresh),
            "17100021",
            ("REF_DATE", "GEO", "Interprovincial migrants", "SCALAR_FACTOR", "VALUE"),
        )
    _validate_corridors(od_df, churn_df)
    npr_df = load_npr_by_permit(data_dir=data_dir, refresh=refresh)

    # Compact per-period bilateral flows: {period: [[orig_idx, dest_idx, count], ...]}
    periods = sorted(od_df["period"].unique().tolist())
    geo_order = list(PROVINCES) + list(TERRITORIES) + [TERRITORY_COMBINED]
    geo_to_idx = {g: i for i, g in enumerate(geo_order)}

    flows_by_period: dict[str, list[list[int]]] = {}
    for period, grp in od_df.groupby("period", sort=True):
        rows: list[list[int]] = []
        for _, r in grp.iterrows():
            m = int(r["migrants"])
            if m == 0:
                continue
            rows.append([geo_to_idx[str(r["origin"])], geo_to_idx[str(r["destination"])], m])
        flows_by_period[str(period)] = rows

    # NPR permit stock series by geo (quarterly 2021-07-01 .. latest)
    npr_dates = sorted(npr_df["ref_date"].unique().tolist())
    series_keys = ("total",) + tuple(dst_key for _, dst_key, _ in NPR_PERMIT_CATEGORIES)
    npr_by_geo: dict[str, dict[str, list[int | None]]] = {}
    for geo, grp in npr_df.groupby("geo", sort=True):
        g_idx = grp.set_index("ref_date")
        npr_by_geo[str(geo)] = {
            key: [
                int(round(float(g_idx.loc[d, key])))
                if d in g_idx.index and pd.notna(g_idx.loc[d, key])
                else None
                for d in npr_dates
            ]
            for key in series_keys
        }

    return {
        "schema_version": 1,
        "geos": geo_order,
        "labels": {g: DISPLAY_NAMES.get(g, g) for g in geo_order},
        "periods": periods,
        "flows": flows_by_period,
        "npr_permits": {
            "dates": npr_dates,
            "categories": [
                {"key": dst_key, "label": ui_label}
                for _, dst_key, ui_label in NPR_PERMIT_CATEGORIES
            ],
            "by_geo": npr_by_geo,
        },
        "sources": {
            "corridors": "Table 17-10-0022-01",
            "npr_permits": "Table 17-10-0121-01",
        },
    }
