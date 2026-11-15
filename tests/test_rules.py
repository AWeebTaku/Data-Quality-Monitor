import polars as pl
from datetime import datetime
from dqm.core import validate, check


def df():
    return pl.DataFrame({"fare": [5.0, 12.0, -3.0, None, 700.0], "pay": [1, 2, 9, 1, 1], "zip": ["84601", "84602", "ABC", "84604", "84605"],
                         "t": [datetime(2024, 6, d) for d in (1, 2, 3, 4, 30)]})


def test_rules():
    r = validate(df(), [{"col": "fare", "min": 0, "max": 500}, {"col": "pay", "allowed": [1, 2, 3]},
                        {"col": "zip", "regex": r"^\d{5}$"}, {"col": "t", "max": "2024-06-15"}, {"col": "nope", "min": 0}])
    assert len(r) == 6, r  # fare below, fare above, pay, zip, t, missing column
    assert any("fare" in i and "below min 0" in i and "1 values (25.00%)" in i for i in r)  # null ignored in denominator
    assert validate(df(), [{"col": "fare", "min": 0, "max": 500, "max_rate": 0.5}]) == []  # tolerated
    assert validate(df(), [{"col": "fare", "min": None, "max": None}]) == []  # unset bounds (API sends None)
    assert check(df(), [], rules=[{"col": "pay", "max": 3}])[1]  # works on the very first run, no history


def test_bad_config_columns_report_not_crash():
    _, issues = check(df(), [], key=["nope"], ts_col="nada", max_age_hours=1)
    assert sorted(i.split("'")[1] for i in issues) == ["nada", "nope"], issues
