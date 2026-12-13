"""Schema, reconciliation, and strict JSON tests for Phase 2–4 StatCan dataset loaders."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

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


def test_phase2_to_4_loader_validation_and_year_gap_guards(tmp_path: Path) -> None:
    def _zip_csv(table_id: str, csv_body: str) -> None:
        with zipfile.ZipFile(tmp_path / f"{table_id}-eng.zip", "w") as zf:
            zf.writestr(f"{table_id}.csv", csv_body)

    # Year-gap CPI: 2020 -> 2022 must NOT compute a fake YoY % across a 2-year gap
    _zip_csv(
        "18100005",
        "REF_DATE,GEO,Products and product groups,VALUE\n"
        "2020,Alberta,All-items,100.0\n"
        "2020,Alberta,Shelter,100.0\n"
        "2022,Alberta,All-items,120.0\n"
        "2022,Alberta,Shelter,130.0\n"
        "2023,Alberta,All-items,126.0\n"
        "2023,Alberta,Shelter,143.0\n",
    )
    cpi_gap = load_cpi_yoy(data_dir=tmp_path)
    assert 2022 not in set(cpi_gap["year"])
    assert list(cpi_gap["year"]) == [2023]
    assert abs(float(cpi_gap["all_items_yoy"].iloc[0]) - 5.0) < 1e-9
    assert abs(float(cpi_gap["shelter_yoy"].iloc[0]) - 10.0) < 1e-9

    # Unexpected SCALAR_FACTOR in Housing Starts raises ValueError
    _zip_csv(
        "34100135",
        "REF_DATE,GEO,Housing estimates,Type of unit,Seasonal adjustment,SCALAR_FACTOR,VALUE\n"
        "2025-07,Alberta,Housing starts,Total units,Unadjusted,millions,10\n",
    )
    with pytest.raises(ValueError, match="Unexpected SCALAR_FACTOR"):
        load_housing_starts_by_period(data_dir=tmp_path)

    # Mixed UOM in Median After-Tax Income raises ValueError
    _zip_csv(
        "11100190",
        "REF_DATE,GEO,Income concept,Economic family type,UOM,SCALAR_FACTOR,VALUE\n"
        "2023,Alberta,Median after-tax income,Economic families and persons not in an economic family,2023 constant dollars,units,80000\n"
        "2024,Alberta,Median after-tax income,Economic families and persons not in an economic family,2024 constant dollars,units,85000\n",
    )
    with pytest.raises(ValueError, match="Mixed UOM"):
        load_median_after_tax_income(data_dir=tmp_path)

    # Duplicate July (year, GEO) rows in 17100009 raise ValueError in GDP per capita loader
    _zip_csv(
        "36100222",
        "REF_DATE,GEO,Prices,Estimates,SCALAR_FACTOR,VALUE\n"
        "2024,Alberta,Chained (2017) dollars,Gross domestic product at market prices,millions,370000\n",
    )
    _zip_csv(
        "17100009",
        "REF_DATE,GEO,VALUE\n"
        "2024-07-01,Alberta,4900000\n"
        "2024-07,Alberta,4900001\n",
    )
    with pytest.raises(ValueError, match="Duplicate July"):
        load_real_gdp_per_capita(data_dir=tmp_path)

    # Empty filtered subsets raise descriptive ValueError (never raw KeyError)
    _zip_csv(
        "17100022",
        'REF_DATE,GEO,"Geography, province of destination",VALUE\n',
    )
    _zip_csv(
        "17100121",
        "REF_DATE,GEO,Non-permanent resident types,VALUE\n",
    )
    _zip_csv(
        "17100005",
        "REF_DATE,GEO,Gender,Age group,VALUE\n",
    )
    _zip_csv(
        "13100418",
        "REF_DATE,GEO,Characteristics,VALUE\n",
    )
    _zip_csv(
        "35100026",
        "REF_DATE,GEO,Statistics,VALUE\n",
    )
    _zip_csv(
        "13100905",
        "REF_DATE,GEO,Age group,Sex,Indicators,Characteristics,VALUE\n",
    )
    for fn in (
        load_origin_destination_all,
        load_npr_by_permit,
        load_age_structure,
        load_fertility_rate,
        load_crime_severity,
        load_health_access,
    ):
        with pytest.raises(ValueError, match="returned no"):
            fn(data_dir=tmp_path)
