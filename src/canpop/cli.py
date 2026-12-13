"""Command-line interface for generating Canadian Demographic Balance charts."""

from __future__ import annotations

import argparse
import http.client
import math
from pathlib import Path
import sys
import urllib.error

from canpop.chart import render_demographic_chart
from canpop.data import DemographicDataset, load_demographic_balance


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="canpop",
        description=(
            "Generate a 250+ DPI Canadian Demographic Balance "
            "diverging stacked bar chart from official Statistics Canada tables."
        ),
    )
    parser.add_argument(
        "--period",
        default="2025/2026",
        help="Annual July-to-July period in YYYY/YYYY format (default: 2025/2026).",
    )
    parser.add_argument(
        "--include-territories",
        action="store_true",
        help="Include Yukon, Northwest Territories, and Nunavut (13 jurisdictions).",
    )
    parser.add_argument(
        "--gross-churn",
        action="store_true",
        help="Enable Table 17-10-0021-01 and include the Gross Churn ratio column.",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=Path("data"),
        help="Directory for caching downloaded StatCan ZIP archives (default: ./data).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output PNG path (default: ./output/canadian_demographic_balance_<period>.png).",
    )
    parser.add_argument(
        "--dpi",
        type=int,
        default=250,
        help="Output PNG resolution in DPI (default: 250; must be >= 220).",
    )
    parser.add_argument(
        "--refresh",
        action="store_true",
        help="Force re-download of cached StatCan ZIP files.",
    )
    return parser


def _default_output_path(
    period: str, include_territories: bool, include_gross_churn: bool
) -> Path:
    slug = period.replace("/", "_")
    suffix = ""
    if include_territories:
        suffix += "_territories"
    if include_gross_churn:
        suffix += "_churn"
    return Path("output") / f"canadian_demographic_balance_{slug}{suffix}.png"


def _fmt_signed_int(val: int) -> str:
    if val > 0:
        return f"+{val:,d}"
    if val < 0:
        return f"-{abs(val):,d}"
    return "0"


def _fmt_signed_pct(val: float, signed_change: int) -> str:
    if signed_change > 0:
        return f"+{abs(val):.2f}%"
    if signed_change < 0:
        return f"-{abs(val):.2f}%"
    return "0.00%"


def print_reconciliation_table(dataset: DemographicDataset) -> None:
    """Print an aligned component reconciliation summary and residual check."""
    df = dataset.df
    header = (
        f"{'Rk':>2}  {'Geography':<25} {'Pop Start':>10} {'Pop End':>10} "
        f"{'Net Chg':>9} {'Interprov':>9} {'Intl+NPR':>9} {'Natural':>8} "
        f"{'Resid':>8} {'Diff':>5} {'Total%':>7}"
    )
    if dataset.include_gross_churn and "gross_churn_ratio" in df.columns:
        header += f" {'Churn':>7}"

    print(f"\nCanadian Demographic Balance — {dataset.period}")
    print("=" * len(header))
    print(header)
    print("-" * len(header))

    for _, r in df.iterrows():
        geo_label = str(r["label"]) if len(str(r["geo"])) > 25 else str(r["geo"])
        tot_chg = int(r["total_change"])
        line = (
            f"{int(r['rank']):02d}  {geo_label:<25} {int(r['pop_start']):>10,d} "
            f"{int(r['pop_end']):>10,d} {_fmt_signed_int(tot_chg):>9} "
            f"{_fmt_signed_int(int(r['interprovincial'])):>9} "
            f"{_fmt_signed_int(int(r['international'])):>9} "
            f"{_fmt_signed_int(int(r['natural_change'])):>8} "
            f"{_fmt_signed_int(int(r['implied_residual'])):>8} "
            f"{_fmt_signed_int(int(r['unexplained_diff'])):>5} "
            f"{_fmt_signed_pct(float(r['total_pct']), tot_chg):>7}"
        )
        if dataset.include_gross_churn and "gross_churn_ratio" in df.columns:
            churn = float(r["gross_churn_ratio"])
            if math.isnan(churn) or math.isinf(churn):
                churn_str = "—"
            elif churn >= 99.95:
                churn_str = f"{churn:,.0f}x"
            else:
                churn_str = f"{churn:.1f}x"
            line += f" {churn_str:>7}"
        print(line)

    max_unexplained = int(df["unexplained_diff"].abs().max())
    max_residual = int(df["implied_residual"].abs().max())
    print("-" * len(header))
    if dataset.canada_summary:
        ca = dataset.canada_summary
        ca_tot = int(ca["total_change"])
        print(
            f"Canada national total: Pop {int(ca['pop_start']):,d} -> {int(ca['pop_end']):,d} "
            f"({_fmt_signed_int(ca_tot)}, {_fmt_signed_pct(float(ca['total_pct']), ca_tot)}) | "
            f"Natural {_fmt_signed_int(int(ca['natural_change']))}, "
            f"Intl+NPR {_fmt_signed_int(int(ca['international']))}, "
            f"Interprov {_fmt_signed_int(int(ca['interprovincial']))}, "
            f"Residual {_fmt_signed_int(int(ca['implied_residual']))}"
        )
    print(
        f"Reconciliation check: max |Pop_End - Pop_Start - (Interprov + Natural + Intl + StatCan_Resid)| = {max_unexplained} "
        f"(max |implied_residual| = {max_residual})"
    )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.dpi < 220:
        parser.error("--dpi must be at least 220.")

    try:
        dataset = load_demographic_balance(
            period=args.period,
            data_dir=args.data_dir,
            include_territories=args.include_territories,
            include_gross_churn=args.gross_churn,
            refresh=args.refresh,
        )
    except ValueError as exc:
        parser.error(str(exc))
    except (OSError, urllib.error.URLError, http.client.HTTPException) as exc:
        print(f"canpop: error: {exc}", file=sys.stderr)
        return 1

    print_reconciliation_table(dataset)

    output_path = args.output or _default_output_path(
        dataset.period, args.include_territories, args.gross_churn
    )
    try:
        saved = render_demographic_chart(
            dataset, output_path=output_path, dpi=args.dpi
        )
    except ValueError as exc:
        parser.error(str(exc))
    except OSError as exc:
        print(f"canpop: error: {exc}", file=sys.stderr)
        return 1
    print(f"\nSaved chart ({args.dpi} DPI): {saved.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
