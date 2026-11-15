"""Seeded-anomaly evaluation: run `pytest -s` to see precision/recall."""
import numpy as np, polars as pl
from dqm.core import check

N, RUNS = 2000, 12


def clean(rng):
    return pl.DataFrame({"id": np.arange(N), "amt": rng.normal(100, 15, N), "cat": rng.choice(list("abc"), N)})


def seed(df, kind, rng):
    if kind == "missing": return df.with_columns(pl.when(pl.int_range(pl.len()) % 4 == 0).then(None).otherwise(pl.col("amt")).alias("amt"))
    if kind == "dups": return pl.concat([df.head(N - 300), df.head(300)])
    if kind == "schema": return df.with_columns(pl.col("amt").cast(pl.Utf8))
    if kind == "drift": return df.with_columns(pl.col("amt") + 20)
    return df


def trial(kind, seed_):
    rng = np.random.default_rng(seed_)
    hist = []
    for _ in range(RUNS):
        p, _ = check(clean(rng), hist, key=["id"]); hist.append(p)
    _, issues = check(seed(clean(rng), kind, rng), hist, key=["id"])
    return issues


def test_detection_quality():
    kinds = ["missing", "dups", "schema", "drift"]
    tp = sum(bool(trial(k, s)) for k in kinds for s in range(20))
    fp = sum(bool(trial("none", s)) for s in range(80))
    print(f"\nrecall {tp/80:.2f}  false-positive rate {fp/80:.3f} (n=80 anomalous, 80 clean)")
    assert tp / 80 >= 0.95 and fp / 80 <= 0.05
