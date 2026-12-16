"""Compare published balance observations and StatCan source hashes."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path

from canpop.data import parse_period

NATIONAL_FIELDS = frozenset("pop0 pop1 tot births deaths nat intl imm emig npr resid tot_pct".split())
REGIONAL_FIELDS = NATIONAL_FIELDS | frozenset(
    "inter in_m out_m churn inter_pct intl_pct nat_pct resid_pct gross_pct".split()
)


def _index_balance(payload: dict, *, quarterly: bool = False) -> dict:
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported balance schema version. Expected 1.")
    periods, by_period = payload.get("periods"), payload.get("by_period")
    if (not isinstance(periods, list) or not periods or not isinstance(by_period, dict)
            or any(not isinstance(period, str) for period in periods)
            or len(periods) != len(by_period) or set(periods) != set(by_period)):
        raise ValueError("Balance periods and by_period keys must agree and be nonempty.")

    indexed = {}
    for period in periods:
        if quarterly:
            if not re.fullmatch(r"[0-9]{4}Q[1-4]", period):
                raise ValueError(f"Invalid quarter {period}.")
        else:
            parse_period(period)
        entry = by_period[period]
        if not isinstance(entry, dict) or not isinstance(entry.get("rows"), list) or not entry["rows"]:
            raise ValueError(f"{period} has no regional rows.")
        rows = {"Canada": entry.get("canada")}
        for row in entry["rows"]:
            geo = row.get("geo") if isinstance(row, dict) else None
            if not isinstance(geo, str) or not geo or geo in rows:
                raise ValueError(f"{period} has an invalid or duplicate geography: {geo!r}.")
            rows[geo] = row
        for geo, row in rows.items():
            if not isinstance(row, dict):
                raise ValueError(f"{period} is missing {geo}.")
            for field in NATIONAL_FIELDS if geo == "Canada" else REGIONAL_FIELDS:
                if field in row:
                    value = row[field]
                    if (type(value) is int or (type(value) is float and math.isfinite(value))
                            or (field == "churn" and value is None)):
                        continue
                raise ValueError(f"{period} {geo} has missing or invalid metric {field}.")
        indexed[period] = rows
    return indexed


def compare_balance(previous: dict, current: dict) -> dict:
    old, new = _index_balance(previous), _index_balance(current)
    removed = sorted(old.keys() - new.keys())
    if removed:
        raise ValueError(f"Previously published periods are missing: {', '.join(removed)}.")
    changes = []
    for period, old_rows in sorted(old.items()):
        new_rows = new[period]
        removed_geos = sorted(old_rows.keys() - new_rows.keys())
        if removed_geos:
            raise ValueError(f"{period} is missing previously published geographies: {', '.join(removed_geos)}.")
        for geo, row in sorted(old_rows.items()):
            fields = NATIONAL_FIELDS if geo == "Canada" else REGIONAL_FIELDS
            for field in sorted(fields):
                value = new_rows[geo][field]
                if value != row[field]:
                    changes.append(dict(period=period, geo=geo, field=field, old=row[field], new=value))
    return {"added_periods": sorted(new.keys() - old.keys()), "changes": changes}


def _load_bundle(directory: Path, label: str) -> tuple[dict, dict]:
    try:
        balance = json.loads((directory / "balance.json").read_text(encoding="utf-8"))
        index = _index_balance(balance)
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        if not isinstance(manifest, dict) or manifest.get("schema_version") != 1:
            raise ValueError("Unsupported manifest schema version. Expected 1.")
        if manifest.get("latest_period") != max(index):
            raise ValueError("Manifest and balance disagree on the latest period.")
        sources = manifest.get("source_zips")
        if not isinstance(sources, dict) or not sources or any(
            not re.fullmatch(r"[0-9]{8}", table) or not isinstance(meta, dict)
            or not isinstance(meta.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", meta["sha256"])
            for table, meta in sources.items()
        ):
            raise ValueError("Missing or invalid source ZIP hashes.")
        return balance, manifest
    except (ValueError, OSError) as exc:
        raise ValueError(f"Cannot read {label} bundle at {directory}: {exc}") from exc


SECONDARY_DATASETS: dict[str, tuple[tuple[str, str, str], ...]] = {
    "quarterly.json": (
        ("quarter", "quarter.periods", "quarter.by_period"),
        ("rolling", "rolling.periods", "rolling.by_period"),
        ("quarter_corridors", "quarter.periods", "quarter.flows"),
        ("rolling_corridors", "rolling.periods", "rolling.flows"),
    ),
    "migration.json": (
        ("corridors", "periods", "flows"),
        ("npr_permits", "npr_permits.dates", "npr_permits.by_geo"),
    ),
    "economy.json": (
        ("housing_starts", "housing_starts.periods", "housing_starts.by_period"),
        ("cpi", "cpi.years", "cpi.by_year"),
        ("gdp", "gdp.years", "gdp.by_year"),
        ("income", "income.years", "income.by_year"),
    ),
    "social.json": (
        ("age", "age.years", "age.by_year"),
        ("fertility", "fertility.years", "fertility.by_year"),
        ("crime", "crime.years", "crime.by_year"),
        ("health", "health.years", "health.by_year"),
    ),
}


def _nested_get(obj: dict, dotted: str) -> object:
    cur: object = obj
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            raise ValueError(f"Missing expected key {dotted!r}.")
        cur = cur[part]
    return cur


def _quarterly_index(window: dict) -> dict:
    """Compare observations by jurisdiction, independent of ranking order."""
    if not isinstance(window, dict):
        raise ValueError("Missing quarterly reporting window.")
    indexed = _index_balance({**window, "schema_version": 1}, quarterly=True)
    if (window["periods"] != sorted(indexed) or window.get("latest_period") != max(indexed)
            or not isinstance(window.get("flows"), dict) or set(window["flows"]) != set(indexed)):
        raise ValueError("Quarterly periods, latest period and corridors disagree.")
    for period, rows in indexed.items():
        if type(rows["Canada"].get("stock")) is not int:
            raise ValueError(f"Missing NPR stock for {period}.")
        for geo, row in rows.items():
            if "starts" in row and type(row["starts"]) is not int:
                raise ValueError(f"Invalid housing starts for {geo} {period}.")
    return indexed


def compare_secondary_bundles(previous_dir: Path, current_dir: Path) -> dict[str, dict[str, object]]:
    """Verify non-regression and summarize revisions across migration, economy, and social JSONs."""
    summary: dict[str, dict[str, object]] = {}
    for filename, specs in SECONDARY_DATASETS.items():
        prev_path = previous_dir / filename
        curr_path = current_dir / filename
        if not prev_path.exists() and not curr_path.exists():
            continue
        if prev_path.exists() and not curr_path.exists():
            raise ValueError(f"Previously published dataset {filename} is missing from current bundle.")
        if not prev_path.exists():
            continue
        try:
            prev_obj = json.loads(prev_path.read_text(encoding="utf-8"))
            curr_obj = json.loads(curr_path.read_text(encoding="utf-8"))
        except (ValueError, OSError) as exc:
            raise ValueError(f"Cannot read {filename}: {exc}") from exc
        if (
            not isinstance(prev_obj, dict)
            or not isinstance(curr_obj, dict)
            or prev_obj.get("schema_version") != 1
            or curr_obj.get("schema_version") != 1
        ):
            raise ValueError(f"Unsupported schema version in {filename}. Expected 1.")

        if filename == "quarterly.json":
            for mode in ("quarter", "rolling"):
                old = _quarterly_index(prev_obj.get(mode))
                new = _quarterly_index(curr_obj.get(mode))
                for period in old.keys() & new.keys():
                    for geo, row in old[period].items():
                        if geo not in new[period] or row.keys() - new[period][geo].keys():
                            raise ValueError(f"{mode} {period} lost coverage for {geo}.")
                # Keep the boundaries in the comparison but ignore row order.
                for obj, index in ((prev_obj, old), (curr_obj, new)):
                    for period, rows in index.items():
                        obj[mode]["by_period"][period]["rows"] = rows

        file_summary: dict[str, object] = {}
        for label, keys_path, data_path in specs:
            raw_old_keys = _nested_get(prev_obj, keys_path)
            raw_new_keys = _nested_get(curr_obj, keys_path)
            if not isinstance(raw_old_keys, list) or not isinstance(raw_new_keys, list):
                raise ValueError(f"{filename} ({label}) key list is invalid.")
            old_keys = [str(k) for k in raw_old_keys]
            new_keys = [str(k) for k in raw_new_keys]
            removed = sorted(set(old_keys) - set(new_keys))
            if removed:
                raise ValueError(
                    f"{filename} ({label}) is missing previously published period/year(s): "
                    f"{', '.join(removed[:5])}."
                )
            added = sorted(set(new_keys) - set(old_keys))
            old_data = _nested_get(prev_obj, data_path)
            new_data = _nested_get(curr_obj, data_path)
            if not isinstance(old_data, dict) or not isinstance(new_data, dict):
                raise ValueError(f"{filename} ({label}) data mapping is invalid.")
            changed = 0
            if label == "npr_permits":
                removed_geos = sorted(set(old_data.keys()) - set(new_data.keys()))
                if removed_geos:
                    raise ValueError(
                        f"{filename} ({label}) is missing previously published geographies: "
                        f"{', '.join(removed_geos)}."
                    )
                old_idx = {d: i for i, d in enumerate(old_keys)}
                new_idx = {d: i for i, d in enumerate(new_keys)}
                for geo, old_series in old_data.items():
                    new_series = new_data[geo]
                    if not isinstance(old_series, dict) or not isinstance(new_series, dict):
                        raise ValueError(f"{filename} ({label}) invalid series mapping for {geo!r}.")
                    for k, old_vals in old_series.items():
                        if k not in new_series or not isinstance(new_series[k], list):
                            raise ValueError(
                                f"{filename} ({label}) missing series {k!r} for {geo!r}."
                            )
                        new_vals = new_series[k]
                        if len(old_vals) != len(old_keys) or len(new_vals) != len(new_keys):
                            raise ValueError(
                                f"{filename} ({label}) series length mismatch for {geo!r}.{k}."
                            )
                        for d, oi in old_idx.items():
                            ni = new_idx[d]
                            if old_vals[oi] != new_vals[ni]:
                                changed += 1
            else:
                for key in old_keys:
                    if key not in new_data:
                        raise ValueError(
                            f"{filename} ({label}) missing data entry for {key!r}."
                        )
                    old_entry = old_data.get(key)
                    new_entry = new_data.get(key)
                    if isinstance(old_entry, dict):
                        if not isinstance(new_entry, dict):
                            raise ValueError(
                                f"{filename} ({label}) invalid mapping for {key!r}."
                            )
                        removed_geos = sorted(set(old_entry.keys()) - set(new_entry.keys()))
                        if removed_geos:
                            raise ValueError(
                                f"{filename} ({label}) {key} is missing previously published "
                                f"geographies: {', '.join(removed_geos)}."
                            )
                    if old_entry != new_entry:
                        changed += 1
            file_summary[label] = {"added": added, "changed": changed}
        summary[filename] = file_summary
    return summary


def _markdown(report: dict) -> str:
    lines = ["# Canpop data revisions", ""]
    if report["baseline"] is None:
        lines.extend(["First release. No previous bundle was selected.", ""])
    else:
        lines.extend([f'Baseline built at {report["baseline"]}.', ""])
    added = ", ".join(report["added_periods"]) or "None"
    sec_changed = sum(
        int(meta["changed"])
        for file_meta in report.get("secondary", {}).values()
        for meta in file_meta.values()
    )
    lines.extend([f"New periods · {added}", f'Changed values · {len(report["changes"])}',
                  f"Changed secondary periods/series · {sec_changed}",
                  f'Changed source ZIP hashes · {len(report["sources"])}', ""])
    quarterly = report.get("secondary", {}).get("quarterly.json", {})
    if quarterly:
        quarters = ", ".join(quarterly["quarter"]["added"]) or "None"
        lines.extend([f"New quarters · {quarters}", ""])
    for entry in report["sources"]:
        lines.append(f'- Table {entry["table"]}')
    for change in report["changes"][:10]:
        lines.append(f'- {change["period"]} {change["geo"]} {change["field"]} '
                     f'changed from {change["old"]} to {change["new"]}.')
    if len(report["changes"]) > 10:
        lines.append("- The JSON report lists every change.")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    baseline = parser.add_mutually_exclusive_group()
    baseline.add_argument("--previous", type=Path, help="Data directory of the previous release")
    baseline.add_argument("--first-release", action="store_true", help="Explicitly start without a baseline")
    parser.add_argument("--current", type=Path, required=True, help="Data directory of the current build")
    parser.add_argument("--out", type=Path, required=True, help="Directory for reports")
    args = parser.parse_args(argv)
    try:
        if args.previous is None and not args.first_release:
            raise ValueError("A baseline is required. Supply --previous or explicitly use --first-release.")
        current, manifest = _load_bundle(args.current, "current")
        if args.first_release:
            previous_manifest = {}
            report = {"added_periods": sorted(current["periods"]), "changes": [], "secondary": {}}
        else:
            previous, previous_manifest = _load_bundle(args.previous, "baseline")
            report = compare_balance(previous, current)
            report["secondary"] = compare_secondary_bundles(args.previous, args.current)
        old = {key: meta["sha256"] for key, meta in previous_manifest.get("source_zips", {}).items()}
        new = {key: meta["sha256"] for key, meta in manifest["source_zips"].items()}
        if old.keys() - new.keys():
            raise ValueError(f"Missing previously published source tables: {sorted(old.keys() - new.keys())}.")
        report.update(
            baseline=previous_manifest.get("built_at_utc"),
            current=manifest.get("built_at_utc"),
            sources=[dict(table=key, old=old.get(key), new=new[key])
                     for key in sorted(new) if old.get(key) != new[key]],
        )
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "revisions.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        (args.out / "revisions.md").write_text(_markdown(report), encoding="utf-8")
    except (ValueError, OSError) as exc:
        print(f"canpop revisions: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
