"""Exhaustive Cartesian-product verification of §4 temporal alignment decision rules."""

from __future__ import annotations

import itertools

import pytest

from canpop.datasets.alignment import resolve_secondary_year


def test_alignment_cartesian_completeness_and_determinism() -> None:
    periods = ["1971/1972", "1990/1991", "1991/1992", "2019/2020", "2025/2026"]
    scenarios = [
        [],
        [1998, 2024],
        [1998, 2025],
        [1998, 2023],
        [1998, 2022],
        [2000, 2026],
        [1971, 1990, 1991, 2019, 2025, 2026],
    ]
    modes = ("start_year", "end_year")

    for period, avail, mode in itertools.product(periods, scenarios, modes):
        res = resolve_secondary_year(period, avail, target_mode=mode, max_lag_years=2)
        assert res.status in {"aligned", "lagged", "unavailable"}
        if res.status == "aligned":
            assert res.matched_year == res.target_year
            assert res.lag_years == 0
            assert "aligned" in res.badge_text
        elif res.status == "lagged":
            assert res.matched_year is not None
            assert res.lag_years is not None
            assert 1 <= res.lag_years <= 2
            assert res.target_year - res.matched_year == res.lag_years
            assert "lag" in res.badge_text
        else:
            assert res.matched_year is None
            assert res.lag_years is None


def test_alignment_specific_boundaries() -> None:
    # Exact match for 2025/2026 start_year -> 2025
    r_exact = resolve_secondary_year("2025/2026", [2015, 2024, 2025], "start_year")
    assert r_exact.status == "aligned" and r_exact.matched_year == 2025

    # 1-year lag (e.g. Median Income latest = 2024 vs 2025/2026 start_year = 2025)
    r_lag1 = resolve_secondary_year("2025/2026", [1976, 2024], "start_year")
    assert r_lag1.status == "lagged" and r_lag1.matched_year == 2024 and r_lag1.lag_years == 1

    # 2-year lag still allowed
    r_lag2 = resolve_secondary_year("2025/2026", [1976, 2023], "start_year")
    assert r_lag2.status == "lagged" and r_lag2.matched_year == 2023 and r_lag2.lag_years == 2

    # 3-year lag rejected (never silently pair stale data)
    r_stale = resolve_secondary_year("2025/2026", [1976, 2022], "start_year")
    assert r_stale.status == "unavailable" and r_stale.matched_year is None

    # Pre-series period (e.g. 1985/1986 vs CSI starting 1998)
    r_pre = resolve_secondary_year("1985/1986", [1998, 2025], "start_year")
    assert r_pre.status == "unavailable" and r_pre.available_min == 1998


def test_alignment_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="max_lag_years"):
        resolve_secondary_year("2025/2026", [2025], max_lag_years=-1)
    with pytest.raises(ValueError, match="Unsupported target_mode"):
        resolve_secondary_year("2025/2026", [2025], target_mode="mid_year")  # type: ignore[arg-type]
