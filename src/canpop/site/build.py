"""Build the self-contained static multi-panel dashboard for GitHub Pages."""

from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
from functools import partial
import gzip
import hashlib
import http.client
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import urllib.error
import zipfile

import pandas as pd

from canpop.chart import render_demographic_chart
from canpop.data import (
    DISPLAY_NAMES,
    PROVINCES,
    TERRITORIES,
    TERRITORY_COMBINED,
    _build_demographic_balance_from_frames,
    _read_statcan_csv,
    ensure_dataset,
    parse_period,
)
from canpop.datasets.economy import _housing_quarters, export_economy_payload
from canpop.datasets.migration import export_migration_payload
from canpop.datasets.quarterly import TABLES, export_quarterly
from canpop.datasets.social import export_social_payload

STATIC_SRC_DIR = Path(__file__).resolve().parent / "static"
JULY_DATE_RE = re.compile(r"^(\d{4})-07(?:-01)?$")
PHASE_TABLES: dict[int, tuple[str, ...]] = {
    1: ("17100008", "17100009", "17100021"),
    2: ("17100022", "17100121", *TABLES),
    3: ("34100135", "18100005", "36100222", "11100190"),
    4: ("17100005", "13100418", "35100026", "13100905"),
}


def _population_status(data_dir: Path, last_reference: str) -> dict[str, str]:
    """Read the vintage of each quarter-end population from the table notes."""
    with zipfile.ZipFile(data_dir / "17100009-eng.zip") as archive:
        try:
            lines = archive.read("17100009_MetaData.csv").decode("utf-8-sig").splitlines()
        except KeyError:
            return {}
    date = r"((?:January|April|July|October) 1, [0-9]{4})"
    status = {}
    for row in csv.reader(lines):
        if len(row) != 2 or not row[1].startswith("Estimates are "):
            continue
        for label, start, end in re.findall(
            rf"(final|updated|preliminary) (?:intercensal|postcensal) from {date}"
            rf"(?: to {date}|(?=\.))", row[1]
        ):
            if not end and label != "preliminary":
                continue
            # The open-ended preliminary range ends at this archive's last reference date.
            last = end or last_reference
            for period in pd.date_range(start, last, freq="QS"):
                status[period.strftime("%Y-%m")] = label
    return status


def _collect_source_provenance(
    data_dir: Path, active_phases: set[int]
) -> dict[str, dict[str, object]]:
    """Record SHA-256 hashes, byte sizes, and mtimes of cached StatCan source ZIPs."""
    provenance: dict[str, dict[str, object]] = {}
    for phase in sorted(active_phases):
        for table_id in PHASE_TABLES[phase]:
            zip_path = data_dir / f"{table_id}-eng.zip"
            if not zip_path.exists():
                continue
            h = hashlib.sha256()
            with zip_path.open("rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    h.update(chunk)
            st = zip_path.stat()
            provenance[table_id] = {
                "file": zip_path.name,
                "bytes": st.st_size,
                "sha256": h.hexdigest(),
                "mtime_utc": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
            }
    return provenance


def _clean_float(val: object, digits: int = 3) -> float | None:
    if val is None:
        return None
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def _load_core_frames(
    data_dir: Path, refresh: bool = False
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Read Tables 17-10-0008, 17-10-0009, and 17-10-0021 once into memory."""
    zip_comp = ensure_dataset("17100008", data_dir, refresh=refresh)
    zip_pop = ensure_dataset("17100009", data_dir, refresh=refresh)
    zip_churn = ensure_dataset("17100021", data_dir, refresh=refresh)

    comp_df = _read_statcan_csv(
        zip_comp,
        "17100008",
        ("REF_DATE", "GEO", "Components of population growth", "SCALAR_FACTOR", "VALUE"),
    )
    pop_df = _read_statcan_csv(
        zip_pop, "17100009", ("REF_DATE", "GEO", "SCALAR_FACTOR", "VALUE")
    )
    churn_df = _read_statcan_csv(
        zip_churn,
        "17100021",
        ("REF_DATE", "GEO", "Interprovincial migrants", "SCALAR_FACTOR", "VALUE"),
    )
    return comp_df, pop_df, churn_df


def _available_periods_from_frames(
    comp_df: pd.DataFrame, pop_df: pd.DataFrame, churn_df: pd.DataFrame
) -> list[str]:
    """Compute periods with numeric observations across all three core tables (08 ∩ 09 ∩ 21)."""
    pop_valid = pop_df.loc[pd.to_numeric(pop_df["VALUE"], errors="coerce").notna()]
    pop_jul_years: set[int] = set()
    for d in pop_valid["REF_DATE"].dropna().unique():
        m = JULY_DATE_RE.match(str(d))
        if m:
            pop_jul_years.add(int(m.group(1)))

    churn_valid = churn_df.loc[pd.to_numeric(churn_df["VALUE"], errors="coerce").notna()]
    churn_periods = {str(p) for p in churn_valid["REF_DATE"].dropna().unique()}
    comp_valid = comp_df.loc[pd.to_numeric(comp_df["VALUE"], errors="coerce").notna()]
    valid: list[str] = []
    for p in sorted(comp_valid["REF_DATE"].dropna().unique().tolist()):
        s = str(p)
        try:
            y0, y1 = parse_period(s)
        except ValueError:
            continue
        norm = f"{y0:04d}/{y1:04d}"
        if y0 in pop_jul_years and y1 in pop_jul_years and norm in churn_periods:
            valid.append(norm)
    if not valid:
        raise ValueError("No complete demographic periods found across Tables 08, 09, and 21.")
    return valid


def _validate_national_totals(period: str, rows: list[dict], canada: dict | None) -> None:
    if canada is None:
        raise ValueError(f"{period} is missing Canada totals.")

    start, _ = parse_period(period)
    territories = TERRITORIES if start >= 1991 else ("Yukon", TERRITORY_COMBINED)
    expected_geos = set(PROVINCES + territories)
    actual_geos = {row["geo"] for row in rows}
    if actual_geos != expected_geos or len(rows) != len(expected_geos):
        raise ValueError(
            f"{period} has unexpected regional coverage: "
            f"missing {sorted(expected_geos - actual_geos)}, "
            f"extra {sorted(actual_geos - expected_geos)}."
        )

    for field in ("pop0", "pop1", "tot", "births", "deaths", "nat",
                  "imm", "emig", "npr", "intl", "resid", "inter"):
        regional_total = sum(row[field] for row in rows)
        national_total = 0 if field == "inter" else canada[field]
        if regional_total != national_total:
            raise ValueError(
                f"{period} {field} fails national reconciliation: "
                f"regional sum {regional_total}, expected {national_total}."
            )


def export_balance_payload(
    data_dir: Path | str = Path("data"),
    refresh: bool = False,
    _frames: tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame] | None = None,
) -> dict[str, object]:
    """Export all reconciled annual demographic periods (1971/1972–latest) for Tab 1."""
    data_path = Path(data_dir)
    comp_df, pop_df, churn_df = (
        _frames if _frames is not None else _load_core_frames(data_path, refresh=refresh)
    )
    periods = _available_periods_from_frames(comp_df, pop_df, churn_df)

    by_period: dict[str, dict[str, object]] = {}
    for period in periods:
        ds = _build_demographic_balance_from_frames(
            period=period,
            comp_df=comp_df,
            pop_df=pop_df,
            churn_df=churn_df,
            include_territories=True,
            include_gross_churn=True,
        )
        rows: list[dict[str, object]] = []
        for _, r in ds.df.iterrows():
            rows.append(
                {
                    "geo": str(r["geo"]),
                    "pop0": int(r["pop_start"]),
                    "pop1": int(r["pop_end"]),
                    "tot": int(r["total_change"]),
                    "births": int(r["births"]),
                    "deaths": int(r["deaths"]),
                    "nat": int(r["natural_change"]),
                    "inter": int(r["interprovincial"]),
                    "intl": int(r["international"]),
                    "imm": int(r["immigrants"]),
                    "emig": int(r["net_emigration"]),
                    "npr": int(r["net_npr"]),
                    "resid": int(r["residual_statcan"]),
                    "in_m": int(r["interprov_in"]),
                    "out_m": int(r["interprov_out"]),
                    "churn": _clean_float(r["gross_churn_ratio"], 2),
                    "tot_pct": _clean_float(r["total_pct"], 4),
                    "inter_pct": _clean_float(r["interprovincial_pct"], 4),
                    "intl_pct": _clean_float(r["international_pct"], 4),
                    "nat_pct": _clean_float(r["natural_pct"], 4),
                    "resid_pct": _clean_float(r["residual_pct"], 4),
                    "gross_pct": _clean_float(r["gross_migration_pct"], 3),
                }
            )

        ca = ds.canada_summary
        canada_entry = (
            {
                "pop0": int(ca["pop_start"]),
                "pop1": int(ca["pop_end"]),
                "tot": int(ca["total_change"]),
                "births": int(ca["births"]),
                "deaths": int(ca["deaths"]),
                "nat": int(ca["natural_change"]),
                "intl": int(ca["international"]),
                "imm": int(ca["immigrants"]),
                "emig": int(ca["net_emigration"]),
                "npr": int(ca["net_npr"]),
                "resid": int(ca["residual_statcan"]),
                "tot_pct": _clean_float(ca["total_pct"], 4),
            }
            if ca
            else None
        )
        _validate_national_totals(period, rows, canada_entry)
        by_period[period] = {"rows": rows, "canada": canada_entry}

    return {
        "schema_version": 1,
        "periods": periods,
        "latest_period": periods[-1],
        "provinces": list(PROVINCES),
        "territories": list(TERRITORIES) + [TERRITORY_COMBINED],
        "labels": dict(DISPLAY_NAMES),
        "by_period": by_period,
        "sources": {
            "components": "Table 17-10-0008-01",
            "population": "Table 17-10-0009-01",
            "interprov_churn": "Table 17-10-0021-01",
        },
    }


def _write_strict_json(path: Path, payload: dict[str, object]) -> tuple[int, int]:
    """Write compact strict JSON (forbidding NaN/Infinity) and return (raw_bytes, gz_bytes)."""
    text = json.dumps(payload, allow_nan=False, separators=(",", ":"))
    raw = text.encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    gz_size = len(gzip.compress(raw, compresslevel=9))
    return len(raw), gz_size


def _download_names(period: str) -> dict[str, str]:
    parse_period(period)
    stem = "canadian_demographic_balance_" + period.replace("/", "_")
    return {
        "provinces_png": f"downloads/{stem}.png",
        "preview_png": "downloads/preview.png",
        "territories_churn_png": f"downloads/{stem}_territories_churn.png",
    }


def _publish_site(stage: Path, out: Path, manifest: dict) -> None:
    """Publish only finished builds, preserving files outside the generated set."""
    manifest_name = "data/manifest.json"
    for folder in ("downloads", "data", "js", "css"):
        if (out / folder).is_symlink():
            raise ValueError(f"Refusing to publish through symlink: {out / folder}")

    owned = set()
    old_path = out / manifest_name
    if old_path.is_file():
        previous = json.loads(old_path.read_text(encoding="utf-8"))
        for key, name in _download_names(previous["latest_period"]).items():
            if previous.get("downloads", {}).get(key) == name:
                owned.add(name)

    new = set(manifest["downloads"].values())
    for name in new - owned:
        if (out / name).exists():
            raise FileExistsError(f"Refusing to overwrite untracked download: {out / name}")

    for src in stage.rglob("*"):
        if src.is_file() and src != stage / manifest_name:
            dest = out / src.relative_to(stage)
            dest.parent.mkdir(parents=True, exist_ok=True)
            src.replace(dest)
    (stage / manifest_name).replace(old_path)
    for name in owned - new:
        (out / name).unlink(missing_ok=True)
    for key in ("quarterly", "migration", "economy", "social"):
        if key not in manifest["files"]:
            (out / "data" / f"{key}.json").unlink(missing_ok=True)


def build_site(
    data_dir: Path | str = Path("data"),
    out_dir: Path | str = Path("site"),
    phases: set[int] | None = None,
    refresh: bool = False,
    skip_pngs: bool = False,
    cf_analytics_token: str | None = None,
) -> dict[str, object]:
    """Build the complete static GitHub Pages bundle in out_dir and return its manifest."""
    active_phases = {1, 2, 3, 4} if phases is None else set(phases)
    if 1 not in active_phases:
        raise ValueError("Phase 1 (core demographic balance) must always be included.")
    unknown = active_phases - {1, 2, 3, 4}
    if unknown:
        raise ValueError(f"Unsupported phase number(s): {sorted(unknown)}")

    output = Path(out_dir)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output, prefix=".canpop-") as tmp:
        stage = Path(tmp)
        manifest = _build_bundle(Path(data_dir), stage, active_phases, refresh, skip_pngs, cf_analytics_token)
        _publish_site(stage, output, manifest)
        return manifest


def _build_bundle(
    data_path: Path,
    out_path: Path,
    active_phases: set[int],
    refresh: bool,
    skip_pngs: bool,
    cf_analytics_token: str | None,
) -> dict[str, object]:

    # Copy static frontend assets (index.html, css/, js/)
    if not STATIC_SRC_DIR.exists():
        raise FileNotFoundError(
            f"Static frontend assets directory missing at {STATIC_SRC_DIR}."
        )
    shutil.copytree(
        STATIC_SRC_DIR,
        out_path,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(".DS_Store"),
    )

    # A returning browser can otherwise combine new controls with old event handlers.
    # Version the entire module graph together, including imports between JS files.
    modules = sorted((out_path / "js").glob("*.js"))
    stylesheet = out_path / "css/style.css"
    digest = hashlib.sha256()
    for asset in [stylesheet, *modules]:
        digest.update(asset.name.encode())
        digest.update(asset.read_bytes())
    version = digest.hexdigest()[:16]
    index_path = out_path / "index.html"
    html = index_path.read_text(encoding="utf-8")
    for url in ("./js/app.js", "./css/style.css"):
        html = html.replace(f'"{url}"', f'"{url}?v={version}"')
    index_path.write_text(html, encoding="utf-8")
    for module in modules:
        source = module.read_text(encoding="utf-8")
        for dependency in modules:
            url = f"./{dependency.name}"
            source = source.replace(f'from "{url}"', f'from "{url}?v={version}"')
        module.write_text(source, encoding="utf-8")

    # Inject optional Cloudflare Web Analytics beacon only when token is explicitly provided
    token = (cf_analytics_token or "").strip()
    if token:
        if not re.fullmatch(r"[0-9a-fA-F]{16,64}", token):
            raise ValueError("Invalid Cloudflare Web Analytics token format.")
        beacon = (
            "  <!-- Cloudflare Web Analytics -->\n"
            f'  <script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
            f'data-cf-beacon=\'{{"token": "{token}"}}\'></script>\n'
            "  <!-- End Cloudflare Web Analytics -->\n"
            "</body>"
        )
        index_path.write_text(html.replace("</body>", beacon, 1), encoding="utf-8")

    data_out = out_path / "data"
    data_out.mkdir(parents=True, exist_ok=True)

    files_meta: dict[str, dict[str, object]] = {}

    # Read core tables (08, 09, 21) exactly once for balance export and flagship PNGs
    core_frames = _load_core_frames(data_path, refresh=refresh)
    balance_payload = export_balance_payload(
        data_dir=data_path, refresh=False, _frames=core_frames
    )
    raw_b, gz_b = _write_strict_json(data_out / "balance.json", balance_payload)
    files_meta["balance"] = {"path": "data/balance.json", "bytes": raw_b, "gzip_bytes": gz_b}
    latest_period = str(balance_payload["latest_period"])

    phase_exporters = (
        (2, "migration", lambda: export_migration_payload(
            data_dir=data_path, refresh=refresh, churn_df=core_frames[2]
        )),
        (
            3,
            "economy",
            # 17100009 was already refreshed above when refresh=True; avoid duplicate download
            lambda: export_economy_payload(
                data_dir=data_path, refresh=refresh, refresh_pop=False
            ),
        ),
        (4, "social", lambda: export_social_payload(data_dir=data_path, refresh=refresh)),
    )
    for phase_num, key, exporter in phase_exporters:
        target_json = data_out / f"{key}.json"
        if phase_num in active_phases:
            payload = exporter()
            if key == "migration":
                migration = payload
            raw_sz, gz_sz = _write_strict_json(target_json, payload)
            files_meta[key] = {
                "path": f"data/{key}.json",
                "bytes": raw_sz,
                "gzip_bytes": gz_sz,
            }

    if 2 in active_phases:
        housing = _housing_quarters(data_path, False) if 3 in active_phases else None
        quarters = export_quarterly(data_path, refresh, core_frames[1], balance_payload, migration, housing)
        raw, gz = _write_strict_json(data_out / "quarterly.json", quarters)
        files_meta["quarterly"] = {"path": "data/quarterly.json", "bytes": raw, "gzip_bytes": gz}

    downloads_meta = {} if skip_pngs else _download_names(latest_period)
    if not skip_pngs:
        (out_path / "downloads").mkdir()
        comp_df, pop_df, churn_df = core_frames

        ds_prov = _build_demographic_balance_from_frames(
            period=latest_period,
            comp_df=comp_df,
            pop_df=pop_df,
            churn_df=None,
            include_territories=False,
            include_gross_churn=False,
        )
        prov_png = out_path / downloads_meta["provinces_png"]
        render_demographic_chart(ds_prov, prov_png, dpi=250)
        shutil.copy2(prov_png, out_path / downloads_meta["preview_png"])

        ds_terr = _build_demographic_balance_from_frames(
            period=latest_period,
            comp_df=comp_df,
            pop_df=pop_df,
            churn_df=churn_df,
            include_territories=True,
            include_gross_churn=True,
        )
        render_demographic_chart(ds_terr, out_path / downloads_meta["territories_churn_png"], dpi=250)

    total_gz = sum(int(v["gzip_bytes"]) for v in files_meta.values())
    source_zips = _collect_source_provenance(data_path, active_phases)
    manifest: dict[str, object] = {
        "schema_version": 1,
        "built_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_period": latest_period,
        "included_phases": sorted(active_phases),
        "files": files_meta,
        "total_json_gzip_bytes": total_gz,
        "source_zips": source_zips,
        "population_status": _population_status(data_path, core_frames[1]["REF_DATE"].max()),
        "downloads": downloads_meta,
    }
    _write_strict_json(data_out / "manifest.json", manifest)
    # Prevent GitHub Pages Jekyll processing from ignoring dot/underscore paths
    (out_path / ".nojekyll").write_text("", encoding="utf-8")
    return manifest


def _parse_phases(raw: str) -> set[int]:
    out: set[int] = set()
    for part in raw.split(","):
        p = part.strip()
        if not p:
            continue
        if "-" in p:
            pieces = p.split("-")
            if len(pieces) != 2 or not pieces[0].isdigit() or not pieces[1].isdigit():
                raise ValueError(f"Invalid phase range: {p!r}")
            lo, hi = int(pieces[0]), int(pieces[1])
            if lo > hi or lo < 1 or hi > 4:
                raise ValueError(
                    f"Invalid phase range {p!r}: expected ascending range within 1–4."
                )
            out.update(range(lo, hi + 1))
        else:
            if not p.isdigit():
                raise ValueError(f"Invalid phase number: {p!r}")
            val = int(p)
            if val < 1 or val > 4:
                raise ValueError(f"Unsupported phase number(s): {[val]}")
            out.add(val)
    if not out:
        raise ValueError("No phases specified.")
    return out


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="canpop-build-site",
        description="Build the static GitHub Pages Canadian Demographic Dashboard.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Directory for cached StatCan ZIP archives (default: ./data).",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path("site"),
        help="Output static site directory (default: ./site).",
    )
    parser.add_argument(
        "--phases",
        default="1-4",
        help="Comma/range list of phases to build (default: 1-4; e.g., '1' or '1,2').",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Force re-download of StatCan ZIPs before building.",
    )
    parser.add_argument(
        "--skip-pngs",
        action="store_true",
        help="Skip rendering flagship 250 DPI print PNG downloads.",
    )
    parser.add_argument(
        "--cf-analytics-token",
        default=None,
        help="Optional Cloudflare Web Analytics token (defaults to CANPOP_CF_ANALYTICS_TOKEN env var).",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Start a local HTTP preview server after building.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port for local --serve preview (default: 8000).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.serve and not (1 <= args.port <= 65535):
        parser.error(f"--port must be between 1 and 65535 (got {args.port}).")

    try:
        phases = _parse_phases(args.phases)
    except ValueError as exc:
        parser.error(str(exc))

    cf_token = (
        args.cf_analytics_token
        if args.cf_analytics_token is not None
        else os.environ.get("CANPOP_CF_ANALYTICS_TOKEN")
    )
    try:
        manifest = build_site(
            data_dir=args.data_dir,
            out_dir=args.out_dir,
            phases=phases,
            refresh=args.refresh,
            skip_pngs=args.skip_pngs,
            cf_analytics_token=cf_token,
        )
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, urllib.error.URLError, http.client.HTTPException) as exc:
        print(f"canpop-build-site: error: {exc}", file=sys.stderr)
        return 1

    print(f"Built static site in: {args.out_dir.resolve()}")
    print(f"Latest period: {manifest['latest_period']} | Phases: {manifest['included_phases']}")
    for key, meta in manifest["files"].items():
        print(
            f"  data/{key}.json: {meta['bytes'] / 1024:.1f} KB raw "
            f"({meta['gzip_bytes'] / 1024:.1f} KB gzip)"
        )
    print(f"Total JSON payload: {manifest['total_json_gzip_bytes'] / 1024:.1f} KB gzipped")

    if args.serve:
        handler = partial(SimpleHTTPRequestHandler, directory=str(args.out_dir.resolve()))
        try:
            server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
        except OSError as exc:
            print(
                f"canpop-build-site: error: could not bind preview server on 127.0.0.1:{args.port}: {exc}",
                file=sys.stderr,
            )
            return 1
        print(f"\nServing preview at http://127.0.0.1:{args.port}/ (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped preview server.")
        finally:
            server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
