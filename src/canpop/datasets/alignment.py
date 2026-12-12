"""Deterministic temporal alignment between July–July demographic periods and secondary tables."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from canpop.data import parse_period

AlignmentStatus = Literal["aligned", "lagged", "unavailable"]
TargetMode = Literal["start_year", "end_year"]


@dataclass(frozen=True)
class AlignmentResult:
    """Explicit alignment outcome for pairing a secondary annual table with a period."""

    status: AlignmentStatus
    target_year: int
    matched_year: int | None
    lag_years: int | None
    available_min: int | None
    available_max: int | None
    badge_text: str

    def to_dict(self) -> dict[str, object]:
        return {
            "status": self.status,
            "target_year": self.target_year,
            "matched_year": self.matched_year,
            "lag_years": self.lag_years,
            "available_min": self.available_min,
            "available_max": self.available_max,
            "badge_text": self.badge_text,
        }


def resolve_secondary_year(
    period: str,
    available_years: Sequence[int],
    target_mode: TargetMode = "start_year",
    max_lag_years: int = 2,
) -> AlignmentResult:
    """Resolve a secondary table's calendar year for a July–July demographic period.

    Decision rules (100% partition-complete, deterministic):
    1. Empty available_years -> unavailable.
    2. target_year < min(available_years) -> unavailable (never project backward).
    3. target_year in available_years -> aligned (lag = 0).
    4. Otherwise pick best_year = max(y <= target_year). If target_year - best_year <= max_lag_years
       -> lagged with explicit badge. Else -> unavailable (never silently pair stale data).
    """
    if max_lag_years < 0:
        raise ValueError(f"max_lag_years must be >= 0 (got {max_lag_years}).")
    if target_mode not in ("start_year", "end_year"):
        raise ValueError(f"Unsupported target_mode: {target_mode!r}")

    start_year, end_year = parse_period(period)
    target_year = start_year if target_mode == "start_year" else end_year
    years = sorted({int(y) for y in available_years})

    if not years:
        return AlignmentResult(
            status="unavailable",
            target_year=target_year,
            matched_year=None,
            lag_years=None,
            available_min=None,
            available_max=None,
            badge_text="No published data available",
        )

    y_min, y_max = years[0], years[-1]
    if target_year < y_min:
        return AlignmentResult(
            status="unavailable",
            target_year=target_year,
            matched_year=None,
            lag_years=None,
            available_min=y_min,
            available_max=y_max,
            badge_text=f"Table starts in {y_min} ({y_min}–{y_max})",
        )

    if target_year in years:
        return AlignmentResult(
            status="aligned",
            target_year=target_year,
            matched_year=target_year,
            lag_years=0,
            available_min=y_min,
            available_max=y_max,
            badge_text=f"{target_year} (aligned)",
        )

    prior = [y for y in years if y <= target_year]
    best_year = max(prior)
    lag = target_year - best_year
    if lag <= max_lag_years:
        unit = "yr" if lag == 1 else "yrs"
        return AlignmentResult(
            status="lagged",
            target_year=target_year,
            matched_year=best_year,
            lag_years=lag,
            available_min=y_min,
            available_max=y_max,
            badge_text=f"{best_year} ({lag} {unit} lag vs. {start_year}/{end_year})",
        )

    return AlignmentResult(
        status="unavailable",
        target_year=target_year,
        matched_year=None,
        lag_years=None,
        available_min=y_min,
        available_max=y_max,
        badge_text=f"Available {y_min}–{y_max} (>{max_lag_years} yr gap)",
    )
