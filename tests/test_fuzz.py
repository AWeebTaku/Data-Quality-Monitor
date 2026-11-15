"""check() must never raise on awkward data. Generates every column type polars can hold (nested, binary, enum, decimal, NaN/inf,
all-null, empty) with random nulls, history, key, timestamp and rule settings. Anything that is not a CheckError is a bug."""
import datetime as dt, decimal, random
import polars as pl
from dqm.core import CheckError, check

rng = random.Random(7)
def col(kind, n):
    nul = lambda f: [None if rng.random() < rng.choice([0, 0.1, 0.9, 1.0]) else f() for _ in range(n)]
    return {
     "int": lambda: pl.Series(nul(lambda: rng.randint(-5, 5)), dtype=pl.Int64),
     "bigint": lambda: pl.Series(nul(lambda: rng.choice([2**62, -2**62, 0, 1])), dtype=pl.Int64),
     "uint": lambda: pl.Series(nul(lambda: rng.randint(0, 255)), dtype=pl.UInt8),
     "float": lambda: pl.Series(nul(lambda: rng.choice([0.0, 1.5, -2.5, 1e308, 1e-300, rng.random()])), dtype=pl.Float64),
     "nanfloat": lambda: pl.Series(nul(lambda: rng.choice([float("nan"), float("inf"), -float("inf"), 1.0, 2.0])), dtype=pl.Float64),
     "const": lambda: pl.Series([7.0] * n, dtype=pl.Float64),
     "str": lambda: pl.Series(nul(lambda: rng.choice(["a", "b", "", "ü", "x" * 50])), dtype=pl.String),
     "bool": lambda: pl.Series(nul(lambda: rng.random() < .5), dtype=pl.Boolean),
     "date": lambda: pl.Series(nul(lambda: dt.date(2024, 1, rng.randint(1, 28))), dtype=pl.Date),
     "datetime": lambda: pl.Series(nul(lambda: dt.datetime(2024, 1, rng.randint(1, 28), rng.randint(0, 23))), dtype=pl.Datetime),
     "datetime_tz": lambda: pl.Series(nul(lambda: dt.datetime(2024, 1, rng.randint(1, 28), tzinfo=dt.timezone.utc)), dtype=pl.Datetime("us", "UTC")),
     "time": lambda: pl.Series(nul(lambda: dt.time(rng.randint(0, 23))), dtype=pl.Time),
     "duration": lambda: pl.Series(nul(lambda: dt.timedelta(seconds=rng.randint(0, 99))), dtype=pl.Duration),
     "decimal": lambda: pl.Series(nul(lambda: decimal.Decimal(rng.randint(0, 999)) / 10), dtype=pl.Decimal(10, 2)),
     "binary": lambda: pl.Series(nul(lambda: bytes([rng.randint(0, 255)])), dtype=pl.Binary),
     "list": lambda: pl.Series(nul(lambda: [rng.randint(0, 3) for _ in range(rng.randint(0, 3))]), dtype=pl.List(pl.Int64)),
     "struct": lambda: pl.Series(nul(lambda: {"a": rng.randint(0, 3), "b": "x"}), dtype=pl.Struct({"a": pl.Int64, "b": pl.String})),
     "cat": lambda: pl.Series(nul(lambda: rng.choice(["u", "v"])), dtype=pl.Categorical),
     "enum": lambda: pl.Series(nul(lambda: rng.choice(["u", "v"])), dtype=pl.Enum(["u", "v"])),
     "null": lambda: pl.Series([None] * n, dtype=pl.Null),
    }[kind]()
KINDS = ["int","bigint","uint","float","nanfloat","const","str","bool","date","datetime","datetime_tz","time","duration","decimal","binary","list","struct","cat","enum","null"]


def frame(kinds, n):
    return pl.DataFrame({f"c_{k}": col(k, n) for k in kinds})


def test_check_never_crashes_on_any_column_type():
    crashes = []
    for kind in KINDS:
        for trial in range(12):
            try:
                hist = []
                for _ in range(rng.choice([0, 1, 7])):
                    p, _ = check(frame([kind], rng.choice([0, 1, 20, 50])), hist, key=rng.choice([None, [f"c_{kind}"]])); hist.append(p)
                check(frame([kind], rng.choice([0, 1, 2, 5, 50])), hist, key=rng.choice([None, [f"c_{kind}"]]), ts_col=f"c_{kind}", max_age_hours=1,
                      rules=rng.choice([None, [{"col": f"c_{kind}", "min": 0}], [{"col": f"c_{kind}", "allowed": ["a"]}], [{"col": f"c_{kind}", "regex": "^a"}]]))
            except CheckError:
                pass
            except Exception as e:
                crashes.append((kind, type(e).__name__, str(e)[:80]))
    assert not crashes, crashes[:5]
