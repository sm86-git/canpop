"""Shared validation, rounding, and geography helpers for Phase 2–4 StatCan loaders."""

from __future__ import annotations

import math

import pandas as pd

from canpop.data import (
    PROVINCES,
    TERRITORIES,
    TERRITORY_COMBINED,
    assert_scalar_units,
)

__all__ = [
    "VALID_GEOS",
    "assert_latest_provinces_present",
    "assert_no_duplicates",
    "assert_scalar_units",
    "round_or_none",
]

VALID_GEOS: set[str] = set(PROVINCES) | set(TERRITORIES) | {TERRITORY_COMBINED, "Canada"}


def round_or_none(val: object, digits: int = 2) -> float | None:
    """Round finite numeric values or return None (never NaN/Inf in JSON payloads)."""
    if val is None or pd.isna(val):
        return None
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def assert_no_duplicates(df: pd.DataFrame, subset: list[str], table_label: str) -> None:
    """Raise ValueError if duplicate key combinations exist in a filtered StatCan frame."""
    if df.duplicated(subset=subset).any():
        dup_cols = ", ".join(subset)
        raise ValueError(f"Duplicate ({dup_cols}) rows detected in {table_label}.")


def assert_latest_provinces_present(
    df: pd.DataFrame,
    time_col: str,
    geo_col: str,
    table_label: str,
) -> None:
    """Assert that all 10 provinces are present in the latest published period/year."""
    if df.empty:
        raise ValueError(f"{table_label} returned no rows for provincial coverage check.")
    latest = df[time_col].max()
    present = set(df.loc[df[time_col] == latest, geo_col].astype(str))
    missing = [p for p in PROVINCES if p not in present]
    if missing:
        raise ValueError(
            f"{table_label} missing expected province(s) in latest period {latest!r}: "
            f"{', '.join(missing)}."
        )
