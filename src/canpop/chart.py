"""Publication-grade diverging stacked bar chart for Canadian Demographic Balance."""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
import matplotlib.font_manager as fm
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from canpop.data import DemographicDataset, PROVINCES, TERRITORY_COMBINED

# Editorial visual palette
BG_COLOR = "#F7F3EB"
COLOR_INTERPROV = "#C87D44"  # Terracotta orange
COLOR_INTL = "#3B86A8"       # Steel teal
COLOR_NATURAL = "#7A5A9E"    # Muted purple
COLOR_RESIDUAL = "#9A9892"   # Warm neutral gray (historical intercensal residuals only)

COLOR_TEXT_PRIMARY = "#1B222A"
COLOR_TEXT_SECONDARY = "#4D5257"
COLOR_TEXT_MUTED = "#686C70"
COLOR_NEGATIVE = "#9E3B2B"
COLOR_ZERO_LINE = "#24282E"
COLOR_BAR_EDGE = "#2B2E33"
COLOR_GRID = "#DDD5C6"
COLOR_ROW_LINE = "#EAE3D5"
COLOR_DIAMOND = "#181C21"


def _pick_font(candidates: list[str], fallback: str) -> str:
    available = {f.name for f in fm.fontManager.ttflist}
    for name in candidates:
        if name in available:
            return name
    return fallback


def _choose_tick_step(span: float) -> float:
    if span <= 1.4:
        return 0.25
    if span <= 3.6:
        return 0.5
    if span <= 7.5:
        return 1.0
    if span <= 15.0:
        return 2.0
    if span <= 35.0:
        return 5.0
    return 10.0


def _format_signed_int(val: int) -> str:
    if val > 0:
        return f"+{val:,d}"
    if val < 0:
        return f"−{abs(val):,d}"
    return "0"


def _format_signed_pct(
    val: float, decimals: int = 2, signed_change: int | None = None
) -> str:
    if signed_change is not None:
        if signed_change < 0:
            return f"−{abs(val):.{decimals}f}%"
        if signed_change > 0:
            return f"+{abs(val):.{decimals}f}%"
        return f"{0.0:.{decimals}f}%"
    if val < 0:
        return f"−{abs(val):.{decimals}f}%"
    if val > 0:
        return f"+{val:.{decimals}f}%"
    return f"{0.0:.{decimals}f}%"


def _format_tick_pct(val: float) -> str:
    if abs(val) < 1e-9:
        return "0.0%"
    if val > 0:
        return f"+{val:.1f}%" if abs(val * 10 - round(val * 10)) < 1e-6 else f"+{val:.2f}%"
    return f"−{abs(val):.1f}%" if abs(val * 10 - round(val * 10)) < 1e-6 else f"−{abs(val):.2f}%"


def _format_territory_note(dataset: DemographicDataset) -> str:
    if not dataset.include_territories:
        return "Territories excluded."
    province_set = set(PROVINCES)
    territory_labels: list[str] = []
    for geo in dataset.df["geo"].tolist():
        if geo in province_set:
            continue
        if geo == TERRITORY_COMBINED:
            territory_labels.append("Northwest Territories (incl. Nunavut)")
        else:
            territory_labels.append(str(geo))
    # Preserve canonical territorial ordering in prose
    order = {
        "Yukon": 0,
        "Northwest Territories": 1,
        "Nunavut": 2,
        "Northwest Territories (incl. Nunavut)": 3,
    }
    territory_labels.sort(key=lambda name: order.get(name, 99))
    if not territory_labels:
        return "No territory data available for this period."
    if len(territory_labels) == 1:
        return f"Includes {territory_labels[0]}."
    if len(territory_labels) == 2:
        return f"Includes {territory_labels[0]} and {territory_labels[1]}."
    return f"Includes {', '.join(territory_labels[:-1])}, and {territory_labels[-1]}."


def _format_churn_ratio(val: float) -> str:
    if math.isnan(val) or math.isinf(val):
        return "—"
    if val >= 99.95:
        return f"{val:,.0f}×"
    return f"{val:.1f}×"


def _build_demographic_figure(
    dataset: DemographicDataset,
    sans_font: str | None = None,
    mono_font: str | None = None,
) -> tuple[Figure, dict[str, object]]:
    """Build the OO Matplotlib Figure and return it along with key layout artists."""
    df = dataset.df.reset_index(drop=True)
    if df.empty:
        raise ValueError("Cannot render chart for an empty dataset.")

    chosen_sans = sans_font or _pick_font(
        ["Avenir Next", "Helvetica Neue", "Inter", "DejaVu Sans"],
        fallback="DejaVu Sans",
    )
    chosen_mono = mono_font or _pick_font(
        ["Menlo", "SF Mono", "DejaVu Sans Mono"],
        fallback="DejaVu Sans Mono",
    )
    sans_stack = [chosen_sans, "DejaVu Sans"] if chosen_sans != "DejaVu Sans" else ["DejaVu Sans"]
    mono_stack = [chosen_mono, "DejaVu Sans Mono"] if chosen_mono != "DejaVu Sans Mono" else ["DejaVu Sans Mono"]

    rc_overrides = {
        "font.family": "sans-serif",
        "font.sans-serif": sans_stack,
        "axes.edgecolor": BG_COLOR,
        "figure.facecolor": BG_COLOR,
        "axes.facecolor": BG_COLOR,
        "savefig.facecolor": BG_COLOR,
    }

    with matplotlib.rc_context(rc_overrides):
        n_rows = len(df)
        has_residual = bool((df["residual_statcan"].abs() > 0).any())
        show_churn = dataset.include_gross_churn and "gross_churn_ratio" in df.columns

        # Figure sizing scales cleanly with row count, legend rows, and optional 5th column
        fig_width = 15.2 if show_churn else 14.0
        extra_header_in = 0.35 if has_residual else 0.0
        fig_height = max(7.9 + extra_header_in, 2.95 + extra_header_in + 0.52 * n_rows)

        fig = Figure(figsize=(fig_width, fig_height), facecolor=BG_COLOR)
        FigureCanvasAgg(fig)

        # Explicit layout regions guarantee zero overlap between bars, labels, legend, and table
        left_margin = 0.195
        right_margin = 0.970
        table_width = 0.365 if show_churn else 0.305
        gutter = 0.024
        chart_right = right_margin - table_width - gutter
        chart_left = left_margin
        chart_width = chart_right - chart_left

        # Reserve extra headroom when 5-item legend wraps to 2 rows
        top_plot = 0.715 if has_residual else 0.750
        bottom_plot = 0.172
        plot_height = top_plot - bottom_plot

        ax_chart = fig.add_axes([chart_left, bottom_plot, chart_width, plot_height])
        ax_table = fig.add_axes(
            [chart_right + gutter, bottom_plot, table_width, plot_height]
        )

        for ax in (ax_chart, ax_table):
            ax.set_facecolor(BG_COLOR)
            for spine in ax.spines.values():
                spine.set_visible(False)

        y_positions = list(range(n_rows))
        bar_height = 0.56

        components = [
            ("interprovincial_pct", COLOR_INTERPROV, "Net interprovincial migration"),
            ("international_pct", COLOR_INTL, "Net international migration (incl. NPRs)"),
            ("natural_pct", COLOR_NATURAL, "Natural change (births − deaths)"),
        ]
        if has_residual:
            components.append(("residual_pct", COLOR_RESIDUAL, "Statistical residual"))

        # Compute exact positive & negative extents for each row and overall axis bounds
        row_pos_max = []
        row_neg_min = []

        for idx, row in df.iterrows():
            pos_cursor = 0.0
            neg_cursor = 0.0
            for col, color, _ in components:
                val = float(row[col])
                if abs(val) < 1e-12:
                    continue
                if val > 0:
                    ax_chart.barh(
                        idx,
                        val,
                        left=pos_cursor,
                        height=bar_height,
                        color=color,
                        edgecolor=COLOR_BAR_EDGE,
                        linewidth=0.75,
                        zorder=3,
                    )
                    pos_cursor += val
                else:
                    ax_chart.barh(
                        idx,
                        val,
                        left=neg_cursor,
                        height=bar_height,
                        color=color,
                        edgecolor=COLOR_BAR_EDGE,
                        linewidth=0.75,
                        zorder=3,
                    )
                    neg_cursor += val
            row_pos_max.append(pos_cursor)
            row_neg_min.append(neg_cursor)

        # Plot dark diamond markers at exact Total Net Change %
        ax_chart.scatter(
            df["total_pct"],
            y_positions,
            marker="D",
            s=44,
            color=COLOR_DIAMOND,
            edgecolors=BG_COLOR,
            linewidths=0.85,
            zorder=5,
        )

        # Compute balanced x-axis ticks and padding
        min_x_data = min(0.0, min(row_neg_min), float(df["total_pct"].min()))
        max_x_data = max(0.0, max(row_pos_max), float(df["total_pct"].max()))
        span = max(0.5, max_x_data - min_x_data)
        step = _choose_tick_step(span)

        pad_left = max(0.08, span * 0.06)
        pad_right = max(0.10, span * 0.07)
        x_min = min_x_data - pad_left
        x_max = max_x_data + pad_right

        first_tick = math.ceil((x_min + 1e-9) / step) * step
        last_tick = math.floor((x_max - 1e-9) / step) * step
        ticks = []
        t = first_tick
        while t <= last_tick + 1e-9:
            ticks.append(round(t, 6))
            t += step
        if 0.0 not in ticks:
            ticks.append(0.0)
            ticks.sort()

        ax_chart.set_xlim(x_min, x_max)
        ax_chart.set_ylim(n_rows - 0.52, -0.52)
        ax_table.set_xlim(0.0, 1.0)
        ax_table.set_ylim(n_rows - 0.52, -0.52)

        # Subtle row guide hairlines across both chart and table
        for idx in range(n_rows):
            ax_chart.axhline(
                idx + 0.5,
                color=COLOR_ROW_LINE,
                linewidth=0.65,
                zorder=1,
                clip_on=True,
            )
            ax_table.axhline(
                idx + 0.5,
                color=COLOR_ROW_LINE,
                linewidth=0.65,
                zorder=1,
                clip_on=True,
            )

        # Vertical dashed gridlines + bold 0.0% baseline
        for tick in ticks:
            if abs(tick) < 1e-9:
                continue
            ax_chart.axvline(
                tick,
                color=COLOR_GRID,
                linestyle=(0, (3, 3)),
                linewidth=0.8,
                zorder=1,
            )
        ax_chart.axvline(0.0, color=COLOR_ZERO_LINE, linewidth=1.2, zorder=4)

        ax_chart.set_xticks(ticks)
        ax_chart.set_xticklabels(
            [_format_tick_pct(t) for t in ticks],
            fontsize=9.5,
            color=COLOR_TEXT_SECONDARY,
            fontfamily=mono_stack,
        )
        ax_chart.tick_params(
            axis="x",
            which="both",
            length=4,
            width=0.8,
            color=COLOR_TEXT_MUTED,
            pad=5,
        )
        ax_chart.set_yticks([])
        ax_table.set_xticks([])
        ax_table.set_yticks([])

        # Left-side ranked province labels (tight right-aligned '01  Alberta' style)
        row_label_artists = []
        for idx, row in df.iterrows():
            rank_str = f"{int(row['rank']):02d}"
            name_str = str(row["label"])
            lbl = ax_chart.text(
                -0.022,
                idx,
                f"{rank_str}  {name_str}",
                transform=ax_chart.get_yaxis_transform(),
                ha="right",
                va="center",
                fontsize=10.4,
                color=COLOR_TEXT_PRIMARY,
                fontfamily=sans_stack,
                fontweight="normal",
            )
            row_label_artists.append(lbl)

        # X-axis caption directly under ticks
        xlabel_artist = ax_chart.set_xlabel(
            f"Contribution as % of July 1, {dataset.start_year} population",
            fontsize=9.2,
            color=COLOR_TEXT_SECONDARY,
            fontfamily=sans_stack,
            labelpad=10,
        )

        # Right-hand tabular columns (headers anchored in axes-fraction coordinates)
        if show_churn:
            col_x = {
                "births": 0.17,
                "deaths": 0.36,
                "net": 0.59,
                "total_pct": 0.79,
                "churn": 0.99,
            }
            headers = [
                ("births", "Births"),
                ("deaths", "Deaths"),
                ("net", "Net Change"),
                ("total_pct", "Total %"),
                ("churn", "Gross Churn"),
            ]
        else:
            col_x = {
                "births": 0.21,
                "deaths": 0.44,
                "net": 0.72,
                "total_pct": 0.99,
            }
            headers = [
                ("births", "Births"),
                ("deaths", "Deaths"),
                ("net", "Net Change"),
                ("total_pct", "Total %"),
            ]

        header_artists = []
        for key, title in headers:
            hdr = ax_table.text(
                col_x[key],
                1.022,
                title,
                transform=ax_table.transAxes,
                ha="right",
                va="bottom",
                fontsize=9.3,
                fontfamily=sans_stack,
                fontweight="bold",
                color=COLOR_TEXT_PRIMARY,
                clip_on=False,
            )
            header_artists.append(hdr)
        # Crisp rule under column headers (axes-fraction invariant across row counts)
        ax_table.plot(
            [0.01, 1.0],
            [1.004, 1.004],
            transform=ax_table.transAxes,
            color="#BDB5A5",
            linewidth=0.9,
            clip_on=False,
        )

        for idx, row in df.iterrows():
            births_s = f"{int(row['births']):,d}"
            deaths_s = f"{int(row['deaths']):,d}"
            total_change_int = int(row["total_change"])
            net_s = _format_signed_int(total_change_int)
            pct_val = float(row["total_pct"])
            pct_s = _format_signed_pct(
                pct_val, decimals=2, signed_change=total_change_int
            )
            value_color = COLOR_NEGATIVE if total_change_int < 0 else COLOR_TEXT_PRIMARY

            ax_table.text(
                col_x["births"],
                idx,
                births_s,
                ha="right",
                va="center",
                fontsize=9.3,
                color=COLOR_TEXT_SECONDARY,
                fontfamily=mono_stack,
            )
            ax_table.text(
                col_x["deaths"],
                idx,
                deaths_s,
                ha="right",
                va="center",
                fontsize=9.3,
                color=COLOR_TEXT_SECONDARY,
                fontfamily=mono_stack,
            )
            ax_table.text(
                col_x["net"],
                idx,
                net_s,
                ha="right",
                va="center",
                fontsize=9.3,
                color=value_color,
                fontfamily=mono_stack,
            )
            ax_table.text(
                col_x["total_pct"],
                idx,
                pct_s,
                ha="right",
                va="center",
                fontsize=9.5,
                fontweight="bold",
                color=value_color,
                fontfamily=mono_stack,
            )
            if show_churn:
                churn_s = _format_churn_ratio(float(row["gross_churn_ratio"]))
                ax_table.text(
                    col_x["churn"],
                    idx,
                    churn_s,
                    ha="right",
                    va="center",
                    fontsize=9.2,
                    color=COLOR_TEXT_MUTED,
                    fontfamily=mono_stack,
                )

        # Title & subtitle
        title_x = 0.036
        title_artist = fig.text(
            title_x,
            0.942,
            "THE CANADIAN DEMOGRAPHIC BALANCE",
            fontsize=20.5,
            fontfamily=sans_stack,
            fontweight="bold",
            color=COLOR_TEXT_PRIMARY,
            ha="left",
            va="top",
        )

        jurisdiction_desc = (
            f"{n_rows} provinces & territories"
            if dataset.include_territories
            else f"{n_rows} provinces"
        )
        subtitle = (
            f"Where Canada is growing, shrinking & why   |   {jurisdiction_desc}   |   "
            f"July 1, {dataset.start_year} – July 1, {dataset.end_year}   |   "
            f"Ranked by total population growth"
        )
        subtitle_artist = fig.text(
            title_x,
            0.892,
            subtitle,
            fontsize=11.0,
            fontfamily=sans_stack,
            color=COLOR_TEXT_SECONDARY,
            ha="left",
            va="top",
        )

        # Legend (single row for 4 items; clean 2-row grid when 5th residual item is present)
        legend_handles = [
            Patch(
                facecolor=COLOR_INTERPROV,
                edgecolor=COLOR_BAR_EDGE,
                linewidth=0.75,
                label="Net interprovincial migration",
            ),
            Patch(
                facecolor=COLOR_INTL,
                edgecolor=COLOR_BAR_EDGE,
                linewidth=0.75,
                label="Net international migration (incl. NPRs)",
            ),
            Patch(
                facecolor=COLOR_NATURAL,
                edgecolor=COLOR_BAR_EDGE,
                linewidth=0.75,
                label="Natural change (births − deaths)",
            ),
        ]
        if has_residual:
            legend_handles.append(
                Patch(
                    facecolor=COLOR_RESIDUAL,
                    edgecolor=COLOR_BAR_EDGE,
                    linewidth=0.75,
                    label="Statistical residual",
                )
            )
        legend_handles.append(
            Line2D(
                [0],
                [0],
                marker="D",
                color="none",
                markerfacecolor=COLOR_DIAMOND,
                markeredgecolor=BG_COLOR,
                markeredgewidth=0.8,
                markersize=7.0,
                label="Total net change (%)",
            )
        )

        legend_ncol = 3 if has_residual else len(legend_handles)
        legend_artist = fig.legend(
            handles=legend_handles,
            loc="upper left",
            bbox_to_anchor=(title_x - 0.004, 0.854),
            ncol=legend_ncol,
            frameon=False,
            prop={"family": sans_stack, "size": 9.2},
            handlelength=1.45,
            handleheight=0.85,
            handletextpad=0.55,
            columnspacing=1.35,
            labelspacing=0.45,
            labelcolor=COLOR_TEXT_PRIMARY,
        )

        # Footer / source citation + Canada summary
        tables_cited = (
            "Tables 17-10-0008-01, 17-10-0009-01 & 17-10-0021-01"
            if show_churn
            else "Tables 17-10-0008-01 & 17-10-0009-01"
        )
        terr_note = _format_territory_note(dataset)
        canada_note = ""
        if dataset.canada_summary:
            ca_tot = int(dataset.canada_summary["total_change"])
            ca_pct = float(dataset.canada_summary["total_pct"])
            canada_note = (
                f"  Canada total: {_format_signed_int(ca_tot)} "
                f"({_format_signed_pct(ca_pct, 2, signed_change=ca_tot)})."
            )

        footer_line_1 = (
            f"Source: Statistics Canada, {tables_cited} ({dataset.period}).  "
            f"{terr_note}{canada_note}"
        )
        footer_parts = [
            "Net international = Immigrants − Net emigration + Net NPRs.",
            "Natural = Births − Deaths.",
        ]
        if has_residual:
            footer_parts.append("Residual = StatCan intercensal residual deviation.")
        if show_churn:
            footer_parts.append("Gross Churn = (In + Out) / |Net interprov.|.")
        footer_line_2 = "  ".join(footer_parts)

        footer1_artist = fig.text(
            title_x,
            0.052,
            footer_line_1,
            fontsize=8.3,
            fontfamily=sans_stack,
            color=COLOR_TEXT_MUTED,
            ha="left",
            va="bottom",
        )
        footer2_artist = fig.text(
            title_x,
            0.024,
            footer_line_2,
            fontsize=8.0,
            fontfamily=sans_stack,
            color=COLOR_TEXT_MUTED,
            ha="left",
            va="bottom",
        )

        artists: dict[str, object] = {
            "ax_chart": ax_chart,
            "ax_table": ax_table,
            "title": title_artist,
            "subtitle": subtitle_artist,
            "legend": legend_artist,
            "headers": header_artists,
            "row_labels": row_label_artists,
            "xlabel": xlabel_artist,
            "footer1": footer1_artist,
            "footer2": footer2_artist,
            "right_margin": right_margin,
            "chosen_sans": chosen_sans,
        }
        return fig, artists


def render_demographic_chart(
    dataset: DemographicDataset,
    output_path: Path | str,
    dpi: int = 250,
) -> Path:
    """Render and save the Canadian Demographic Balance chart as a high-DPI PNG."""
    if dpi < 220:
        raise ValueError(f"dpi must be at least 220 (got {dpi}).")

    out_path = Path(output_path)
    if out_path.exists() and out_path.is_dir():
        raise ValueError(
            f"Output path {out_path} is a directory; provide a PNG file path."
        )
    if out_path.suffix == "":
        out_path = out_path.with_suffix(".png")
    elif out_path.suffix.lower() != ".png":
        raise ValueError(
            f"Output path {out_path} must end with '.png' (got {out_path.suffix!r})."
        )

    fig, _ = _build_demographic_figure(dataset)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi, format="png", facecolor=BG_COLOR, edgecolor="none")
    return out_path
