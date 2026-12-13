"""Verification and regression tests for StatCan reconciliation, CLI, and charts."""

from __future__ import annotations

import http.client
import io
import urllib.error
import zipfile
from pathlib import Path
from unittest.mock import patch

import matplotlib
import matplotlib.font_manager as fm
import pandas as pd
import pytest
from PIL import Image

from canpop.chart import (
    _build_demographic_figure,
    _choose_tick_step,
    _format_churn_ratio,
    _format_signed_pct,
    _format_tick_pct,
    _format_territory_note,
    render_demographic_chart,
)
from canpop.cli import main as cli_main
from canpop.cli import print_reconciliation_table
from canpop.data import (
    DemographicDataset,
    TERRITORY_COMBINED,
    _extract_geo_record,
    ensure_dataset,
    load_demographic_balance,
    parse_period,
)

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_reconciliation_2025_2026_provinces() -> None:
    ds = load_demographic_balance(
        period="2025/2026",
        data_dir=DATA_DIR,
        include_territories=False,
        include_gross_churn=True,
    )
    df = ds.df
    assert len(df) == 10
    assert (df["unexplained_diff"] == 0).all()
    assert (df["component_sum"] + df["residual_statcan"] == df["total_change"]).all()
    assert (df["interprov_net_t21"] == df["interprovincial"]).all()
    assert df["total_pct"].is_monotonic_decreasing
    pct_sum = (
        df["interprovincial_pct"]
        + df["international_pct"]
        + df["natural_pct"]
        + df["residual_pct"]
    )
    assert ((pct_sum - df["total_pct"]).abs() < 1e-10).all()


def test_reconciliation_all_55_historical_periods() -> None:
    """Every StatCan period 1971/1972–2025/2026 reconciles with zero unexplained diff."""
    for start_year in range(1971, 2026):
        period = f"{start_year}/{start_year + 1}"
        ds = load_demographic_balance(
            period=period,
            data_dir=DATA_DIR,
            include_territories=True,
            include_gross_churn=True,
        )
        df = ds.df
        if start_year < 1991:
            assert len(df) == 12
            assert TERRITORY_COMBINED in set(df["geo"])
            assert (
                _format_territory_note(ds)
                == "Includes Yukon and Northwest Territories (incl. Nunavut)."
            )
        else:
            assert len(df) == 13
            assert {"Yukon", "Northwest Territories", "Nunavut"}.issubset(set(df["geo"]))
            assert (
                _format_territory_note(ds)
                == "Includes Yukon, Northwest Territories, and Nunavut."
            )
        assert (df["unexplained_diff"] == 0).all()
        assert (df["interprov_net_t21"] == df["interprovincial"]).all()
        assert df["total_pct"].is_monotonic_decreasing


def test_whitespace_padded_period_normalized() -> None:
    ds = load_demographic_balance(period="  2025/2026  ", data_dir=DATA_DIR)
    assert ds.period == "2025/2026"
    assert len(ds.df) == 10


def test_near_zero_negative_and_tick_formatting() -> None:
    # 2003/2004 New Brunswick has total_change = -20, total_pct = -0.002669%
    assert _format_signed_pct(-0.002669, 2, signed_change=-20) == "−0.00%"
    assert _format_signed_pct(0.002669, 2, signed_change=20) == "+0.00%"
    assert _format_signed_pct(0.0, 2, signed_change=0) == "0.00%"
    assert _format_tick_pct(0.0) == "0.0%"
    assert _format_churn_ratio(99.96) == "100×"
    assert _format_churn_ratio(99.94) == "99.9×"
    assert _choose_tick_step(40.0) == 10.0


def test_parse_period_rejects_unicode_digits() -> None:
    with pytest.raises(ValueError, match="Invalid period"):
        parse_period("２０２５/２０２６")


def test_pop_start_nonpositive_and_nan_optional_components() -> None:
    base_comp = {
        "Births": 100.0,
        "Deaths": 50.0,
        "Immigrants": 60.0,
        "Emigrants": 20.0,
        "Returning emigrants": float("nan"),
        "Net temporary emigration": float("nan"),
        "Net non-permanent residents": float("nan"),
        "Net interprovincial migration": 10.0,
    }
    with pytest.raises(ValueError, match="must be positive"):
        _extract_geo_record("Alberta", 0, 100, base_comp)
    with pytest.raises(ValueError, match="must be positive"):
        _extract_geo_record("Alberta", -1000, -900, base_comp)
    # Emigrants fallback with NaN optional fields succeeds cleanly
    rec = _extract_geo_record("Alberta", 1000, 1100, base_comp)
    assert rec["net_emigration"] == 20
    assert rec["unexplained_diff"] == 0


def test_table_21_validation_and_cross_table_reconciliation() -> None:
    base_comp = {
        "Births": 100.0,
        "Deaths": 50.0,
        "Immigrants": 50.0,
        "Net emigration": 10.0,
        "Net non-permanent residents": 0.0,
        "Net interprovincial migration": 10.0,
    }
    with pytest.raises(ValueError, match="Missing required Table 17-10-0021-01"):
        _extract_geo_record("Alberta", 1000, 1100, base_comp, churn_map={})
    with pytest.raises(ValueError, match="internal mismatch"):
        _extract_geo_record(
            "Alberta",
            1000,
            1100,
            base_comp,
            churn_map={"In-migrants": 50, "Out-migrants": 30, "Net-migration": 10},
        )
    with pytest.raises(ValueError, match="Cross-table interprovincial mismatch"):
        _extract_geo_record(
            "Alberta",
            1000,
            1100,
            base_comp,
            churn_map={"In-migrants": 50, "Out-migrants": 50, "Net-migration": 0},
        )


def test_partial_provinces_missing_columns_and_duplicate_july_rows(
    tmp_path: Path,
) -> None:
    def _write_zip(name: str, csv_name: str, content: str) -> None:
        with zipfile.ZipFile(tmp_path / name, "w") as zf:
            zf.writestr(csv_name, content)

    # Missing expected column
    _write_zip("17100008-eng.zip", "17100008.csv", "REF_DATE,GEO,VALUE\n2025/2026,Alberta,1\n")
    _write_zip("17100009-eng.zip", "17100009.csv", "REF_DATE,GEO,VALUE\n2025-07-01,Alberta,1000\n")
    with pytest.raises(ValueError, match="missing expected column"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)

    # Duplicate July GEO rows
    _write_zip(
        "17100008-eng.zip",
        "17100008.csv",
        "REF_DATE,GEO,Components of population growth,SCALAR_FACTOR,VALUE\n"
        "2025/2026,Alberta,Births,units,100\n",
    )
    _write_zip(
        "17100009-eng.zip",
        "17100009.csv",
        "REF_DATE,GEO,SCALAR_FACTOR,VALUE\n"
        "2025-07-01,Alberta,units,1000\n"
        "2025-07-01,Alberta,units,1001\n"
        "2026-07-01,Alberta,units,1100\n",
    )
    with pytest.raises(ValueError, match="Duplicate July 2025 population rows"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)

    # Partial provinces (only Alberta present) rejected instead of silent drop
    _write_zip(
        "17100009-eng.zip",
        "17100009.csv",
        "REF_DATE,GEO,SCALAR_FACTOR,VALUE\n"
        "2025-07-01,Alberta,units,1000\n"
        "2026-07-01,Alberta,units,1100\n",
    )
    with pytest.raises(ValueError, match="Incomplete provincial data"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)


def test_cli_zero_net_churn_prints_dash(capsys: pytest.CaptureFixture[str]) -> None:
    rec = _extract_geo_record(
        geo="Ontario",
        pop_start=10_000_000,
        pop_end=10_100_000,
        comp_map={
            "Births": 100_000,
            "Deaths": 80_000,
            "Immigrants": 90_000,
            "Net emigration": 10_000,
            "Net non-permanent residents": 0,
            "Net interprovincial migration": 0,
        },
        churn_map={"In-migrants": 50_000, "Out-migrants": 50_000, "Net-migration": 0},
    )
    df = pd.DataFrame([rec])
    df.insert(0, "rank", [1])
    ds = DemographicDataset(
        period="2025/2026",
        start_year=2025,
        end_year=2026,
        include_territories=False,
        include_gross_churn=True,
        df=df,
        canada_summary={},
    )
    print_reconciliation_table(ds)
    out = capsys.readouterr().out
    assert "nanx" not in out
    assert "—" in out
    assert "+0" not in out


def test_missing_component_raises_instead_of_residual() -> None:
    with pytest.raises(ValueError, match="Missing required StatCan component"):
        _extract_geo_record(
            geo="Alberta",
            pop_start=5_000_000,
            pop_end=5_050_000,
            comp_map={
                "Births": 50_000,
                "Deaths": 30_000,
                "Net interprovincial migration": 10_000,
                # Missing 'Immigrants'
                "Net emigration": 5_000,
            },
        )


def test_corrupt_and_empty_cached_zips_raise_clean_value_error(tmp_path: Path) -> None:
    # 0-byte ZIP
    (tmp_path / "17100008-eng.zip").write_bytes(b"")
    (tmp_path / "17100009-eng.zip").write_bytes(b"")
    with pytest.raises(ValueError, match="empty or corrupt"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)

    # Non-ZIP HTML payload
    (tmp_path / "17100008-eng.zip").write_text("<html>error</html>", encoding="utf-8")
    with pytest.raises(ValueError, match="empty or corrupt"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)

    # Metadata-only ZIP
    with zipfile.ZipFile(tmp_path / "17100008-eng.zip", "w") as zf:
        zf.writestr("17100008_MetaData.csv", "col\nval\n")
    with zipfile.ZipFile(tmp_path / "17100009-eng.zip", "w") as zf:
        zf.writestr("17100009.csv", "REF_DATE,GEO,SCALAR_FACTOR,VALUE\n")
    with pytest.raises(ValueError, match="does not contain a data CSV"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)

    # Header-only CSV
    with zipfile.ZipFile(tmp_path / "17100008-eng.zip", "w") as zf:
        zf.writestr(
            "17100008.csv",
            "REF_DATE,GEO,Components of population growth,SCALAR_FACTOR,VALUE\n",
        )
    with pytest.raises(ValueError, match="contains no REF_DATE rows"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)


def test_cli_rejects_low_dpi_and_invalid_period(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc_dpi:
        cli_main(
            [
                "--period",
                "2025/2026",
                "--dpi",
                "100",
                "--data-dir",
                str(DATA_DIR),
                "--output",
                str(tmp_path / "low.png"),
            ]
        )
    assert exc_dpi.value.code == 2
    assert "220" in capsys.readouterr().err

    with pytest.raises(SystemExit) as exc_period:
        cli_main(["--period", "2025/2027", "--data-dir", str(DATA_DIR)])
    assert exc_period.value.code == 2
    assert "Invalid period" in capsys.readouterr().err


def test_render_output_path_validation(tmp_path: Path) -> None:
    ds = load_demographic_balance("2025/2026", data_dir=DATA_DIR)
    with pytest.raises(ValueError, match="220"):
        render_demographic_chart(ds, tmp_path / "low.png", dpi=150)
    with pytest.raises(ValueError, match="is a directory"):
        render_demographic_chart(ds, tmp_path, dpi=220)
    with pytest.raises(ValueError, match="must end with '.png'"):
        render_demographic_chart(ds, tmp_path / "chart.pdf", dpi=220)
    # Extensionless path normalizes to .png and returned path exists
    saved = render_demographic_chart(ds, tmp_path / "no_ext_chart", dpi=220)
    assert saved.name == "no_ext_chart.png"
    assert saved.exists()


@pytest.mark.parametrize(
    ("period", "include_territories", "include_gross_churn"),
    [
        ("2025/2026", False, False),
        ("2025/2026", True, True),
        ("2019/2020", False, False),
        ("1985/1986", True, True),
        ("2003/2004", False, False),
    ],
)
@pytest.mark.parametrize("font_override", [None, "DejaVu Sans"])
def test_layout_no_bounding_box_overlaps(
    period: str,
    include_territories: bool,
    include_gross_churn: bool,
    font_override: str | None,
) -> None:
    """Prove fonts actually resolve and no text artists overlap or exceed canvas margins."""
    ds = load_demographic_balance(
        period=period,
        data_dir=DATA_DIR,
        include_territories=include_territories,
        include_gross_churn=include_gross_churn,
    )
    mono_override = "DejaVu Sans Mono" if font_override == "DejaVu Sans" else None
    fig, artists = _build_demographic_figure(
        ds, sans_font=font_override, mono_font=mono_override
    )
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()

    # Verify font selection actually binds to artists outside rc_context
    resolved_title_font = fm.findfont(artists["title"].get_fontproperties())
    chosen_sans = str(artists["chosen_sans"])
    if font_override == "DejaVu Sans":
        assert "DejaVuSans" in Path(resolved_title_font).name
    elif chosen_sans != "DejaVu Sans":
        assert "DejaVuSans" not in Path(resolved_title_font).name

    fig_w = fig.get_figwidth() * fig.dpi
    right_limit = float(artists["right_margin"]) * fig_w

    subtitle_bb = artists["subtitle"].get_window_extent(renderer)
    legend_bb = artists["legend"].get_window_extent(renderer)
    header_bbs = [h.get_window_extent(renderer) for h in artists["headers"]]
    label_bbs = [lbl.get_window_extent(renderer) for lbl in artists["row_labels"]]
    xlabel_bb = artists["xlabel"].get_window_extent(renderer)
    footer1_bb = artists["footer1"].get_window_extent(renderer)
    footer2_bb = artists["footer2"].get_window_extent(renderer)

    assert subtitle_bb.y0 > legend_bb.y1
    assert subtitle_bb.x1 <= right_limit
    for h_bb in header_bbs:
        assert legend_bb.y0 > h_bb.y1
    for lbl_bb in label_bbs:
        assert lbl_bb.x0 >= 0
    assert xlabel_bb.y0 > footer1_bb.y1
    assert footer1_bb.y0 > footer2_bb.y1
    assert footer1_bb.x1 <= right_limit
    assert footer2_bb.x1 <= right_limit


def test_render_high_dpi_png_preserves_rcparams(tmp_path: Path) -> None:
    before_family = list(matplotlib.rcParams["font.family"])
    ds = load_demographic_balance(
        period="2025/2026",
        data_dir=DATA_DIR,
        include_territories=True,
        include_gross_churn=True,
    )
    out = render_demographic_chart(ds, tmp_path / "chart.png", dpi=250)
    assert list(matplotlib.rcParams["font.family"]) == before_family
    assert out.exists() and out.stat().st_size > 50_000
    with Image.open(out) as im:
        dpi_x, dpi_y = im.info.get("dpi", (0, 0))
        assert dpi_x >= 249 and dpi_y >= 249
        assert im.width >= 3000


def test_cli_end_to_end_and_runtime_network_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_png = tmp_path / "cli_chart.png"
    rc = cli_main(
        [
            "--period",
            "2025/2026",
            "--include-territories",
            "--gross-churn",
            "--data-dir",
            str(DATA_DIR),
            "--output",
            str(out_png),
        ]
    )
    assert rc == 0
    assert out_png.exists()
    stdout = capsys.readouterr().out
    assert "Canada national total:" in stdout
    assert "Saved chart (250 DPI):" in stdout

    # Runtime network error returns exit code 1 cleanly to stderr (not argparse exit 2)
    with patch(
        "canpop.cli.load_demographic_balance",
        side_effect=urllib.error.URLError("network unreachable"),
    ):
        rc_err = cli_main(["--period", "2025/2026", "--data-dir", str(DATA_DIR)])
    assert rc_err == 1
    assert "network unreachable" in capsys.readouterr().err


def test_ensure_dataset_download_retry_and_cleanup(tmp_path: Path) -> None:
    # Build a tiny valid ZIP payload in memory
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("17100009.csv", "REF_DATE,GEO,VALUE\n2025-07-01,Alberta,5000000\n")
    valid_zip_bytes = buf.getvalue()

    calls = {"n": 0}

    def fake_urlopen(req, timeout=60):
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.URLError("transient 503")
        if calls["n"] == 2:
            raise http.client.IncompleteRead(b"partial")
        return io.BytesIO(valid_zip_bytes)

    with patch("canpop.data.urllib.request.urlopen", side_effect=fake_urlopen):
        path = ensure_dataset(
            "17100009", tmp_path, refresh=True, max_retries=3, retry_backoff_s=0.0
        )
    assert path.exists() and calls["n"] == 3
    assert not list(tmp_path.glob("*.tmp"))

    # Invalid downloaded payload cleans up temp file and raises ValueError
    with patch(
        "canpop.data.urllib.request.urlopen",
        return_value=io.BytesIO(b"<html>502 Bad Gateway</html>"),
    ):
        with pytest.raises(ValueError, match="not a valid ZIP archive"):
            ensure_dataset(
                "17100008", tmp_path, refresh=True, max_retries=1, retry_backoff_s=0.0
            )
    assert not list(tmp_path.glob("*.tmp"))
    assert not (tmp_path / "17100008-eng.zip").exists()


def test_reconciliation_mismatch_raises_value_error(tmp_path: Path) -> None:
    """Any unexplained discrepancy between Pop_End-Pop_Start and components must raise ValueError."""
    from canpop.data import PROVINCES

    comp_lines = ["REF_DATE,GEO,Components of population growth,SCALAR_FACTOR,VALUE"]
    pop_lines = ["REF_DATE,GEO,SCALAR_FACTOR,VALUE"]
    for p in PROVINCES:
        pop_lines.append(f"2025-07-01,{p},units,1000000")
        # Deliberately off by +500 for Alberta
        end_pop = 1001500 if p == "Alberta" else 1001000
        pop_lines.append(f"2026-07-01,{p},units,{end_pop}")
        comp_lines.append(f"2025/2026,{p},Births,units,2000")
        comp_lines.append(f"2025/2026,{p},Deaths,units,1000")
        comp_lines.append(f"2025/2026,{p},Immigrants,units,500")
        comp_lines.append(f"2025/2026,{p},Net emigration,units,500")
        comp_lines.append(f"2025/2026,{p},Net non-permanent residents,units,0")
        comp_lines.append(f"2025/2026,{p},Net interprovincial migration,units,0")

    with zipfile.ZipFile(tmp_path / "17100008-eng.zip", "w") as zf:
        zf.writestr("17100008.csv", "\n".join(comp_lines) + "\n")
    with zipfile.ZipFile(tmp_path / "17100009-eng.zip", "w") as zf:
        zf.writestr("17100009.csv", "\n".join(pop_lines) + "\n")

    with pytest.raises(ValueError, match="Component reconciliation failed.*Alberta"):
        load_demographic_balance("2025/2026", data_dir=tmp_path)


def test_duplicate_component_and_churn_rows_raise_value_error(tmp_path: Path) -> None:
    """Duplicate (GEO, component) or (GEO, In/Out-migrants) rows must raise ValueError."""
    from canpop.data import PROVINCES

    comp_lines = ["REF_DATE,GEO,Components of population growth,SCALAR_FACTOR,VALUE"]
    pop_lines = ["REF_DATE,GEO,SCALAR_FACTOR,VALUE"]
    churn_lines = ["REF_DATE,GEO,Interprovincial migrants,SCALAR_FACTOR,VALUE"]
    for p in PROVINCES:
        pop_lines.append(f"2025-07-01,{p},units,1000000")
        pop_lines.append(f"2026-07-01,{p},units,1001000")
        comp_lines.append(f"2025/2026,{p},Births,units,2000")
        comp_lines.append(f"2025/2026,{p},Deaths,units,1000")
        comp_lines.append(f"2025/2026,{p},Immigrants,units,500")
        comp_lines.append(f"2025/2026,{p},Net emigration,units,500")
        comp_lines.append(f"2025/2026,{p},Net non-permanent residents,units,0")
        comp_lines.append(f"2025/2026,{p},Net interprovincial migration,units,0")
        churn_lines.append(f"2025/2026,{p},In-migrants,units,1000")
        churn_lines.append(f"2025/2026,{p},Out-migrants,units,1000")

    with zipfile.ZipFile(tmp_path / "17100009-eng.zip", "w") as zf:
        zf.writestr("17100009.csv", "\n".join(pop_lines) + "\n")

    # Conflicting duplicate churn row in 17100021
    bad_churn = churn_lines + ["2025/2026,Alberta,In-migrants,units,99999"]
    with zipfile.ZipFile(tmp_path / "17100008-eng.zip", "w") as zf:
        zf.writestr("17100008.csv", "\n".join(comp_lines) + "\n")
    with zipfile.ZipFile(tmp_path / "17100021-eng.zip", "w") as zf:
        zf.writestr("17100021.csv", "\n".join(bad_churn) + "\n")

    with pytest.raises(ValueError, match="Duplicate.*17-10-0021-01"):
        load_demographic_balance("2025/2026", data_dir=tmp_path, include_gross_churn=True)

    # Conflicting duplicate component row in 17100008
    bad_comp = comp_lines + ["2025/2026,Alberta,Births,units,99999"]
    with zipfile.ZipFile(tmp_path / "17100008-eng.zip", "w") as zf:
        zf.writestr("17100008.csv", "\n".join(bad_comp) + "\n")
    with pytest.raises(ValueError, match="Duplicate.*17-10-0008-01"):
        load_demographic_balance("2025/2026", data_dir=tmp_path, include_gross_churn=False)
