"""Profile a dataset, compare to history, return issues. Read-only: never writes source data."""
from datetime import datetime, timezone

import numpy as np
import polars as pl

MAX_COLUMNS = 2000  # profiles are stored per run; thousands of columns would bloat history and slow every run


class CheckError(ValueError):
    """The data or settings can't be checked. The message is safe to show to the user."""


REF_RUNS = 14  # drift is measured against the pooled last 14 runs: long enough to contain a weekly rhythm, short enough to follow slow trends
SKETCH_POINTS = 50  # quantiles stored per numeric column per run (2.5%-wide slices at the midpoints: no min or max, which would be exact row values)
PSI_LIMIT = 0.03  # on top of a sample-size noise allowance; tuned in eval/tune.py (rule-of-thumb 0.25 missed shifts under ~0.5 sd)
NULL_FLOOR = 0.02  # null-rate rise (pre-history) / std floor*3 (adaptive)
DUP_FLOOR = 0.005
VOL_PRE = 0.5  # row-count change vs last run, used until MIN_HISTORY runs exist
VOL_FLOOR = 0.1  # adaptive: smallest relative change ever flagged
MIN_HISTORY = 5  # runs before adaptive thresholds replace fixed ones


def load(path: str) -> pl.DataFrame:
    df = pl.read_parquet(path) if path.endswith(".parquet") else pl.read_csv(path, try_parse_dates=True)
    if any("\x00" in c for c in df.columns):  # can't be stored (PostgreSQL JSON) and means the file isn't what it claims
        raise CheckError("column names contain NUL bytes")
    return df


def _finite(s: pl.Series) -> np.ndarray:
    v = s.drop_nulls().cast(pl.Float64).to_numpy()
    return v[np.isfinite(v)]


def profile(df: pl.DataFrame, key: list[str] | None = None) -> dict:
    n = df.height
    cols = {}
    for c, t in df.schema.items():
        s = df[c]
        p = {"dtype": str(t), "null_rate": s.null_count() / n if n else 0.0}
        if t.is_numeric() and not (t.is_integer() and s.n_unique() == n):  # unique int columns (ids) 'drift' as they grow; skip
            v = _finite(s)
            if len(v) > 1:
                p["q"] = [float(f"{x:.6g}") for x in np.quantile(v, (np.arange(SKETCH_POINTS) + 0.5) / SKETCH_POINTS)]  # sketch of this run; 6 significant digits halves its size
        cols[c] = p
    dups = n - df.unique(subset=key or None).height if n and set(key or []) <= set(df.columns) else 0
    out = {"rows": n, "dup_rate": dups / n if n else 0.0, "cols": cols}
    return out


def _props(v, edges):
    # edges are the inner cut points; open-ended outer bins so out-of-range values count as drift
    inner = np.asarray(edges)
    idx = np.searchsorted(inner, v, side="right")
    return (np.bincount(idx, minlength=len(inner) + 1) / len(v)).tolist()


def psi(base, cur, eps=1e-4):
    b, c = np.maximum(base, eps), np.maximum(cur, eps)
    return float(np.sum((c - b) * np.log(c / b)))


def _drift(cur: np.ndarray, refs: list[tuple[int, list[float]]]) -> tuple[float, float]:
    """PSI of today's values against the pooled sketches of recent runs, and the PSI that sampling noise alone would produce.
    The reference bins are the deciles of the pooled sketches, so they follow the data wherever it has moved (a first-run baseline
    cannot: once values leave its range they all fall in one outer bin and the check goes blind)."""
    pooled = np.concatenate([np.asarray(q) for _, q in refs])
    edges = np.unique(np.quantile(pooled, np.linspace(0, 1, 11)[1:-1]))
    n_ref = sum(r for r, _ in refs)
    return psi(_props(pooled, edges), _props(cur, edges)), len(edges) * (1 / max(len(cur), 1) + 1 / max(n_ref, 1))


def _adaptive(hist, cur, floor):
    """Flag cur if > mean + 3*std of history (std floored); fixed `floor` rise until enough history."""
    h = np.array(hist)
    if len(h) < MIN_HISTORY:
        return cur - (h[-1] if len(h) else 0) > floor
    return cur > h.mean() + 3 * max(h.std(), floor / 3)


def validate(df: pl.DataFrame, rules: list[dict]) -> list[str]:
    """User rules, stateless (work from the first run). Rule: {col, min?, max?, allowed?, regex?, max_rate?=0}.
    Nulls are ignored (the missing-value check owns them). Flags a rule when its violation rate > max_rate."""
    issues = []
    for r in rules:
        c = r["col"]
        if c not in df.columns:
            issues.append(f"rules: column '{c}' not found"); continue
        try:
            v = df[c].drop_nulls()
            if not len(v):
                continue
            def as_col(x):  # bound -> column's type; ISO strings for dates
                e = pl.lit(x)
                if v.dtype == pl.Date: e = e.str.to_date()
                elif v.dtype == pl.Datetime: e = e.str.to_datetime()
                return pl.select(e.cast(v.dtype)).item()
            bad = {}
            if r.get("min") is not None: bad[f"below min {r['min']}"] = (v < as_col(r["min"])).sum()
            if r.get("max") is not None: bad[f"above max {r['max']}"] = (v > as_col(r["max"])).sum()
            if r.get("allowed") is not None: bad["not in allowed set"] = (~v.is_in(pl.Series(r["allowed"]).cast(v.dtype))).sum()
            if r.get("regex") is not None: bad[f"not matching /{r['regex']}/"] = (~v.cast(pl.Utf8).str.contains(r["regex"])).sum()
            for what, n in bad.items():
                if n / len(v) > r.get("max_rate", 0):
                    issues.append(f"range: '{c}' {n} values ({n / len(v):.2%}) {what}")
        except Exception as e:  # one broken rule must not fail the whole run
            issues.append(f"rules: '{c}' rule could not be applied ({type(e).__name__})")
    return issues


def _newest(s: pl.Series) -> tuple[datetime | None, str | None]:
    """Newest value of a timestamp column as an aware datetime, or (None, why it can't be read).
    Dates count as 00:00 UTC, naive timestamps are read as UTC, text is parsed when it looks like dates, numbers are never guessed."""
    found = str(s.dtype)
    if s.dtype == pl.String:
        not_dates = "holds text that is not all dates or times; use a column with real timestamps"
        try:  # polars raises when it cannot infer any date format at all
            parsed = s.str.to_datetime(strict=False, time_unit="us")
            if parsed.null_count() == s.null_count():  # every non-null value parsed
                s = parsed
            else:
                dates = s.str.to_date(strict=False)
                if dates.null_count() != s.null_count():
                    return None, not_dates
                s = dates
        except Exception:
            return None, not_dates
    if s.dtype == pl.Date:
        s = s.cast(pl.Datetime("us"))
    if not isinstance(s.dtype, pl.Datetime):
        return None, f"must be a date or datetime column, but it is {found} (numbers such as epoch seconds are not guessed)"
    newest = s.max()
    if newest is None:
        return None, "has no values"
    return newest if newest.tzinfo else newest.replace(tzinfo=timezone.utc), None


def check(df: pl.DataFrame, history: list[dict], key=None, ts_col=None, max_age_hours=None, rules=None, source=None) -> tuple[dict, list[str]]:
    """history: previous profiles, oldest first. Drift reference = the last REF_RUNS of them, pooled."""
    if df.width > MAX_COLUMNS:
        raise CheckError(f"{df.width} columns is more than the limit of {MAX_COLUMNS}")
    issues = [f"config: {what} column '{c}' not found" for what, cs in (("key", key or []), ("timestamp", [ts_col] if ts_col else []))
              for c in cs if c not in df.columns]
    if ts_col not in df.columns:
        ts_col = None
    cur = profile(df, key)
    if source:
        cur["source"] = source  # e.g. {"sampled": True, "estimated_rows": 12000000}
    if history:
        last = history[-1]["cols"]
        for c in last.keys() - cur["cols"].keys():
            issues.append(f"schema: column '{c}' removed")
        for c in cur["cols"].keys() - last.keys():
            issues.append(f"schema: column '{c}' added")
        for c, p in cur["cols"].items():
            if c in last and last[c]["dtype"] != p["dtype"]:
                issues.append(f"schema: '{c}' type {last[c]['dtype']} -> {p['dtype']}")
        if _adaptive([h["dup_rate"] for h in history], cur["dup_rate"], DUP_FLOOR):
            issues.append(f"duplicates: rate {cur['dup_rate']:.1%}" + (" in the sample (the whole table may differ)" if (source or {}).get("sampled") else ""))
        for c, p in cur["cols"].items():
            hn = [h["cols"][c]["null_rate"] for h in history if c in h["cols"]]
            if hn and _adaptive(hn, p["null_rate"], NULL_FLOOR):
                issues.append(f"missing: '{c}' null rate {p['null_rate']:.1%}")
            if "q" in p:
                refs = [(h["rows"], h["cols"][c]["q"]) for h in history[-REF_RUNS:] if "q" in h["cols"].get(c, {})]
                if refs:
                    d, noise = _drift(_finite(df[c]), refs)
                    if d > PSI_LIMIT + 2 * noise:  # allow twice the noise sampling alone would give, so small batches don't false-alarm
                        issues.append(f"drift: '{c}' PSI {d:.2f}")
        # row counts of a sample say nothing about table size, so sampled runs neither get nor give a volume check
        hr = [h["rows"] for h in history if h["rows"] and not h.get("source", {}).get("sampled")]
        if hr and not (source or {}).get("sampled"):
            if len(hr) < MIN_HISTORY:
                dev, lim = abs(cur["rows"] - hr[-1]) / hr[-1], VOL_PRE
            else:  # symmetric in log space. Band = 3 sd as a prediction interval for ONE new value (unbiased sd, widened by sqrt(1+1/n)):
                # the plain sd of a handful of runs underestimates spread, which made the first weeks of a dataset's life too jumpy.
                lg = np.log(hr); band = 3 * lg.std(ddof=1) * np.sqrt(1 + 1 / len(lg))
                dev, lim = abs(np.log(max(cur["rows"], 1)) - lg.mean()), max(band, np.log1p(VOL_FLOOR))
            if dev > lim:
                issues.append(f"volume: rows {hr[-1]} -> {cur['rows']}")
    if ts_col and max_age_hours is not None:
        newest, problem = _newest(df[ts_col]) if df.height else (None, None)
        if not df.height:
            issues.append(f"stale: no rows, so the newest '{ts_col}' can't be read")
        elif problem:  # never skip silently: a freshness check that does nothing is worse than none
            issues.append(f"config: timestamp column '{ts_col}' {problem}")
        else:
            age = (datetime.now(timezone.utc) - newest).total_seconds() / 3600
            if age > max_age_hours:
                issues.append(f"stale: newest '{ts_col}' is {age:.0f}h old")
    issues += validate(df, rules or [])
    return cur, issues
