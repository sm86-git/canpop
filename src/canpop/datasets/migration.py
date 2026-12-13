"""Phase 2 StatCan loaders: Origin–Destination matrix (17100022) & NPR permit types (17100121)."""

from __future__ import annotations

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

ALL_JURISDICTIONS = set(PROVINCES) | set(TERRITORIES) | {TERRITORY_COMBINED}

NPR_PERMIT_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("Work permit holders only", "work_only"),
    ("Study permit holders only", "study_only"),
    ("Work and study permit holders", "work_and_study"),
    ("Total, asylum claimants, protected persons and related groups", "asylum"),
    ("Other", "other"),
)


def load_origin_destination_all(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
) -> pd.DataFrame:
    """Load annual bilateral interprovincial flows (17100022) for all periods."""
    zip_path = ensure_dataset("17100022", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "17100022",
        ("REF_DATE", "GEO", "Geography, province of destination", "VALUE"),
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
    return out


def load_npr_by_permit(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
) -> pd.DataFrame:
    """Load quarterly NPR stocks by permit category (17100121) for Canada & jurisdictions."""
    zip_path = ensure_dataset("17100121", Path(data_dir), refresh=refresh)
    df = _read_statcan_csv(
        zip_path,
        "17100121",
        ("REF_DATE", "GEO", "Non-permanent resident types", "VALUE"),
    )
    df = df.copy()
    df["VALUE"] = pd.to_numeric(df["VALUE"], errors="coerce")

    valid_geos = ALL_JURISDICTIONS | {"Canada"}
    needed_types = {"Total, non-permanent residents"} | {
        src for src, _ in NPR_PERMIT_CATEGORIES
    }
    sub = df.loc[
        df["GEO"].isin(valid_geos) & df["Non-permanent resident types"].isin(needed_types)
    ]
    piv = sub.pivot_table(
        index=["REF_DATE", "GEO"],
        columns="Non-permanent resident types",
        values="VALUE",
        aggfunc="first",
    ).reset_index()

    records: list[dict[str, object]] = []
    for _, r in piv.iterrows():
        total_raw = r.get("Total, non-permanent residents")
        if pd.isna(total_raw):
            continue
        rec: dict[str, object] = {
            "ref_date": str(r["REF_DATE"]),
            "geo": str(r["GEO"]),
            "total": int(round(float(total_raw))),
        }
        for src_col, dst_key in NPR_PERMIT_CATEGORIES:
            v = r.get(src_col)
            rec[dst_key] = 0 if pd.isna(v) else int(round(float(v)))
        records.append(rec)

    if not records:
        raise ValueError(
            "Table 17-10-0121-01 returned no non-permanent resident permit rows."
        )

    result = pd.DataFrame(records).sort_values(["geo", "ref_date"]).reset_index(drop=True)
    return result


def export_migration_payload(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
) -> dict[str, object]:
    """Build compact static JSON payload for Tab 2 (Corridors & NPR permit types)."""
    od_df = load_origin_destination_all(data_dir=data_dir, refresh=refresh)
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

    # NPR permit stock series by geo (quarterly 2021-07-01 .. 2026-07-01)
    npr_dates = sorted(npr_df["ref_date"].unique().tolist())
    npr_by_geo: dict[str, dict[str, list[int | None]]] = {}
    for geo, grp in npr_df.groupby("geo", sort=True):
        g_idx = grp.set_index("ref_date")
        npr_by_geo[str(geo)] = {
            key: [
                int(g_idx.loc[d, key]) if d in g_idx.index else None
                for d in npr_dates
            ]
            for key in ("total", "work_only", "study_only", "work_and_study", "asylum", "other")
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
                {"key": "work_only", "label": "Work permit only"},
                {"key": "study_only", "label": "Study permit only"},
                {"key": "work_and_study", "label": "Work & study permits"},
                {"key": "asylum", "label": "Asylum & protected persons"},
                {"key": "other", "label": "Other NPRs"},
            ],
            "by_geo": npr_by_geo,
        },
        "sources": {
            "corridors": "Table 17-10-0022-01",
            "npr_permits": "Table 17-10-0121-01",
        },
    }
