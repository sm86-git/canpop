"""Schema, reconciliation, and strict JSON tests for Phase 2–4 StatCan dataset loaders."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pandas as pd
import pytest

from canpop.data import PROVINCES, _build_demographic_balance_from_frames, load_demographic_balance
from canpop.datasets.alignment import resolve_secondary_year
from canpop.datasets.common import round_or_none
from canpop.datasets.economy import (
    export_economy_payload,
    load_cpi_yoy,
    load_housing_starts_by_period,
    load_median_after_tax_income,
    load_real_gdp_per_capita,
)
from canpop.datasets.migration import (
    _validate_corridors,
    export_migration_payload,
    load_npr_by_permit,
    load_origin_destination_all,
)
from canpop.datasets.social import (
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

    assert round_or_none(float("inf")) is None
    assert round_or_none(float("-inf")) is None
    assert round_or_none(float("nan")) is None

    payload = export_economy_payload(data_dir=DATA_DIR)
    raw = json.dumps(payload, allow_nan=False)
    assert len(raw) > 5_000
    # CPI years start when provincial Shelter YoY exists (1980+); GDP starts when pc_yoy exists (1982+)
    assert min(payload["cpi"]["years"]) >= 1980
    assert min(payload["gdp"]["years"]) >= 1982
    assert payload["gdp"]["target_mode"] == "end_year"

    # Index-identity check: paired GDP/capita YoY must embed the exact demographic period's pop growth
    gdp_years = payload["gdp"]["years"]
    for period, expected_yr in (("2023/2024", 2024), ("2024/2025", 2025)):
        align_g = resolve_secondary_year(period, gdp_years, payload["gdp"]["target_mode"])
        assert align_g.status == "aligned"
        assert align_g.matched_year == expected_yr
        bal = load_demographic_balance(period, data_dir=DATA_DIR)
        g_yr = payload["gdp"]["by_year"][str(expected_yr)]
        for _, row in bal.df.iterrows():
            geo = str(row["geo"])
            entry = g_yr[geo]
            implied_pop_pct = (
                (1.0 + entry["gdp_yoy"] / 100.0) / (1.0 + entry["pc_yoy"] / 100.0) - 1.0
            ) * 100.0
            assert abs(implied_pop_pct - float(row["total_pct"])) < 0.05, (
                f"GDP denominator mismatch for {period} {geo}: "
                f"implied {implied_pop_pct:.3f}% vs balance {row['total_pct']:.3f}%"
            )

    # Future-proof check on 2025/2026 against live gdp_years (handles future 2026 StatCan release)
    latest_gdp_yr = max(gdp_years)
    align_latest_g = resolve_secondary_year("2025/2026", gdp_years, payload["gdp"]["target_mode"])
    assert align_latest_g.status in {"aligned", "lagged"}
    assert align_latest_g.matched_year == min(2026, latest_gdp_yr)

    # Deterministic check: when latest GDP year is 2025, 2025/2026 lags by 1 year under end_year mode
    align_det_g = resolve_secondary_year("2025/2026", [2024, 2025], "end_year")
    assert align_det_g.status == "lagged"
    assert align_det_g.matched_year == 2025
    assert align_det_g.lag_years == 1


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
    assert (h_latest["without_ci_low"] <= h_latest["without_provider_pct"]).all()
    assert (h_latest["without_provider_pct"] <= h_latest["without_ci_high"]).all()
    # Territories not published in annual provincial CCHS table 13-10-0905
    assert "Yukon" not in set(h_latest["geo"])

    payload = export_social_payload(data_dir=DATA_DIR)
    raw = json.dumps(payload, allow_nan=False)
    assert len(raw) > 5_000
    h_ca = payload["health"]["by_year"][str(latest_health_yr)]["Canada"]
    assert h_ca["ci_lo"] <= h_ca["without_p"] <= h_ca["ci_hi"]


def test_phase2_to_4_loader_validation_and_year_gap_guards(tmp_path: Path) -> None:
    def _zip_csv(table_id: str, csv_body: str) -> None:
        with zipfile.ZipFile(tmp_path / f"{table_id}-eng.zip", "w") as zf:
            zf.writestr(f"{table_id}.csv", csv_body)

    # Year-gap CPI: 2020 -> 2022 must NOT compute a fake YoY % across a 2-year gap
    _zip_csv(
        "18100005",
        "REF_DATE,GEO,Products and product groups,UOM,SCALAR_FACTOR,VALUE\n"
        "2020,Alberta,All-items,2002=100,units,100.0\n"
        "2020,Alberta,Shelter,2002=100,units,100.0\n"
        "2022,Alberta,All-items,2002=100,units,120.0\n"
        "2022,Alberta,Shelter,2002=100,units,130.0\n"
        "2023,Alberta,All-items,2002=100,units,126.0\n"
        "2023,Alberta,Shelter,2002=100,units,143.0\n",
    )
    cpi_gap = load_cpi_yoy(data_dir=tmp_path, require_all_provinces=False)
    assert 2022 not in set(cpi_gap["year"])
    assert list(cpi_gap["year"]) == [2023]
    assert abs(float(cpi_gap["all_items_yoy"].iloc[0]) - 5.0) < 1e-9
    assert abs(float(cpi_gap["shelter_yoy"].iloc[0]) - 10.0) < 1e-9

    # Mixed UOM base years in CPI must raise ValueError instead of fabricated rebase drops
    _zip_csv(
        "18100005",
        "REF_DATE,GEO,Products and product groups,UOM,SCALAR_FACTOR,VALUE\n"
        "2025,Alberta,All-items,2002=100,units,160.0\n"
        "2025,Alberta,Shelter,2002=100,units,180.0\n"
        "2026,Alberta,All-items,2025=100,units,103.0\n"
        "2026,Alberta,Shelter,2025=100,units,104.0\n",
    )
    with pytest.raises(ValueError, match="Mixed or missing UOM"):
        load_cpi_yoy(data_dir=tmp_path, require_all_provinces=False)

    # Missing cell in Shelter (All-items present) must NOT forward-fill a fake 0% or 2-yr YoY
    _zip_csv(
        "18100005",
        "REF_DATE,GEO,Products and product groups,UOM,SCALAR_FACTOR,VALUE\n"
        "2020,Alberta,All-items,2002=100,units,100.0\n"
        "2020,Alberta,Shelter,2002=100,units,100.0\n"
        "2021,Alberta,All-items,2002=100,units,105.0\n"
        "2022,Alberta,All-items,2002=100,units,110.25\n"
        "2022,Alberta,Shelter,2002=100,units,120.0\n",
    )
    cpi_nan = load_cpi_yoy(data_dir=tmp_path, require_all_provinces=False)
    assert cpi_nan.loc[cpi_nan["year"] == 2021, "shelter_yoy"].isna().all()
    assert cpi_nan.loc[cpi_nan["year"] == 2022, "shelter_yoy"].isna().all()
    assert abs(float(cpi_nan.loc[cpi_nan["year"] == 2021, "all_items_yoy"].iloc[0]) - 5.0) < 1e-9

    # Renamed "Shelter" category must raise ValueError instead of silent empty payload
    _zip_csv(
        "18100005",
        "REF_DATE,GEO,Products and product groups,UOM,SCALAR_FACTOR,VALUE\n"
        "2020,Alberta,All-items,2002=100,units,100.0\n"
        "2021,Alberta,All-items,2002=100,units,105.0\n",
    )
    with pytest.raises(ValueError, match="missing expected CPI group"):
        load_cpi_yoy(data_dir=tmp_path, require_all_provinces=False)

    # Duplicate CPI key must raise ValueError (strict pivot, never silent aggfunc="first")
    _zip_csv(
        "18100005",
        "REF_DATE,GEO,Products and product groups,UOM,SCALAR_FACTOR,VALUE\n"
        "2020,Alberta,All-items,2002=100,units,100.0\n"
        "2020,Alberta,All-items,2002=100,units,101.0\n"
        "2020,Alberta,Shelter,2002=100,units,100.0\n",
    )
    with pytest.raises(ValueError, match="Duplicate"):
        load_cpi_yoy(data_dir=tmp_path, require_all_provinces=False)

    # Missing province coverage in latest year raises ValueError by default
    _zip_csv(
        "18100005",
        "REF_DATE,GEO,Products and product groups,UOM,SCALAR_FACTOR,VALUE\n"
        "2020,Alberta,All-items,2002=100,units,100.0\n"
        "2020,Alberta,Shelter,2002=100,units,100.0\n"
        "2021,Alberta,All-items,2002=100,units,105.0\n"
        "2021,Alberta,Shelter,2002=100,units,106.0\n",
    )
    with pytest.raises(ValueError, match="missing expected province"):
        load_cpi_yoy(data_dir=tmp_path, require_all_provinces=True)

    # Renamed NPR permit category raises ValueError (no silent zero-fill)
    _zip_csv(
        "17100121",
        "REF_DATE,GEO,Non-permanent resident types,SCALAR_FACTOR,VALUE\n"
        "2026-07-01,Alberta,\"Total, non-permanent residents\",units,1000\n"
        "2026-07-01,Alberta,Work permit holders only,units,500\n"
        "2026-07-01,Alberta,Work and study permit holders,units,100\n"
        "2026-07-01,Alberta,\"Total, asylum claimants, protected persons and related groups\",units,200\n"
        "2026-07-01,Alberta,Other,units,200\n",
    )
    with pytest.raises(ValueError, match="missing expected NPR permit category"):
        load_npr_by_permit(data_dir=tmp_path, require_all_provinces=False)

    # Unexpected SCALAR_FACTOR in NPR raises ValueError (no 1000x silent undercount)
    _zip_csv(
        "17100121",
        "REF_DATE,GEO,Non-permanent resident types,SCALAR_FACTOR,VALUE\n"
        "2026-07-01,Alberta,\"Total, non-permanent residents\",thousands,100\n"
        "2026-07-01,Alberta,Work permit holders only,thousands,50\n"
        "2026-07-01,Alberta,Study permit holders only,thousands,20\n"
        "2026-07-01,Alberta,Work and study permit holders,thousands,10\n"
        "2026-07-01,Alberta,\"Total, asylum claimants, protected persons and related groups\",thousands,15\n"
        "2026-07-01,Alberta,Other,thousands,5\n",
    )
    with pytest.raises(ValueError, match="Unexpected SCALAR_FACTOR"):
        load_npr_by_permit(data_dir=tmp_path, require_all_provinces=False)

    # Suppressed NPR cell preserves None (not 0), while mismatched complete sum raises ValueError
    _zip_csv(
        "17100121",
        "REF_DATE,GEO,Non-permanent resident types,SCALAR_FACTOR,VALUE\n"
        "2026-07-01,Alberta,\"Total, non-permanent residents\",units,1000\n"
        "2026-07-01,Alberta,Work permit holders only,units,500\n"
        "2026-07-01,Alberta,Study permit holders only,units,200\n"
        "2026-07-01,Alberta,Work and study permit holders,units,100\n"
        "2026-07-01,Alberta,\"Total, asylum claimants, protected persons and related groups\",units,150\n"
        "2026-07-01,Alberta,Other,units,50\n"
        "2026-07-01,Yukon,\"Total, non-permanent residents\",units,50\n"
        "2026-07-01,Yukon,Work permit holders only,units,30\n"
        "2026-07-01,Yukon,Study permit holders only,units,..\n"
        "2026-07-01,Yukon,Work and study permit holders,units,5\n"
        "2026-07-01,Yukon,\"Total, asylum claimants, protected persons and related groups\",units,5\n"
        "2026-07-01,Yukon,Other,units,5\n",
    )
    npr_sup = load_npr_by_permit(data_dir=tmp_path, require_all_provinces=False)
    yk_study = npr_sup.loc[npr_sup["geo"] == "Yukon", "study_only"].iloc[0]
    assert pd.isna(yk_study)

    _zip_csv(
        "17100121",
        "REF_DATE,GEO,Non-permanent resident types,SCALAR_FACTOR,VALUE\n"
        "2026-07-01,Alberta,\"Total, non-permanent residents\",units,1000\n"
        "2026-07-01,Alberta,Work permit holders only,units,100\n"
        "2026-07-01,Alberta,Study permit holders only,units,100\n"
        "2026-07-01,Alberta,Work and study permit holders,units,100\n"
        "2026-07-01,Alberta,\"Total, asylum claimants, protected persons and related groups\",units,100\n"
        "2026-07-01,Alberta,Other,units,100\n",
    )
    with pytest.raises(ValueError, match="do not sum to total"):
        load_npr_by_permit(data_dir=tmp_path, require_all_provinces=False)

    # _validate_corridors handles string VALUEs (from unrelated ".." rows) without false mismatch
    od_sample = pd.DataFrame(
        [
            {"period": "2025/2026", "origin": "Alberta", "destination": "Ontario", "migrants": 100},
            {"period": "2025/2026", "origin": "Ontario", "destination": "Alberta", "migrants": 200},
        ]
    )
    churn_str = pd.DataFrame(
        [
            {"REF_DATE": "2025/2026", "GEO": "Canada", "Interprovincial migrants": "In-migrants", "SCALAR_FACTOR": "units", "VALUE": ".."},
            {"REF_DATE": "2025/2026", "GEO": "Alberta", "Interprovincial migrants": "In-migrants", "SCALAR_FACTOR": "units", "VALUE": "200"},
            {"REF_DATE": "2025/2026", "GEO": "Alberta", "Interprovincial migrants": "Out-migrants", "SCALAR_FACTOR": "units", "VALUE": "100"},
            {"REF_DATE": "2025/2026", "GEO": "Ontario", "Interprovincial migrants": "In-migrants", "SCALAR_FACTOR": "units", "VALUE": "100"},
            {"REF_DATE": "2025/2026", "GEO": "Ontario", "Interprovincial migrants": "Out-migrants", "SCALAR_FACTOR": "units", "VALUE": "200"},
        ]
    )
    _validate_corridors(od_sample, churn_str)

    # Duplicate quarterly housing starts row raises ValueError
    _zip_csv(
        "34100135",
        "REF_DATE,GEO,Housing estimates,Type of unit,Seasonal adjustment,SCALAR_FACTOR,VALUE\n"
        "2025-07,Alberta,Housing starts,Total units,Unadjusted,units,100\n"
        "2025-07,Alberta,Housing starts,Total units,Unadjusted,units,100\n",
    )
    with pytest.raises(ValueError, match="Duplicate"):
        load_housing_starts_by_period(data_dir=tmp_path, require_all_provinces=False)

    # Age shares not summing to 100% raises ValueError
    _zip_csv(
        "17100005",
        "REF_DATE,GEO,Gender,Age group,SCALAR_FACTOR,VALUE\n"
        "2025,Alberta,Total - gender,All ages,units,1000\n"
        "2025,Alberta,Total - gender,0 to 14 years,units,100\n"
        "2025,Alberta,Total - gender,15 to 64 years,units,500\n"
        "2025,Alberta,Total - gender,65 years and older,units,100\n"
        "2025,Alberta,Total - gender,Median age,units,38.0\n",
    )
    with pytest.raises(ValueError, match="do not sum to 100%"):
        load_age_structure(data_dir=tmp_path, require_all_provinces=False)

    # Age rows with All ages present but missing age bands must not pass silently
    _zip_csv(
        "17100005",
        "REF_DATE,GEO,Gender,Age group,SCALAR_FACTOR,VALUE\n"
        "2025,Alberta,Total - gender,All ages,units,1000\n"
        "2025,Alberta,Total - gender,0 to 14 years,units,..\n"
        "2025,Alberta,Total - gender,15 to 64 years,units,..\n"
        "2025,Alberta,Total - gender,65 years and older,units,..\n"
        "2025,Alberta,Total - gender,Median age,units,..\n",
    )
    with pytest.raises(ValueError, match="missing expected age group|no rows with complete"):
        load_age_structure(data_dir=tmp_path, require_all_provinces=False)

    # Unexpected UOM in Crime Severity Index raises ValueError
    _zip_csv(
        "35100026",
        "REF_DATE,GEO,Statistics,UOM,SCALAR_FACTOR,VALUE\n"
        "2025,Alberta [48],Crime severity index,Rate,units,80.0\n"
        "2025,Alberta [48],Violent crime severity index,Rate,units,90.0\n",
    )
    with pytest.raises(ValueError, match="Unexpected UOM"):
        load_crime_severity(data_dir=tmp_path, require_all_provinces=False)

    # Unexpected UOM in CCHS Healthcare Access raises ValueError (rejects Number rows)
    _zip_csv(
        "13100905",
        "REF_DATE,GEO,Age group,Sex,Indicators,Characteristics,UOM,SCALAR_FACTOR,VALUE\n"
        "2024,Alberta,\"Total, 18 years and over\",Both sexes,Has a regular healthcare provider,Percent,Number,units,80000\n",
    )
    with pytest.raises(ValueError, match="Unexpected UOM"):
        load_health_access(data_dir=tmp_path, require_all_provinces=False)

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
        "REF_DATE,GEO,SCALAR_FACTOR,VALUE\n"
        "2024-07-01,Alberta,units,4900000\n"
        "2024-07,Alberta,units,4900001\n",
    )
    with pytest.raises(ValueError, match="Duplicate July"):
        load_real_gdp_per_capita(data_dir=tmp_path)

    # Empty filtered subsets raise descriptive ValueError (never raw KeyError)
    _zip_csv(
        "17100022",
        'REF_DATE,GEO,"Geography, province of destination",SCALAR_FACTOR,VALUE\n',
    )
    _zip_csv(
        "17100121",
        "REF_DATE,GEO,Non-permanent resident types,SCALAR_FACTOR,VALUE\n",
    )
    _zip_csv(
        "17100005",
        "REF_DATE,GEO,Gender,Age group,SCALAR_FACTOR,VALUE\n",
    )
    _zip_csv(
        "13100418",
        "REF_DATE,GEO,Characteristics,SCALAR_FACTOR,VALUE\n",
    )
    _zip_csv(
        "35100026",
        "REF_DATE,GEO,Statistics,UOM,SCALAR_FACTOR,VALUE\n",
    )
    _zip_csv(
        "13100905",
        "REF_DATE,GEO,Age group,Sex,Indicators,Characteristics,UOM,SCALAR_FACTOR,VALUE\n",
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


def test_housing_rejects_four_distinct_months_outside_quarter_starts(tmp_path: Path) -> None:
    header = "REF_DATE,GEO,Housing estimates,Type of unit,Seasonal adjustment,SCALAR_FACTOR,VALUE\n"
    rows = "".join(
        f"{date},Ontario,Housing starts,Total units,Unadjusted,units,100\n"
        for date in ("2025-07", "2025-10", "2026-01", "2026-05")
    )
    with zipfile.ZipFile(tmp_path / "34100135-eng.zip", "w") as zf:
        zf.writestr("34100135.csv", header + rows)
    with pytest.raises(ValueError, match="quarter"):
        load_housing_starts_by_period(tmp_path, require_all_provinces=False)


def test_support_ratio_uses_counts_before_rounding() -> None:
    with zipfile.ZipFile(DATA_DIR / "17100005-eng.zip") as archive:
        with archive.open("17100005.csv") as stream:
            raw = pd.read_csv(stream, low_memory=False)
    groups = ["15 to 64 years", "65 years and older"]
    counts = raw.loc[
        (raw["Gender"] == "Total - gender") & raw["Age group"].isin(groups)
    ].pivot(index=["REF_DATE", "GEO"], columns="Age group", values="VALUE").dropna()
    years = export_social_payload(DATA_DIR)["age"]["by_year"]
    for (year, geo), row in counts.iterrows():
        expected = round(float(row[groups[0]] / row[groups[1]]), 2)
        assert years[str(year)][geo].get("support_ratio") == expected, (year, geo)
