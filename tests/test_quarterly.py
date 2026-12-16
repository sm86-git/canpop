"""Exercise quarterly accounting without downloading or pinning a StatCan vintage."""

from itertools import permutations

import pandas as pd
import pytest

from canpop.datasets import quarterly as q


@pytest.fixture
def sample(monkeypatch):
    dates = ["2021-07", "2021-10", "2022-01", "2022-04", "2022-07", "2022-10"]
    flows, population, totals = {}, [], {}
    for geo in (*q.GEOS, "Canada"):
        scale = len(q.GEOS) if geo == "Canada" else 1
        totals[geo] = {"total": [(50 - i) * scale for i in range(len(dates))]}
        for i, month in enumerate(dates):
            population.append([month + "-01", geo, "units", (1000 + i * 5) * scale])
            if i == len(dates) - 1:
                continue
            for key, count in dict(births=4, deaths=1, imm=5, emig=2, npr=-1,
                                   in_m=0, out_m=0).items():
                flows[month, geo, key] = count * scale
    for origin, dest in permutations(q.GEOS, 2):
        for month in dates[:-1]:
            flows[month, origin, dest] = 0
    monkeypatch.setattr(q, "_observations", lambda *_: flows)
    stocks = pd.DataFrame(population, columns=["REF_DATE", "GEO", "SCALAR_FACTOR", "VALUE"])
    migration = {"npr_permits": {"dates": [m + "-01" for m in dates], "by_geo": totals}}
    annual = {"by_period": {}}
    return flows, stocks, totals, annual, lambda: q.export_quarterly(".", False, stocks, annual, migration)


def test_calendar_boundaries_and_denominators(sample):
    data = sample[-1]()
    assert data["quarter"]["periods"] == ["2021Q3", "2021Q4", "2022Q1", "2022Q2", "2022Q3"]
    assert data["rolling"]["periods"] == ["2022Q2", "2022Q3"]
    window = data["rolling"]["by_period"]["2022Q3"]
    assert (window["start"], window["end"]) == ("2021-10", "2022-10")
    row = window["rows"][0]
    assert (row["pop0"], row["pop1"], row["nat"], row["intl"], row["npr"]) == (1005, 1025, 12, 8, -4)
    assert row["tot_pct"] == round(2000 / 1005, 4)
    assert row["churn"] is None and window["canada"]["stock"] == 45 * len(q.GEOS)


@pytest.mark.parametrize("fault, diagnostic", [
    ("missing_zero", "Missing quarterly"), ("corridor", "corridor mismatch"),
    ("missing_stock", "Missing quarterly"), ("wrong_day", "population"),
    ("national", "Canada mismatch"), ("component", "balance mismatch"),
    ("annual", "Annual mismatch"), ("null_npr", "NPR"), ("wrong_npr", "NPR"),
    ("absent_npr", "NPR"), ("duplicate_stock", "population"),
])
def test_reject_bad_quarterly_inputs(sample, fault, diagnostic):
    flows, stocks, totals, annual, export = sample
    if fault == "missing_zero":
        del flows["2022-01", "Ontario", "Quebec"]
    elif fault == "corridor":
        flows["2022-01", "Ontario", "Quebec"] += 1
    elif fault == "missing_stock":
        stocks.loc[2, "GEO"] = "Unknown"
    elif fault == "wrong_day":
        stocks.loc[2, "REF_DATE"] = "2022-01-30"
    elif fault == "duplicate_stock":
        stocks.loc[len(stocks)] = stocks.iloc[0]
    elif fault == "national":
        for key in ("births", "deaths"):
            flows["2022-01", "Canada", key] += 1
    elif fault == "component":
        flows["2022-01", "Ontario", "births"] += 1
    elif fault == "annual":
        row = export()["rolling"]["by_period"]["2022Q2"]["rows"][0]
        annual["by_period"]["2021/2022"] = {"rows": [dict(row, imm=row["imm"] + 1)]}
    elif fault == "absent_npr":
        del totals["Canada"]
    elif fault == "wrong_npr":
        totals["Ontario"]["total"][2] += 1
    elif fault == "null_npr":
        totals["Canada"]["total"][-1] = None
    with pytest.raises(ValueError, match=diagnostic):
        export()


@pytest.mark.parametrize("bad", [{"VALUE": -1}, {"VALUE": 1.5}, {"VALUE": None},
                                  {"UOM": "Rate"}, {"SCALAR_FACTOR": "thousands"},
                                  {"REF_DATE": "2022-02"}, {}])
def test_reject_invalid_births_and_duplicates(monkeypatch, bad):
    row = dict(REF_DATE="2022-01", GEO="Ontario", Estimates="Births", UOM="Number",
               SCALAR_FACTOR="units", VALUE=10)
    frame = pd.DataFrame([row | bad] if bad else [row, row])
    monkeypatch.setattr(q, "TABLES", {"17100059": q.TABLES["17100059"]})
    monkeypatch.setattr(q, "ensure_dataset", lambda *a, **kw: None)
    monkeypatch.setattr(q, "_read_statcan_csv", lambda *a: frame)
    with pytest.raises(ValueError, match="17100059"):
        q._observations(".", False)
