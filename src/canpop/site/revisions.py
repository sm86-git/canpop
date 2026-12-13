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


def _index_balance(payload: dict) -> dict:
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("Unsupported balance schema version. Expected 1.")
    periods, by_period = payload.get("periods"), payload.get("by_period")
    if (not isinstance(periods, list) or not periods or not isinstance(by_period, dict)
            or any(not isinstance(period, str) for period in periods)
            or len(periods) != len(by_period) or set(periods) != set(by_period)):
        raise ValueError("Balance periods and by_period keys must agree and be nonempty.")

    indexed = {}
    for period in periods:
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


def _markdown(report: dict) -> str:
    lines = ["# Canpop data revisions", ""]
    if report["baseline"] is None:
        lines.extend(["First release. No previous bundle was selected.", ""])
    else:
        lines.extend([f'Baseline built at {report["baseline"]}.', ""])
    added = ", ".join(report["added_periods"]) or "None"
    lines.extend([f"New periods · {added}", f'Changed values · {len(report["changes"])}',
                  f'Changed source ZIP hashes · {len(report["sources"])}', ""])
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
            report = {"added_periods": sorted(current["periods"]), "changes": []}
        else:
            previous, previous_manifest = _load_bundle(args.previous, "baseline")
            report = compare_balance(previous, current)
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
