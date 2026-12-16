"""End-to-end static site build, JSON contract, payload budget, and asset verification tests."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from canpop.data import _read_statcan_csv as real_read_statcan_csv
from canpop.data import ensure_dataset as real_ensure_dataset
from canpop.datasets.alignment import resolve_secondary_year
from canpop.site.build import _load_core_frames, _parse_phases, build_site, export_balance_payload
from canpop.site.build import main as build_main

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
JS_TEST_SCRIPT = Path(__file__).resolve().parent / "js_frontend_test.mjs"


@pytest.fixture(scope="module")
def built_full_site(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, object]]:
    out_dir = tmp_path_factory.mktemp("full_site")
    manifest = build_site(
        data_dir=DATA_DIR,
        out_dir=out_dir,
        phases={1, 2, 3, 4},
        refresh=False,
        skip_pngs=False,
    )
    return out_dir, manifest


def test_build_site_all_phases_contract_and_payload_budget(
    built_full_site: tuple[Path, dict[str, object]],
) -> None:
    tmp_path, manifest = built_full_site

    assert manifest["latest_period"] >= "2025/2026"
    assert manifest["included_phases"] == [1, 2, 3, 4]
    # Total gzipped JSON payload must stay well under 600 KB budget
    assert int(manifest["total_json_gzip_bytes"]) < 600_000
    # Build provenance records SHA-256 hashes for all 17 StatCan ZIP archives
    source_zips = manifest["source_zips"]
    assert len(source_zips) == 17
    for meta in source_zips.values():
        assert len(str(meta["sha256"])) == 64
        assert int(meta["bytes"]) > 0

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
        "js/tab_signals.js",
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


def test_js_frontend_syntax_parity_and_renders(
    built_full_site: tuple[Path, dict[str, object]],
    tmp_path: Path,
) -> None:
    """Verify JS syntax, Python<->JS alignment parity vectors, and annual, rolling and quarterly panel renders."""
    node_bin = shutil.which("node")
    if not node_bin:
        if os.environ.get("CI"):
            pytest.fail("node is required in CI to run JS frontend verification.")
        pytest.skip("node is not installed; skipping JS syntax and frontend tests.")

    site_dir, _ = built_full_site
    for js_file in sorted((site_dir / "js").glob("*.js")):
        res = subprocess.run(
            [node_bin, "--check", str(js_file)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"JS syntax error in {js_file.name}: {res.stderr}"

    # Generate shared Python -> JS alignment parity vectors
    parity_cases = [
        ("2025/2026", [2015, 2020, 2024, 2025], "start_year", 2),
        ("2025/2026", [2015, 2020, 2024, 2025], "end_year", 2),
        ("2024/2025", [1982, 2024, 2025], "end_year", 2),
        ("2025/2026", [2015, 2020, 2023], "start_year", 2),
        ("2025/2026", [2015, 2020, 2022], "start_year", 2),
        ("2025/2026", [2015, 2020, 2024], "start_year", 0),
        ("1985/1986", [1991, 2025], "start_year", 2),
        ("2025/2026", [], "start_year", 2),
        ("2025/2026", [2020, 2023], "end_year", 3),
    ]
    vectors = [
        {
            "period": p,
            "years": yrs,
            "target_mode": mode,
            "max_lag": lag,
            "expected": resolve_secondary_year(p, yrs, mode, lag).to_dict(),
        }
        for p, yrs, mode, lag in parity_cases
    ]
    vectors_path = tmp_path / "alignment_vectors.json"
    vectors_path.write_text(json.dumps(vectors), encoding="utf-8")

    probe_res = subprocess.run(
        [node_bin, str(JS_TEST_SCRIPT), str(site_dir), str(vectors_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert probe_res.returncode == 0, f"JS frontend test failed:\n{probe_res.stderr}\n{probe_res.stdout}"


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


def test_build_site_refresh_deduplicates_table_17100009(tmp_path: Path) -> None:
    """With refresh=True across all 4 phases, Table 17-10-0009-01 is refreshed once, not twice."""
    refresh_calls: list[str] = []

    def tracking_ensure(table_id: str, data_dir: Path, refresh: bool = False, **kwargs):
        if refresh:
            refresh_calls.append(table_id)
        # Serve from local cache without hitting live StatCan during test
        return real_ensure_dataset(table_id, data_dir, refresh=False)

    with (
        patch("canpop.site.build.ensure_dataset", side_effect=tracking_ensure),
        patch("canpop.datasets.migration.ensure_dataset", side_effect=tracking_ensure),
        patch("canpop.datasets.economy.ensure_dataset", side_effect=tracking_ensure),
        patch("canpop.datasets.quarterly.ensure_dataset", side_effect=tracking_ensure),
        patch("canpop.datasets.social.ensure_dataset", side_effect=tracking_ensure),
    ):
        build_site(
            data_dir=DATA_DIR,
            out_dir=tmp_path / "dedup_site",
            phases={1, 2, 3, 4},
            refresh=True,
            skip_pngs=True,
        )

    assert refresh_calls.count("17100009") == 1
    assert len(refresh_calls) == len(set(refresh_calls)) == 17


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
    assert not (out_dir / "data/quarterly.json").exists()
    assert set(manifest["source_zips"].keys()) == {"17100008", "17100009", "17100021"}
    # Default build ships zero third-party analytics beacons
    assert "cloudflareinsights.com" not in (out_dir / "index.html").read_text(encoding="utf-8")

    # Opt-in Cloudflare token injects defer script cleanly; malformed token raises ValueError
    build_site(
        data_dir=DATA_DIR,
        out_dir=out_dir,
        phases={1},
        skip_pngs=True,
        cf_analytics_token="48c097c2caf44b86917de8e48c817e6f",
    )
    cf_html = (out_dir / "index.html").read_text(encoding="utf-8")
    assert '<script defer src="https://static.cloudflareinsights.com/beacon.min.js"' in cf_html
    assert "48c097c2caf44b86917de8e48c817e6f" in cf_html
    with pytest.raises(ValueError, match="Invalid Cloudflare Web Analytics token"):
        build_site(
            data_dir=DATA_DIR,
            out_dir=out_dir,
            phases={1},
            skip_pngs=True,
            cf_analytics_token="bad-token!",
        )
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


def test_only_previous_generated_downloads_are_cleaned(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    mine = downloads / "mine.png"
    mine.write_bytes(b"keep me")
    unrelated = downloads / "canadian_demographic_balance_1971_1972.png"
    unrelated.write_bytes(b"also mine")
    build_site(DATA_DIR, tmp_path, phases={1})
    build_site(DATA_DIR, tmp_path, phases={1}, skip_pngs=True)
    assert sorted(downloads.iterdir()) == [unrelated, mine]
    assert mine.read_bytes() == b"keep me"
    assert unrelated.read_bytes() == b"also mine"


def test_failed_render_keeps_last_bundle(tmp_path: Path) -> None:
    build_site(DATA_DIR, tmp_path, phases={1, 2}, cf_analytics_token="a" * 32)
    def snapshot():
        return {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    previous = snapshot()
    with patch("canpop.site.build.render_demographic_chart", side_effect=OSError("render failed")):
        with pytest.raises(OSError, match="render failed"):
            build_site(DATA_DIR, tmp_path, phases={1})
    assert snapshot() == previous


@pytest.mark.parametrize("fault", ["missing", "missing_zero", "offsetting", "missing_period"])
def test_build_rejects_bad_corridors(tmp_path: Path, fault: str) -> None:
    import zipfile

    for table in ("17100008", "17100009", "17100021", "17100121"):
        shutil.copy(DATA_DIR / f"{table}-eng.zip", tmp_path)
    name = "17100022-eng.zip"
    frame = real_read_statcan_csv(DATA_DIR / name, "17100022", ("VALUE",))
    period = frame["REF_DATE"] == "2025/2026"
    origin = frame["GEO"].str.split(",").str[0]
    dest = frame["Geography, province of destination"].str.split(",").str[0]
    forward = period & (origin == "Ontario") & (dest == "Alberta")
    reverse = period & (origin == "Alberta") & (dest == "Ontario")
    assert forward.sum() == reverse.sum() == 1
    if fault == "missing":
        frame = frame.loc[~forward]
    elif fault == "missing_zero":
        frame = frame.drop(frame.index[(frame["VALUE"] == 0) & (origin != dest)][0])
    elif fault == "missing_period":
        frame = frame.loc[~period]
    else:
        frame.loc[forward | reverse, "VALUE"] += 1000
    with zipfile.ZipFile(tmp_path / name, "w") as archive:
        archive.writestr("17100022.csv", frame.to_csv(index=False))
    with pytest.raises(ValueError, match="17-10-0022"):
        build_site(tmp_path, tmp_path / "site", phases={1, 2}, skip_pngs=True)


def test_build_refuses_to_overwrite_unowned_preview(tmp_path: Path) -> None:
    preview = tmp_path / "downloads" / "preview.png"
    preview.parent.mkdir()
    preview.write_bytes(b"user preview")
    with pytest.raises(FileExistsError, match="preview.png"):
        build_site(DATA_DIR, tmp_path, phases={1})
    assert preview.read_bytes() == b"user preview"


@pytest.mark.parametrize(("fault", "diagnostic"), [("mismatch", "births"), ("missing", "Canada")])
def test_national_mismatch_blocks_export(fault, diagnostic):
    components, population, churn = _load_core_frames(DATA_DIR)
    period = "2025/2026"
    national = (components["REF_DATE"] == period) & (components["GEO"] == "Canada")
    if fault == "missing":
        components = components.loc[~national]
    else:
        counts = components["Components of population growth"].isin(["Births", "Deaths"])
        components.loc[national & counts, "VALUE"] += 1
    with pytest.raises(ValueError, match=f"{period}.*{diagnostic}"):
        export_balance_payload(_frames=(components, population, churn))


def test_national_coverage_across_territory_split():
    balance = export_balance_payload(DATA_DIR)["by_period"]
    before = {row["geo"] for row in balance["1990/1991"]["rows"]}
    after = {row["geo"] for row in balance["1991/1992"]["rows"]}
    assert before - after == {"Northwest Territories including Nunavut"}
    assert after - before == {"Northwest Territories", "Nunavut"}
    assert len(before) == 12
    assert len(after) == 13


def test_quarterly_windows(built_full_site):
    directory, manifest = built_full_site
    data = json.loads((directory / manifest["files"]["quarterly"]["path"]).read_text())
    single = data["quarter"]
    rolling = data["rolling"]
    assert single["periods"][0] == "2021Q3"
    assert single["latest_period"] == rolling["latest_period"] >= "2026Q3"
    assert rolling["periods"] == single["periods"][3:]
    for i, key in enumerate(rolling["periods"]):
        window = rolling["by_period"][key]
        quarters = [single["by_period"][q] for q in single["periods"][i:i+4]]
        assert window["start"] == quarters[0]["start"]
        assert window["end"] == quarters[-1]["end"]
        assert len(window["rows"]) == 13
        assert window["canada"]["stock"] == quarters[-1]["canada"]["stock"]
        for field in ("births", "deaths", "tot", "npr", "intl", "in_m", "out_m"):
            assert window["canada"][field] == sum(q["canada"][field] for q in quarters)
        for row in window["rows"]:
            assert row["pop1"] - row["pop0"] == row["nat"] + row["inter"] + row["intl"]
            starts = [next(r for r in q["rows"] if r["geo"] == row["geo"]).get("starts")
                      for q in quarters]
            assert row.get("starts") == (sum(starts) if None not in starts else None)


def test_weekly_check_detects_changed_and_new_tables(built_full_site):
    import runpy

    directory, manifest = built_full_site
    check = runpy.run_path(str(JS_TEST_SCRIPT.parents[1] / "scripts/check-weekly.py"))["changed_tables"]
    baseline = dict(manifest["source_zips"])
    with patch.dict(check.__globals__, ensure_dataset=lambda table, path, refresh: path / f"{table}-eng.zip"):
        assert check(baseline, DATA_DIR) == []
        baseline["17100009"] = {"sha256": "outdated"}
        del baseline["17100040"]
        assert set(check(baseline, DATA_DIR)) == {"17100009", "17100040"}


def test_versioned_asset_graph(built_full_site):
    import re

    site, _ = built_full_site
    html = (site / "index.html").read_text()
    version = re.search(r'js/app\.js\?v=([a-f0-9]{16})"', html).group(1)
    assert f'css/style.css?v={version}"' in html
    for module in (site / "js").glob("*.js"):
        for path in re.findall(r'from ["\'](\./[^"\']+)["\']', module.read_text()):
            filename, _, query = path.partition("?")
            assert query == f"v={version}", (module.name, path)
            assert (module.parent / filename).is_file()


def test_weekly_download_failure_never_means_unchanged(tmp_path, monkeypatch):
    import runpy

    check = runpy.run_path(str(JS_TEST_SCRIPT.parents[1] / "scripts/check-weekly.py"))["changed_tables"]

    def offline(table, data_dir, refresh):
        assert refresh is True
        raise TimeoutError("StatCan unavailable")

    monkeypatch.setitem(check.__globals__, "ensure_dataset", offline)
    with pytest.raises(TimeoutError, match="StatCan unavailable"):
        check({}, tmp_path)


def test_quarterly_revision_accepts_reordering_and_reports_changes(built_full_site, tmp_path):
    from canpop.site.revisions import compare_secondary_bundles

    site, _ = built_full_site
    previous = site / "data"
    bundle = json.loads((previous / "quarterly.json").read_text())
    quarter = bundle["quarter"]
    key = quarter["latest_period"]
    quarter["by_period"][key]["rows"].reverse()
    quarter["flows"][key][0][2] += 1
    bundle["rolling"]["by_period"][key]["canada"]["stock"] += 1
    (tmp_path / "quarterly.json").write_text(json.dumps(bundle))
    for name in ("migration", "economy", "social"):
        shutil.copy(previous / f"{name}.json", tmp_path)
    summary = compare_secondary_bundles(previous, tmp_path)["quarterly.json"]
    assert summary["quarter"]["changed"] == 0
    assert summary["quarter_corridors"]["changed"] == 1
    assert summary["rolling"]["changed"] == 1
    assert summary["rolling_corridors"]["changed"] == 0


def test_population_status_follows_statcan_notes(tmp_path):
    import zipfile
    from canpop.site.build import _population_status

    archive = tmp_path / "17100009-eng.zip"
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("17100009_MetaData.csv",
                   '3,"Estimates are final intercensal from July 1, 2020 to April 1, 2021, '
                   'final postcensal from July 1, 2021 to July 1, 2023, updated postcensal '
                   'from October 1, 2023 to April 1, 2026 and preliminary postcensal from July 1, 2026."')
    status = _population_status(tmp_path, "2026-10-01")
    assert status["2021-04"] == status["2023-07"] == "final"
    assert status["2023-10"] == status["2026-04"] == "updated"
    assert status["2026-07"] == status["2026-10"] == "preliminary"
    assert "2027-01" not in status
    with zipfile.ZipFile(archive, "w") as z:
        z.writestr("17100009_MetaData.csv", '3,"Unknown estimate status"')
    assert _population_status(tmp_path, "2026-10-01") == {}
