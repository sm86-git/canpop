"""End-to-end static site build, JSON contract, payload budget, and asset verification tests."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from canpop.data import _read_statcan_csv as real_read_statcan_csv
from canpop.site.build import _parse_phases, build_site, main as build_main

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_build_site_all_phases_contract_and_payload_budget(tmp_path: Path) -> None:
    manifest = build_site(
        data_dir=DATA_DIR,
        out_dir=tmp_path,
        phases={1, 2, 3, 4},
        refresh=False,
        skip_pngs=False,
    )

    assert manifest["latest_period"] >= "2025/2026"
    assert manifest["included_phases"] == [1, 2, 3, 4]
    # Total gzipped JSON payload must stay well under 600 KB budget
    assert int(manifest["total_json_gzip_bytes"]) < 600_000

    # Required static assets exist
    for rel in (
        "index.html",
        ".nojekyll",
        "css/style.css",
        "js/app.js",
        "js/theme.js",
        "js/tab_balance.js",
        "js/tab_migration.js",
        "js/tab_economy.js",
        "js/tab_social.js",
        "data/manifest.json",
        "data/balance.json",
        "data/migration.json",
        "data/economy.json",
        "data/social.json",
    ):
        assert (tmp_path / rel).exists(), f"Missing built site asset: {rel}"

    # Verify balance.json exact reconciliation across all published periods
    bal = json.loads((tmp_path / "data/balance.json").read_text(encoding="utf-8"))
    assert len(bal["periods"]) >= 55
    assert manifest["latest_period"] == bal["periods"][-1]
    for period, pdata in bal["by_period"].items():
        for row in pdata["rows"]:
            reconstructed = row["inter"] + row["intl"] + row["nat"] + row["resid"]
            assert reconstructed == row["tot"], f"Mismatch in {period} {row['geo']}"

    # Verify flagship 250 DPI PNG downloads exist and meet DPI floor
    for dl_key, dl_rel in manifest["downloads"].items():
        png_path = tmp_path / dl_rel
        assert png_path.exists(), f"Missing download PNG {dl_key}: {dl_rel}"
        with Image.open(png_path) as im:
            dpi_x, dpi_y = im.info.get("dpi", (0, 0))
            assert dpi_x >= 249 and dpi_y >= 249

    # Optional JS syntax + unit behavior checks when node is available
    node_bin = shutil.which("node")
    if node_bin:
        for js_file in sorted((tmp_path / "js").glob("*.js")):
            res = subprocess.run(
                [node_bin, "--check", str(js_file)],
                capture_output=True,
                text=True,
                check=False,
            )
            assert res.returncode == 0, f"JS syntax error in {js_file.name}: {res.stderr}"

        theme_uri = (tmp_path / "js/theme.js").resolve().as_uri()
        js_probe = f"""
import {{ resolveSecondaryYear, clampJumpPeriod, formatYearRange, mountPlot, fmtFixed }} from '{theme_uri}';
const periods = ['1971/1972', '1985/1986', '2024/2025', '2025/2026'];
if (clampJumpPeriod(2026, periods) !== '2025/2026') throw new Error('clampJumpPeriod failed for 2026');
if (clampJumpPeriod(2024, periods) !== '2024/2025') throw new Error('clampJumpPeriod failed for exact');
if (clampJumpPeriod(null, periods) !== null) throw new Error('clampJumpPeriod failed for null');
const rEmpty = resolveSecondaryYear('2025/2026', [], 'start_year', 2);
if (formatYearRange(rEmpty).includes('null')) throw new Error('formatYearRange printed null');
if (fmtFixed(null, 1, '%') !== '—') throw new Error('fmtFixed null failed');
let removed = 0, reacted = 0;
globalThis.window = {{ Plotly: {{ react: () => {{ reacted++; }} }} }};
const el = {{ querySelectorAll: (s) => s === '.empty-state' ? [{{ remove: () => {{ removed++; }} }}] : [] }};
mountPlot(el, [], {{}});
if (removed !== 1 || reacted !== 1) throw new Error('mountPlot empty-state cleanup failed');
"""
        probe_res = subprocess.run(
            [node_bin, "--input-type=module", "-e", js_probe],
            capture_output=True,
            text=True,
            check=False,
        )
        assert probe_res.returncode == 0, f"JS probe failed: {probe_res.stderr}"


def test_build_site_single_pass_core_reads_and_cli_main(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    read_counts: dict[str, int] = {}

    def counting_read(zip_path, table_id, required_columns):
        read_counts[table_id] = read_counts.get(table_id, 0) + 1
        return real_read_statcan_csv(zip_path, table_id, required_columns)

    with patch("canpop.site.build._read_statcan_csv", side_effect=counting_read):
        rc = build_main(
            [
                "--phases",
                "1",
                "--skip-pngs",
                "--data-dir",
                str(DATA_DIR),
                "--out-dir",
                str(tmp_path / "cli_site"),
            ]
        )
    assert rc == 0
    assert read_counts == {"17100008": 1, "17100009": 1, "17100021": 1}
    assert "Total JSON payload:" in capsys.readouterr().out

    # Invalid --port fails fast before building
    with pytest.raises(SystemExit) as exc_port:
        build_main(
            [
                "--phases",
                "1",
                "--serve",
                "--port",
                "99999",
                "--data-dir",
                str(DATA_DIR),
                "--out-dir",
                str(tmp_path / "never_built"),
            ]
        )
    assert exc_port.value.code == 2
    assert not (tmp_path / "never_built").exists()


def test_build_site_cleans_stale_files_and_validates_phases(tmp_path: Path) -> None:
    out_dir = tmp_path / "site_out"
    # First build all 4 phases with PNGs
    build_site(data_dir=DATA_DIR, out_dir=out_dir, phases={1, 2, 3, 4}, skip_pngs=False)
    assert (out_dir / "data/migration.json").exists()
    assert list((out_dir / "downloads").glob("*.png"))

    # Rebuild phase 1 only with skip_pngs=True -> stale JSONs and PNGs must be removed
    manifest = build_site(data_dir=DATA_DIR, out_dir=out_dir, phases={1}, skip_pngs=True)
    assert manifest["included_phases"] == [1]
    assert set(manifest["files"].keys()) == {"balance"}
    assert (out_dir / "data/balance.json").exists()
    assert not (out_dir / "data/migration.json").exists()
    assert not (out_dir / "data/economy.json").exists()
    assert not (out_dir / "data/social.json").exists()
    assert not list((out_dir / "downloads").glob("*.png"))

    with pytest.raises(ValueError, match="Phase 1"):
        build_site(data_dir=DATA_DIR, out_dir=tmp_path / "bad", phases={2})
    with pytest.raises(ValueError, match="Unsupported phase"):
        build_site(data_dir=DATA_DIR, out_dir=tmp_path / "bad2", phases={1, 9})
    for bad_spec in ("4-1", "1,4-2", "1-100000000", "abc", ""):
        with pytest.raises(ValueError):
            _parse_phases(bad_spec)
