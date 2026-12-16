import json
from copy import deepcopy

import pytest

from canpop.site.revisions import compare_balance, main


def observation(births):
    return {
        "pop0": 1000, "pop1": 1040, "tot": 40, "births": births, "deaths": 60,
        "nat": 40, "imm": 0, "emig": 0, "npr": 0, "intl": 0, "resid": 0, "tot_pct": 4,
    }


def payload():
    return {
        "schema_version": 1, "periods": ["2023/2024"], "by_period": {"2023/2024": {
            "canada": observation(200),
            "rows": [
                dict(observation(100), geo=geo, inter=0, in_m=0, out_m=0, churn=None,
                     inter_pct=0, intl_pct=0, nat_pct=4, resid_pct=0, gross_pct=0)
                for geo in ("Ontario", "Quebec")
            ],
        }},
    }


def test_compare_rearranged_rows_and_historical_revisions():
    previous = payload()
    current = deepcopy(previous)
    period = current["by_period"]["2023/2024"]
    period["rows"].reverse()
    assert compare_balance(previous, current)["changes"] == []
    period["rows"][1]["births"] = 101
    period["canada"]["births"] = 201
    assert compare_balance(previous, current)["changes"] == [
        {"period": "2023/2024", "geo": "Canada", "field": "births", "old": 200, "new": 201},
        {"period": "2023/2024", "geo": "Ontario", "field": "births", "old": 100, "new": 101},
    ]


def test_report_new_period_separately():
    previous = payload()
    current = deepcopy(previous)
    current["by_period"]["2024/2025"] = deepcopy(current["by_period"]["2023/2024"])
    current["periods"].append("2024/2025")
    assert compare_balance(previous, current) == {"added_periods": ["2024/2025"], "changes": []}


@pytest.mark.parametrize(("fault", "match"), [
    ("period", "2023/2024"), ("geo", "Ontario"), ("metric", "births"), ("schema", "schema"),
])
def test_invalid_comparison_fails(fault, match):
    previous = payload()
    current = deepcopy(previous)
    if fault == "period":
        current["periods"] = ["2024/2025"]
        current["by_period"]["2024/2025"] = current["by_period"].pop("2023/2024")
    elif fault == "geo":
        current["by_period"]["2023/2024"]["rows"].pop(0)
    elif fault == "metric":
        del current["by_period"]["2023/2024"]["canada"]["births"]
    else:
        current["schema_version"] = 2
    with pytest.raises(ValueError, match=match):
        compare_balance(previous, current)


def write_bundle(path, digest, timestamp):
    path.mkdir()
    (path / "balance.json").write_text(json.dumps(payload()), encoding="utf-8")
    (path / "manifest.json").write_text(json.dumps({
        "schema_version": 1, "latest_period": "2023/2024", "built_at_utc": timestamp,
        "source_zips": {"17100008": {"sha256": digest, "mtime_utc": timestamp}},
    }), encoding="utf-8")


def test_cli_separates_source_hashes_from_values(tmp_path):
    previous, current, out = [tmp_path / name for name in ("previous", "current", "reports")]
    write_bundle(previous, "a" * 64, "then")
    write_bundle(current, "b" * 64, "now")
    assert main(["--previous", str(previous), "--current", str(current), "--out", str(out)]) == 0
    data = json.loads((out / "revisions.json").read_text())
    assert data["changes"] == []
    assert data["sources"] == [{"table": "17100008", "old": "a" * 64, "new": "b" * 64}]
    assert "17100008" in (out / "revisions.md").read_text()


def test_cli_requires_baseline_or_explicit_bootstrap(tmp_path, capsys):
    current = tmp_path / "current"
    write_bundle(current, "a" * 64, "now")
    out = tmp_path / "reports"
    args = ["--current", str(current), "--out", str(out)]
    assert main(args) == 1
    assert main(args + ["--previous", str(tmp_path / "missing")]) == 1
    assert "baseline" in capsys.readouterr().err
    assert not out.exists()
    assert main(args + ["--first-release"]) == 0
    report = json.loads((out / "revisions.json").read_text())
    assert report["baseline"] is None


def test_secondary_bundle_regression_and_change_detection(tmp_path):
    previous, current, out = [tmp_path / name for name in ("previous", "current", "reports")]
    write_bundle(previous, "a" * 64, "then")
    write_bundle(current, "a" * 64, "now")
    econ_prev = {
        "schema_version": 1,
        "housing_starts": {"periods": ["2023/2024"], "by_period": {"2023/2024": {"Alberta": 100}}},
        "cpi": {"years": [2024], "by_year": {"2024": {"Alberta": {"all": 2.0, "shelter": 4.0}}}},
        "gdp": {"years": [2024], "by_year": {"2024": {"Alberta": {"pc": 75000, "pc_yoy": -1.0, "gdp_yoy": 3.0}}}},
        "income": {"years": [2024], "by_year": {"2024": {"Alberta": 85000}}},
    }
    econ_curr = deepcopy(econ_prev)
    econ_curr["gdp"]["by_year"]["2024"]["Alberta"]["pc_yoy"] = -0.8
    (previous / "economy.json").write_text(json.dumps(econ_prev), encoding="utf-8")
    (current / "economy.json").write_text(json.dumps(econ_curr), encoding="utf-8")

    assert main(["--previous", str(previous), "--current", str(current), "--out", str(out)]) == 0
    report = json.loads((out / "revisions.json").read_text())
    assert report["secondary"]["economy.json"]["gdp"]["changed"] == 1

    # Dropping a previously published year in economy.json must fail non-regression check
    econ_bad = deepcopy(econ_prev)
    econ_bad["cpi"]["years"] = []
    econ_bad["cpi"]["by_year"] = {}
    (current / "economy.json").write_text(json.dumps(econ_bad), encoding="utf-8")
    assert main(["--previous", str(previous), "--current", str(current), "--out", str(out)]) == 1

    # Dropping a geography inside an existing year must also fail non-regression check
    econ_drop_geo = deepcopy(econ_prev)
    econ_drop_geo["gdp"]["by_year"]["2024"] = {}
    (current / "economy.json").write_text(json.dumps(econ_drop_geo), encoding="utf-8")
    assert main(["--previous", str(previous), "--current", str(current), "--out", str(out)]) == 1

    # Missing category key in migration.json npr_permits must exit 1 cleanly (no IndexError)
    (current / "economy.json").write_text(json.dumps(econ_prev), encoding="utf-8")
    mig_prev = {
        "schema_version": 1,
        "periods": ["2023/2024"],
        "flows": {"2023/2024": [[0, 1, 100]]},
        "npr_permits": {
            "dates": ["2024-07-01"],
            "by_geo": {"Ontario": {"total": [100], "work_only": [50]}},
        },
    }
    mig_bad = deepcopy(mig_prev)
    del mig_bad["npr_permits"]["by_geo"]["Ontario"]["work_only"]
    (previous / "migration.json").write_text(json.dumps(mig_prev), encoding="utf-8")
    (current / "migration.json").write_text(json.dumps(mig_bad), encoding="utf-8")
    assert main(["--previous", str(previous), "--current", str(current), "--out", str(out)]) == 1


@pytest.mark.parametrize("fault", ["geography", "duplicate", "metric", "period", "flow", "latest", "starts"])
def test_quarterly_revision_rejects_coverage_loss(tmp_path, fault):
    from canpop.site.revisions import compare_secondary_bundles

    previous, current = tmp_path / "before", tmp_path / "after"
    previous.mkdir()
    current.mkdir()
    period = "2025Q3"
    entry = payload()["by_period"]["2023/2024"]
    entry["rows"][0]["starts"] = 42
    entry["canada"]["stock"] = 123
    window = dict(periods=[period], latest_period=period, by_period={period: entry},
                  flows={period: [[0, 1, 100]]})
    bundle = dict(schema_version=1, quarter=window, rolling=deepcopy(window))
    (previous / "quarterly.json").write_text(json.dumps(bundle))
    rows = entry["rows"]
    if fault == "geography":
        rows.pop()
    elif fault == "duplicate":
        rows.append(rows[0])
    elif fault == "metric":
        del rows[1]["npr"]
    elif fault == "period":
        window["periods"].clear()
    elif fault == "flow":
        del window["flows"][period]
    elif fault == "latest":
        window["latest_period"] = "2024Q2"
    elif fault == "starts":
        del rows[0]["starts"]
    (current / "quarterly.json").write_text(json.dumps(bundle))
    with pytest.raises(ValueError):
        compare_secondary_bundles(previous, current)
