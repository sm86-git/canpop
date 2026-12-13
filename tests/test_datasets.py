"""Schema, reconciliation, and strict JSON tests for Phase 2–4 StatCan dataset loaders."""

from __future__ import annotations

import json
from pathlib import Path

from canpop.data import PROVINCES, _build_demographic_balance_from_frames
from canpop.datasets.alignment import resolve_secondary_year
from canpop.datasets.economy import (
    _round_or_none as econ_round_or_none,
    export_economy_payload,
    load_cpi_yoy,
    load_housing_starts_by_period,
    load_median_after_tax_income,
    load_real_gdp_per_capita,
)
from canpop.datasets.migration import (
    export_migration_payload,
    load_npr_by_permit,
    load_origin_destination_all,
)
from canpop.datasets.social import (
    _round_or_none as social_round_or_none,
    export_social_payload,
    load_age_structure,
    load_crime_severity,
    load_fertility_rate,
    load_health_access,
)
from canpop.site.build import _load_core_frames

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_origin_destination_reconciles_to_table_08_across_all_55_periods() -> None:
    od = load_origin_destination_all(data_dir=DATA_DIR)
    periods = sorted(od["period"].unique().tolist())
    assert len(periods) >= 55

    comp_df, pop_df, _ = _load_core_frames(DATA_DIR, refresh=False)
    for period in periods:
        ds = _build_demographic_balance_from_frames(
            period=period,
            comp_df=comp_df,
            pop_df=pop_df,
            include_territories=True,
            include_gross_churn=False,
        )
        sub = od.loc[od["period"] == period]
        inflow = sub.groupby("destination")["migrants"].sum()
        outflow = sub.groupby("origin")["migrants"].sum()
        for _, row in ds.df.iterrows():
            g = str(row["geo"])
            od_net = int(inflow.get(g, 0) - outflow.get(g, 0))
            assert od_net == int(row["interprovincial"]), (
                f"17100022 mismatch for {period} {g}: {od_net} != {row['interprovincial']}"
            )


def test_npr_permit_types_and_migration_json_strict() -> None:
    npr = load_npr_by_permit(data_dir=DATA_DIR)
    assert "2026-07-01" in set(npr["ref_date"])
    assert set(PROVINCES).issubset(set(npr["geo"]))
    # Component categories sum to total within ±5 persons (StatCan rounding of small cells)
    ca = npr.loc[npr["geo"] == "Canada"]
    cat_sum = ca["work_only"] + ca["study_only"] + ca["work_and_study"] + ca["asylum"] + ca["other"]
    assert ((cat_sum - ca["total"]).abs() <= 5).all()

    payload = export_migration_payload(data_dir=DATA_DIR)
    raw = json.dumps(payload, allow_nan=False)
    assert len(raw) > 10_000


def test_economy_loaders_and_strict_json() -> None:
    housing = load_housing_starts_by_period(data_dir=DATA_DIR)
    h25 = housing.loc[housing["period"] == "2025/2026"]
    assert set(PROVINCES).issubset(set(h25["geo"]))
    assert (h25["housing_starts"] > 0).all()

    cpi = load_cpi_yoy(data_dir=DATA_DIR)
    assert 2025 in set(cpi["year"])
    assert set(PROVINCES).issubset(set(cpi.loc[cpi["year"] == 2025, "geo"]))

    gdp = load_real_gdp_per_capita(data_dir=DATA_DIR)
    g25 = gdp.loc[gdp["year"] == 2025]
    assert set(PROVINCES).issubset(set(g25["geo"]))
    # Sanity check real GDP per capita in CAD (e.g. $35K–$120K)
    assert (g25["real_gdp_pc"].between(25_000, 150_000)).all()

    inc, uom = load_median_after_tax_income(data_dir=DATA_DIR)
    assert "dollar" in uom.lower()
    latest_inc_yr = int(inc["year"].max())
    align = resolve_secondary_year("2025/2026", sorted(inc["year"].unique()), "start_year")
    assert align.status in {"aligned", "lagged"}
    assert align.matched_year == min(2025, latest_inc_yr)

    assert econ_round_or_none(float("inf")) is None
    assert econ_round_or_none(float("-inf")) is None
    assert econ_round_or_none(float("nan")) is None

    payload = export_economy_payload(data_dir=DATA_DIR)
    raw = json.dumps(payload, allow_nan=False)
    assert len(raw) > 5_000
    # CPI years start when provincial Shelter YoY exists (1980+); GDP starts when pc_yoy exists (1982+)
    assert min(payload["cpi"]["years"]) >= 1980
    assert min(payload["gdp"]["years"]) >= 1982


def test_social_loaders_and_strict_json() -> None:
    age = load_age_structure(data_dir=DATA_DIR)
    a25 = age.loc[age["year"] == 2025]
    assert set(PROVINCES).issubset(set(a25["geo"]))
    share_sum = a25["share_0_14"] + a25["share_15_64"] + a25["share_65_plus"]
    assert ((share_sum - 100.0).abs() < 0.1).all()

    tfr = load_fertility_rate(data_dir=DATA_DIR)
    assert 2025 in set(tfr["year"])
    assert (tfr["tfr"].between(0.5, 5.0)).all()

    csi = load_crime_severity(data_dir=DATA_DIR)
    c25 = csi.loc[csi["year"] == 2025]
    assert set(PROVINCES).issubset(set(c25["geo"]))
    assert (c25["csi"] > 0).all() and (c25["violent_csi"] > 0).all()

    health = load_health_access(data_dir=DATA_DIR)
    latest_health_yr = int(health["year"].max())
    align_h = resolve_secondary_year("2025/2026", sorted(health["year"].unique()), "start_year")
    assert align_h.status in {"aligned", "lagged"}
    assert align_h.matched_year == min(2025, latest_health_yr)
    h_latest = health.loc[health["year"] == latest_health_yr]
    assert set(PROVINCES).issubset(set(h_latest["geo"]))
    assert ((h_latest["with_provider_pct"] + h_latest["without_provider_pct"] - 100.0).abs() < 1e-9).all()
    # Territories not published in annual provincial CCHS table 13-10-0905
    assert "Yukon" not in set(h_latest["geo"])
    assert social_round_or_none(float("inf")) is None

    payload = export_social_payload(data_dir=DATA_DIR)
    raw = json.dumps(payload, allow_nan=False)
    assert len(raw) > 5_000
