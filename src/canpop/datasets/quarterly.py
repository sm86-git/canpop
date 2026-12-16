"""Quarterly flows use quarter starts. Population stocks use both boundaries."""

from itertools import permutations
import math
import re
from pathlib import Path

import pandas as pd

from canpop.data import PROVINCES, TERRITORIES, _read_statcan_csv, ensure_dataset

GEOS = (*PROVINCES, *TERRITORIES)
START = "2021-07"
QUARTER = re.compile(r"[0-9]{4}-(?:01|04|07|10)(?:-01)?")
TABLES = {
    "17100020": ("Interprovincial migration", {"In-migrants": "in_m", "Out-migrants": "out_m"}),
    "17100040": ("Components of population growth", {
        "Immigrants": "imm", "Net emigration": "emig", "Net non-permanent residents": "npr",
    }),
    "17100059": ("Estimates", {"Births": "births", "Deaths": "deaths"}),
    "17100045": ("Geography, province of destination", {}),
}


def _observations(data_dir, refresh):
    values = {}
    for table, (dimension, labels) in TABLES.items():
        df = _read_statcan_csv(ensure_dataset(table, Path(data_dir), refresh=refresh), table,
            ("REF_DATE", "GEO", dimension, "UOM", "SCALAR_FACTOR", "VALUE"))
        unit = "Number" if table == "17100059" else "Persons"
        for date, geo, category, uom, scale, value in df.loc[df.REF_DATE >= START,
                ["REF_DATE", "GEO", dimension, "UOM", "SCALAR_FACTOR", "VALUE"]].itertuples(index=False):
            if labels:
                if category not in labels:
                    continue
                key = labels[category]
            else:
                geo = geo.removesuffix(", province of origin")
                key = category.removesuffix(", province of destination")
                if geo not in GEOS or key not in GEOS or key == geo:
                    continue
            index = (date[:7], geo, key)
            if (not QUARTER.fullmatch(date) or index in values or uom != unit
                    or scale != "units" or pd.isna(value) or not math.isfinite(value)
                    or int(value) != value or (value < 0 and key not in ("npr", "emig"))):
                raise ValueError(f"Invalid or duplicate {table} observation {index}")
            values[index] = int(value)
    return values


def _row(geo, start, end, months, stocks, values):
    base = stocks[start, geo]
    change = stocks[end, geo] - base
    r = {k: sum(values[m, geo, k] for m in months)
         for _, labels in TABLES.values() for k in labels.values()}
    r.update(geo=geo, pop0=base, pop1=base + change, tot=change,
             nat=r["births"] - r["deaths"], inter=r["in_m"] - r["out_m"],
             intl=r["imm"] - r["emig"] + r["npr"], resid=0)
    if change != r["nat"] + r["inter"] + r["intl"]:
        raise ValueError(f"Quarterly balance mismatch {start} to {end} {geo}: {r}")
    for k in ("tot", "nat", "inter", "intl", "resid"):
        r[k + "_pct"] = round(100 * r[k] / base, 4)
    gross = r["in_m"] + r["out_m"]
    r["gross_pct"] = round(100 * gross / base, 3)
    r["churn"] = round(gross / abs(r["inter"]), 2) if r["inter"] else None
    return r


def export_quarterly(data_dir, refresh, population, annual, migration, housing=None):
    starts = {}
    if housing is not None:
        starts = {(r.REF_DATE[:7], r.GEO): int(r.units) for r in housing.itertuples()}
    stocks = {}
    for date, geo, scale, value in population.loc[population.REF_DATE >= START,
            ["REF_DATE", "GEO", "SCALAR_FACTOR", "VALUE"]].itertuples(index=False):
        if geo not in (*GEOS, "Canada"):
            continue
        key = (date[:7], geo)
        if (not QUARTER.fullmatch(date) or key in stocks or scale != "units"
                or pd.isna(value) or not math.isfinite(value) or value <= 0 or int(value) != value):
            raise ValueError(f"Invalid quarterly population {key}")
        stocks[key] = int(value)
    if not stocks:
        raise ValueError("No quarterly population observations")
    values = _observations(data_dir, refresh)
    dates = pd.date_range(START, max(stocks)[0], freq="QS").strftime("%Y-%m").tolist()
    permits = migration["npr_permits"]
    permit_dates = {date: i for i, date in enumerate(permits["dates"])}
    npr = {}
    for month in dates:
        for geo in (*GEOS, "Canada"):
            try:
                total = permits["by_geo"][geo]["total"][permit_dates[month + "-01"]]
            except (KeyError, IndexError) as exc:
                raise ValueError(f"Missing NPR stock {geo} {month}") from exc
            if type(total) is not int or total < 0:
                raise ValueError(f"Invalid NPR stock {geo} {month}")
            npr[month, geo] = total
        if sum(npr[month, g] for g in GEOS) != npr[month, "Canada"]:
            raise ValueError(f"NPR Canada mismatch {month}")

    result = {"schema_version": 1}
    for mode, width in (("quarter", 1), ("rolling", 4)):
        periods, flows = {}, {}
        for i in range(width, len(dates)):
            months = dates[i-width:i]
            start, end = months[0], dates[i]
            period = str(pd.Period(months[-1], freq="Q"))
            try:
                rows = [_row(g, start, end, months, stocks, values) for g in (*GEOS, "Canada")]
                pairs = [[a, b, sum(values[m, GEOS[a], GEOS[b]] for m in months)]
                         for a, b in permutations(range(len(GEOS)), 2)]
            except KeyError as exc:
                raise ValueError(f"Missing quarterly observation {exc}") from exc
            ca = rows.pop()
            for j, r in enumerate(rows):
                if all((m, r["geo"]) in starts for m in months):
                    r["starts"] = sum(starts[m, r["geo"]] for m in months)
                if (sum(v for a, b, v in pairs if a == j) != r["out_m"] or
                        sum(v for a, b, v in pairs if b == j) != r["in_m"]):
                    raise ValueError(f"Quarterly corridor mismatch {period} {r['geo']}")
            for k in ("pop0", "pop1", "births", "deaths", "imm", "emig", "npr", "in_m", "out_m"):
                if sum(r[k] for r in rows) != ca[k]:
                    raise ValueError(f"Quarterly Canada mismatch {period} {k}")
            if width == 4 and end.endswith("-07"):
                year = start[:4] + "/" + end[:4]
                if year in annual["by_period"]:
                    for r in annual["by_period"][year]["rows"]:
                        for k in ("tot", "births", "deaths", "imm", "emig", "npr", "inter"):
                            if r[k] != rows[GEOS.index(r["geo"])][k]:
                                raise ValueError(f"Annual mismatch {year} {r['geo']} {k}")
            for row in [ca, *rows]:
                geo = row["geo"]
                if npr[end, geo] - npr[start, geo] != row["npr"]:
                    raise ValueError(f"NPR stock and flow mismatch {geo} {period}")
            ca["stock"] = npr[end, "Canada"]
            periods[period] = dict(start=start, end=end, canada=ca,
                                   rows=sorted(rows, key=lambda r: -r["tot_pct"]))
            flows[period] = [pair for pair in pairs if pair[2]]
        if not periods:
            raise ValueError("Insufficient quarterly coverage")
        result[mode] = dict(periods=list(periods), by_period=periods, flows=flows,
                            latest_period=next(reversed(periods)))
    return result
