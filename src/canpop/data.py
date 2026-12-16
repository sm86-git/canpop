"""Download, cache, parse, and reconcile Statistics Canada demographic tables."""

from __future__ import annotations

import http.client
import io
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

STATCAN_URLS: dict[str, str] = {
    "17100020": "https://www150.statcan.gc.ca/n1/tbl/csv/17100020-eng.zip",
    "17100040": "https://www150.statcan.gc.ca/n1/tbl/csv/17100040-eng.zip",
    "17100045": "https://www150.statcan.gc.ca/n1/tbl/csv/17100045-eng.zip",
    "17100059": "https://www150.statcan.gc.ca/n1/tbl/csv/17100059-eng.zip",
    "17100008": "https://www150.statcan.gc.ca/n1/tbl/csv/17100008-eng.zip",
    "17100009": "https://www150.statcan.gc.ca/n1/tbl/csv/17100009-eng.zip",
    "17100021": "https://www150.statcan.gc.ca/n1/tbl/csv/17100021-eng.zip",
    "17100022": "https://www150.statcan.gc.ca/n1/tbl/csv/17100022-eng.zip",
    "17100121": "https://www150.statcan.gc.ca/n1/tbl/csv/17100121-eng.zip",
    "34100135": "https://www150.statcan.gc.ca/n1/tbl/csv/34100135-eng.zip",
    "18100005": "https://www150.statcan.gc.ca/n1/tbl/csv/18100005-eng.zip",
    "36100222": "https://www150.statcan.gc.ca/n1/tbl/csv/36100222-eng.zip",
    "11100190": "https://www150.statcan.gc.ca/n1/tbl/csv/11100190-eng.zip",
    "17100005": "https://www150.statcan.gc.ca/n1/tbl/csv/17100005-eng.zip",
    "13100418": "https://www150.statcan.gc.ca/n1/tbl/csv/13100418-eng.zip",
    "35100026": "https://www150.statcan.gc.ca/n1/tbl/csv/35100026-eng.zip",
    "13100905": "https://www150.statcan.gc.ca/n1/tbl/csv/13100905-eng.zip",
}

PROVINCES: tuple[str, ...] = (
    "Newfoundland and Labrador",
    "Prince Edward Island",
    "Nova Scotia",
    "New Brunswick",
    "Quebec",
    "Ontario",
    "Manitoba",
    "Saskatchewan",
    "Alberta",
    "British Columbia",
)

TERRITORIES: tuple[str, ...] = (
    "Yukon",
    "Northwest Territories",
    "Nunavut",
)

TERRITORY_COMBINED = "Northwest Territories including Nunavut"

DISPLAY_NAMES: dict[str, str] = {
    "Newfoundland and Labrador": "Newfoundland & Lab.",
    "Prince Edward Island": "Prince Edward Island",
    "Nova Scotia": "Nova Scotia",
    "New Brunswick": "New Brunswick",
    "Quebec": "Quebec",
    "Ontario": "Ontario",
    "Manitoba": "Manitoba",
    "Saskatchewan": "Saskatchewan",
    "Alberta": "Alberta",
    "British Columbia": "British Columbia",
    "Yukon": "Yukon",
    "Northwest Territories": "Northwest Territories",
    "Nunavut": "Nunavut",
    TERRITORY_COMBINED: "NWT (incl. Nunavut)",
}

PERIOD_RE = re.compile(r"^(\d{4})/(\d{4})$", re.ASCII)


@dataclass(frozen=True)
class DemographicDataset:
    """Reconciled provincial/territorial demographic balance for a July–July period."""

    period: str
    start_year: int
    end_year: int
    include_territories: bool
    include_gross_churn: bool
    df: pd.DataFrame
    canada_summary: dict[str, float | int]


def parse_period(period: str) -> tuple[int, int]:
    """Validate and split a 'YYYY/YYYY' annual demographic period."""
    match = PERIOD_RE.match(period.strip())
    if not match:
        raise ValueError(
            f"Invalid period {period!r}. Expected 'YYYY/YYYY' (e.g., '2025/2026')."
        )
    start_year, end_year = int(match.group(1)), int(match.group(2))
    if end_year != start_year + 1:
        raise ValueError(
            f"Invalid period {period!r}: end year must equal start year + 1."
        )
    return start_year, end_year


def ensure_dataset(
    table_id: str,
    data_dir: Path,
    refresh: bool = False,
    max_retries: int = 3,
    retry_backoff_s: float = 1.0,
) -> Path:
    """Ensure a StatCan ZIP archive is cached locally in data_dir and return its path."""
    if table_id not in STATCAN_URLS:
        raise ValueError(f"Unsupported StatCan table ID: {table_id!r}")
    if max_retries < 1:
        raise ValueError(f"max_retries must be >= 1 (got {max_retries}).")

    data_dir.mkdir(parents=True, exist_ok=True)
    zip_path = data_dir / f"{table_id}-eng.zip"
    if zip_path.exists() and not refresh:
        if zip_path.stat().st_size == 0 or not zipfile.is_zipfile(zip_path):
            raise ValueError(
                f"Cached StatCan archive {zip_path} is empty or corrupt. "
                "Delete it or re-run with --refresh to re-download."
            )
        return zip_path

    url = STATCAN_URLS[table_id]
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "canpop/0.1 (Statistics Canada demographic chart)"},
    )
    last_exc: Exception | None = None
    for attempt in range(1, max_retries + 1):
        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=data_dir,
                prefix=f".{table_id}-",
                suffix=".zip.tmp",
                delete=False,
            ) as tmp_file:
                tmp_path = Path(tmp_file.name)
                with urllib.request.urlopen(req, timeout=60) as resp:
                    shutil.copyfileobj(resp, tmp_file)
            if tmp_path.stat().st_size == 0 or not zipfile.is_zipfile(tmp_path):
                raise ValueError(
                    f"Downloaded file from {url} is not a valid ZIP archive."
                )
            tmp_path.replace(zip_path)
            return zip_path
        except (urllib.error.URLError, http.client.HTTPException, TimeoutError, OSError) as exc:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            last_exc = exc
            if attempt < max_retries and retry_backoff_s > 0:
                time.sleep(retry_backoff_s * (2 ** (attempt - 1)))
        except Exception:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            raise

    assert last_exc is not None
    raise last_exc


def _read_statcan_csv(
    zip_path: Path, table_id: str, required_columns: tuple[str, ...]
) -> pd.DataFrame:
    """Read the primary CSV inside a StatCan ZIP archive (handling UTF-8 BOM)."""
    expected_name = f"{table_id}.csv"
    try:
        with zipfile.ZipFile(zip_path) as zf:
            names = zf.namelist()
            if expected_name in names:
                csv_name = expected_name
            else:
                candidates = [
                    n for n in names if n.endswith(".csv") and "MetaData" not in n
                ]
                if not candidates:
                    raise ValueError(
                        f"StatCan archive {zip_path} does not contain a data CSV "
                        f"(found members: {names}). Re-run with --refresh."
                    )
                csv_name = candidates[0]
            with zf.open(csv_name) as raw, io.TextIOWrapper(
                raw, encoding="utf-8-sig", newline=""
            ) as text_stream:
                df = pd.read_csv(
                    text_stream,
                    dtype={"REF_DATE": "string", "GEO": "string"},
                    low_memory=False,
                )
    except (
        zipfile.BadZipFile,
        pd.errors.EmptyDataError,
        pd.errors.ParserError,
        UnicodeDecodeError,
        EOFError,
        zlib.error,
    ) as exc:
        raise ValueError(
            f"StatCan archive {zip_path} is empty or corrupt ({exc}). "
            "Delete it or re-run with --refresh."
        ) from exc

    missing_cols = [c for c in required_columns if c not in df.columns]
    if missing_cols:
        raise ValueError(
            f"StatCan table {table_id} in {zip_path} is missing expected column(s): "
            f"{', '.join(missing_cols)}."
        )
    return df


def assert_scalar_units(df: pd.DataFrame, table_label: str) -> None:
    """Assert that every non-null SCALAR_FACTOR in df is 'units'."""
    if df.empty:
        return
    if "SCALAR_FACTOR" not in df.columns:
        raise ValueError(f"Missing SCALAR_FACTOR column in {table_label}.")
    scalars = df["SCALAR_FACTOR"].dropna().astype(str).str.lower().unique().tolist()
    if scalars != ["units"]:
        raise ValueError(
            f"Unexpected SCALAR_FACTOR in {table_label}: {scalars!r} (expected ['units'])."
        )


def _match_july_population(pop_df: pd.DataFrame, year: int) -> pd.Series:
    """Extract July 1 population by GEO for a given year (matches YYYY-07-01 or YYYY-07)."""
    ref = pop_df["REF_DATE"].astype(str)
    mask = ref == f"{year:04d}-07-01"
    if not mask.any():
        mask = ref == f"{year:04d}-07"
    subset = pop_df.loc[mask, ["GEO", "VALUE"]].copy()
    subset["VALUE"] = pd.to_numeric(subset["VALUE"], errors="coerce")
    subset = subset.dropna(subset=["VALUE"])
    dupes = subset.loc[subset["GEO"].duplicated(keep=False), "GEO"].unique().tolist()
    if dupes:
        raise ValueError(
            f"Duplicate July {year:04d} population rows in Table 17-10-0009-01 "
            f"for GEO(s): {', '.join(map(str, dupes))}."
        )
    return subset.set_index("GEO")["VALUE"].astype("int64")


def _opt_int(mapping: dict[str, float], key: str) -> int:
    val = mapping.get(key, 0.0)
    return 0 if pd.isna(val) else int(round(val))


def _extract_geo_record(
    geo: str,
    pop_start: int,
    pop_end: int,
    comp_map: dict[str, float],
    churn_map: dict[str, float] | None = None,
) -> dict[str, object]:
    """Compute exact components, percentages, and reconciliation checks for one geography."""
    if pop_start <= 0:
        raise ValueError(
            f"Starting population for {geo!r} must be positive (got {pop_start})."
        )
    if pop_end < 0:
        raise ValueError(
            f"Ending population for {geo!r} must be non-negative (got {pop_end})."
        )

    required_components = (
        ("Births", "Deaths", "Immigrants")
        if geo == "Canada"
        else ("Births", "Deaths", "Immigrants", "Net interprovincial migration")
    )
    missing = [
        name
        for name in required_components
        if name not in comp_map or pd.isna(comp_map[name])
    ]
    if missing:
        raise ValueError(
            f"Missing required StatCan component(s) for {geo!r}: {', '.join(missing)}."
        )

    births = int(round(comp_map["Births"]))
    deaths = int(round(comp_map["Deaths"]))
    natural = births - deaths

    interprov = _opt_int(comp_map, "Net interprovincial migration")
    immigrants = int(round(comp_map["Immigrants"]))
    if "Net emigration" in comp_map and not pd.isna(comp_map["Net emigration"]):
        net_emigration = int(round(comp_map["Net emigration"]))
    elif "Emigrants" in comp_map and not pd.isna(comp_map["Emigrants"]):
        net_emigration = int(
            round(
                comp_map["Emigrants"]
                - _opt_int(comp_map, "Returning emigrants")
                + _opt_int(comp_map, "Net temporary emigration")
            )
        )
    else:
        raise ValueError(
            f"Missing emigration component ('Net emigration' or 'Emigrants') for {geo!r}."
        )
    net_npr = _opt_int(comp_map, "Net non-permanent residents")
    international = immigrants - net_emigration + net_npr

    residual_statcan = _opt_int(comp_map, "Residual deviation")

    total_change = int(pop_end - pop_start)
    component_sum = interprov + natural + international
    implied_residual = total_change - component_sum
    unexplained_diff = implied_residual - residual_statcan

    rec: dict[str, object] = {
        "geo": geo,
        "label": DISPLAY_NAMES.get(geo, geo),
        "pop_start": int(pop_start),
        "pop_end": int(pop_end),
        "total_change": total_change,
        "births": births,
        "deaths": deaths,
        "natural_change": natural,
        "interprovincial": interprov,
        "immigrants": immigrants,
        "net_emigration": net_emigration,
        "net_npr": net_npr,
        "international": international,
        "component_sum": component_sum,
        "residual_statcan": residual_statcan,
        "implied_residual": implied_residual,
        "unexplained_diff": unexplained_diff,
        "interprovincial_pct": interprov / pop_start * 100.0,
        "international_pct": international / pop_start * 100.0,
        "natural_pct": natural / pop_start * 100.0,
        "residual_pct": residual_statcan / pop_start * 100.0,
        "total_pct": total_change / pop_start * 100.0,
    }

    if churn_map is not None:
        required_churn = ("In-migrants", "Out-migrants", "Net-migration")
        missing_churn = [
            name
            for name in required_churn
            if name not in churn_map or pd.isna(churn_map[name])
        ]
        if missing_churn:
            raise ValueError(
                f"Missing required Table 17-10-0021-01 field(s) for {geo!r}: "
                f"{', '.join(missing_churn)}."
            )
        in_m = int(round(churn_map["In-migrants"]))
        out_m = int(round(churn_map["Out-migrants"]))
        net_t21 = int(round(churn_map["Net-migration"]))
        if in_m - out_m != net_t21:
            raise ValueError(
                f"Table 17-10-0021-01 internal mismatch for {geo!r}: "
                f"In ({in_m}) - Out ({out_m}) != Net ({net_t21})."
            )
        if net_t21 != interprov:
            raise ValueError(
                f"Cross-table interprovincial mismatch for {geo!r}: "
                f"17-10-0021-01 Net ({net_t21}) != 17-10-0008-01 ({interprov})."
            )
        gross_m = in_m + out_m
        rec["interprov_in"] = in_m
        rec["interprov_out"] = out_m
        rec["interprov_net_t21"] = net_t21
        rec["gross_migration_pct"] = gross_m / pop_start * 100.0
        rec["gross_churn_ratio"] = (
            gross_m / abs(net_t21) if net_t21 != 0 else float("nan")
        )

    return rec


def _build_demographic_balance_from_frames(
    period: str,
    comp_df: pd.DataFrame,
    pop_df: pd.DataFrame,
    churn_df: pd.DataFrame | None = None,
    include_territories: bool = False,
    include_gross_churn: bool = False,
) -> DemographicDataset:
    """Reconcile and rank demographic balance from already-loaded StatCan DataFrames."""
    start_year, end_year = parse_period(period)
    period = f"{start_year:04d}/{end_year:04d}"

    available_periods = sorted(comp_df["REF_DATE"].dropna().unique().tolist())
    if not available_periods:
        raise ValueError(
            "Table 17-10-0008-01 contains no REF_DATE rows. Re-run with --refresh."
        )
    if period not in available_periods:
        raise ValueError(
            f"Period {period!r} not found in Table 17-10-0008-01. "
            f"Available range: {available_periods[0]} to {available_periods[-1]}."
        )

    if "SCALAR_FACTOR" in comp_df.columns:
        assert_scalar_units(comp_df.loc[comp_df["REF_DATE"] == period], "Table 17-10-0008-01")
    if "SCALAR_FACTOR" in pop_df.columns:
        pop_mask = pop_df["REF_DATE"].astype(str).str.startswith(
            (f"{start_year:04d}-07", f"{end_year:04d}-07")
        )
        assert_scalar_units(pop_df.loc[pop_mask], "Table 17-10-0009-01")

    pop_start_s = _match_july_population(pop_df, start_year)
    pop_end_s = _match_july_population(pop_df, end_year)
    if pop_start_s.empty or pop_end_s.empty:
        available_dates = sorted(pop_df["REF_DATE"].dropna().unique().tolist())
        latest_msg = (
            f"latest available date: {available_dates[-1]}"
            if available_dates
            else "table contains no REF_DATE rows"
        )
        raise ValueError(
            f"July population estimates missing for {start_year:04d} or {end_year:04d} "
            f"in Table 17-10-0009-01 ({latest_msg})."
        )

    comp_period = comp_df.loc[comp_df["REF_DATE"] == period].copy()
    if comp_period.duplicated(subset=["GEO", "Components of population growth"]).any():
        raise ValueError(
            f"Duplicate (GEO, component) rows detected for period {period!r} in Table 17-10-0008-01."
        )
    comp_period["VALUE"] = pd.to_numeric(comp_period["VALUE"], errors="coerce")
    comp_pivot = comp_period.pivot(
        index="GEO",
        columns="Components of population growth",
        values="VALUE",
    )

    churn_pivot: pd.DataFrame | None = None
    if include_gross_churn:
        if churn_df is None:
            raise ValueError("churn_df is required when include_gross_churn=True.")
        churn_period = churn_df.loc[churn_df["REF_DATE"] == period].copy()
        if churn_period.empty:
            raise ValueError(
                f"Period {period!r} not found in Table 17-10-0021-01."
            )
        if "SCALAR_FACTOR" in churn_period.columns:
            assert_scalar_units(churn_period, "Table 17-10-0021-01")
        if churn_period.duplicated(subset=["GEO", "Interprovincial migrants"]).any():
            raise ValueError(
                f"Duplicate (GEO, Interprovincial migrants) rows detected for period "
                f"{period!r} in Table 17-10-0021-01."
            )
        churn_period["VALUE"] = pd.to_numeric(churn_period["VALUE"], errors="coerce")
        churn_pivot = churn_period.pivot(
            index="GEO",
            columns="Interprovincial migrants",
            values="VALUE",
        )

    def _has_complete_geo(geo_name: str) -> bool:
        return (
            geo_name in pop_start_s.index
            and geo_name in pop_end_s.index
            and geo_name in comp_pivot.index
        )

    missing_provinces = [p for p in PROVINCES if not _has_complete_geo(p)]
    if missing_provinces:
        raise ValueError(
            f"Incomplete provincial data for period {period!r}; missing: "
            f"{', '.join(missing_provinces)}."
        )

    geos = list(PROVINCES)
    if include_territories:
        if _has_complete_geo("Northwest Territories") and _has_complete_geo("Nunavut"):
            required_territories = ("Yukon", "Northwest Territories", "Nunavut")
        elif _has_complete_geo(TERRITORY_COMBINED):
            # Pre-1991/1992 StatCan series publish NWT & Nunavut combined
            required_territories = ("Yukon", TERRITORY_COMBINED)
        else:
            required_territories = ("Yukon", "Northwest Territories", "Nunavut")
        missing_territories = [
            t for t in required_territories if not _has_complete_geo(t)
        ]
        if missing_territories:
            raise ValueError(
                f"Incomplete territorial data for period {period!r}; missing: "
                f"{', '.join(missing_territories)}."
            )
        geos.extend(required_territories)

    records: list[dict[str, object]] = []
    for geo in geos:
        comp_map = comp_pivot.loc[geo].dropna().to_dict()
        churn_map: dict[str, float] | None = None
        if churn_pivot is not None:
            if geo not in churn_pivot.index:
                raise ValueError(
                    f"Geography {geo!r} missing from Table 17-10-0021-01 for period {period!r}."
                )
            churn_map = churn_pivot.loc[geo].dropna().to_dict()
        records.append(
            _extract_geo_record(
                geo=geo,
                pop_start=int(pop_start_s.loc[geo]),
                pop_end=int(pop_end_s.loc[geo]),
                comp_map=comp_map,
                churn_map=churn_map,
            )
        )

    if not records:
        raise ValueError(f"No geographies had complete data for period {period!r}.")

    df = (
        pd.DataFrame(records)
        .sort_values(
            by=["total_pct", "total_change", "geo"],
            ascending=[False, False, True],
        )
        .reset_index(drop=True)
    )
    df.insert(0, "rank", np.arange(1, len(df) + 1))

    mismatched = df.loc[df["unexplained_diff"] != 0]
    if not mismatched.empty:
        details = ", ".join(
            f"{row['geo']} (diff={int(row['unexplained_diff']):+d})"
            for _, row in mismatched.iterrows()
        )
        raise ValueError(
            f"Component reconciliation failed for period {period!r}: {details}."
        )

    canada_summary: dict[str, float | int] = {}
    if _has_complete_geo("Canada"):
        canada_rec = _extract_geo_record(
            geo="Canada",
            pop_start=int(pop_start_s.loc["Canada"]),
            pop_end=int(pop_end_s.loc["Canada"]),
            comp_map=comp_pivot.loc["Canada"].dropna().to_dict(),
        )
        if int(canada_rec["unexplained_diff"]) != 0:
            raise ValueError(
                f"Canada national reconciliation failed for period {period!r} "
                f"(diff={int(canada_rec['unexplained_diff']):+d})."
            )
        canada_summary = {
            k: v
            for k, v in canada_rec.items()
            if isinstance(v, (int, float))
        }

    return DemographicDataset(
        period=period,
        start_year=start_year,
        end_year=end_year,
        include_territories=include_territories,
        include_gross_churn=include_gross_churn,
        df=df,
        canada_summary=canada_summary,
    )


def load_demographic_balance(
    period: str = "2025/2026",
    data_dir: Path | str = Path("data"),
    include_territories: bool = False,
    include_gross_churn: bool = False,
    refresh: bool = False,
) -> DemographicDataset:
    """Load, reconcile, and rank Canadian demographic balance data for a period."""
    parse_period(period)
    data_path = Path(data_dir)

    zip_comp = ensure_dataset("17100008", data_path, refresh=refresh)
    zip_pop = ensure_dataset("17100009", data_path, refresh=refresh)

    comp_df = _read_statcan_csv(
        zip_comp,
        "17100008",
        ("REF_DATE", "GEO", "Components of population growth", "SCALAR_FACTOR", "VALUE"),
    )
    pop_df = _read_statcan_csv(
        zip_pop, "17100009", ("REF_DATE", "GEO", "SCALAR_FACTOR", "VALUE")
    )

    churn_df: pd.DataFrame | None = None
    if include_gross_churn:
        zip_churn = ensure_dataset("17100021", data_path, refresh=refresh)
        churn_df = _read_statcan_csv(
            zip_churn,
            "17100021",
            ("REF_DATE", "GEO", "Interprovincial migrants", "SCALAR_FACTOR", "VALUE"),
        )

    return _build_demographic_balance_from_frames(
        period=period,
        comp_df=comp_df,
        pop_df=pop_df,
        churn_df=churn_df,
        include_territories=include_territories,
        include_gross_churn=include_gross_churn,
    )
