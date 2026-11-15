"""Seeded-anomaly evaluation. `uv run python eval/run_eval.py` -> prints and writes eval/RESULTS.md.
Each seed builds a history of clean batches (random size, sampling noise), then one test batch is checked clean
and with each anomaly injected. Detection = any issue of the expected type; false positive = any issue on clean."""
import math, pathlib
import numpy as np, polars as pl
import dqm.core as core

SEEDS, HIST = 200, 12
SD, BASE_NULL = 15, 0.03


SEED0 = 0
NRANGE = (1500, 2500)  # batch size range
VOLATILE = False  # if True, the baseline null rate of 'note' wanders 1-9% per batch (day-to-day noise)


def batch(rng):
    n = int(rng.integers(*NRANGE))
    note = pl.Series(np.where(rng.random(n) < (rng.uniform(.01, .09) if VOLATILE else BASE_NULL), None, "x").tolist(), dtype=pl.String)
    return pl.DataFrame({"id": np.arange(n), "amt": rng.normal(100, SD, n), "cat": rng.choice(list("abc"), n), "note": note})


def inject(df, kind, sev, rng):
    n = df.height
    if kind == "missing":  # extra nulls at rate `sev` in 'note'
        m = rng.random(n) < sev
        return df.with_columns(pl.when(pl.Series(m)).then(None).otherwise(pl.col("note")).alias("note"))
    if kind == "duplicates":
        k = int(n * sev); return pl.concat([df.head(n - k), df.head(k)])
    if kind == "mean shift":  # sev in SDs
        return df.with_columns(pl.col("amt") + sev * SD)
    if kind == "variance":
        return df.with_columns((pl.col("amt") - 100) * sev + 100)
    if kind == "volume":
        return df.head(int(n * (1 - sev)))
    if kind == "volume up":  # extra fresh rows
        k = int(n * sev); return pl.concat([df, df.head(k).with_columns(pl.col("id") + n)])
    if kind == "type change": return df.with_columns(pl.col("amt").cast(pl.Utf8))
    if kind == "column dropped": return df.drop("cat")


PREFIX = {"missing": "missing", "duplicates": "duplicates", "mean shift": "drift", "variance": "drift",
          "volume": "volume", "volume up": "volume", "type change": "schema", "column dropped": "schema"}
SWEEP = {"missing": [.01, .02, .05, .10, .25], "duplicates": [.005, .01, .02, .05, .15],
         "mean shift": [.1, .25, .5, 1, 2], "variance": [1.2, 1.5, 2], "volume": [.1, .2, .3, .4, .6], "volume up": [.2, .3, .6],
         "type change": [None], "column dropped": [None]}


def wilson(k, n, z=1.96):
    p = k / n; d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d; h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0, c - h), min(1, c + h)


def run(hist_len, mode):
    """mode 'adaptive' (default) or 'fixed' (adaptive thresholds off). Returns (fpr_k, det{(kind,sev):k})."""
    core.MIN_HISTORY = 10**9 if mode == "fixed" else 5
    fp, det = 0, {(k, s): 0 for k, v in SWEEP.items() for s in v}
    for seed in range(SEED0, SEED0 + SEEDS):
        rng = np.random.default_rng(seed); hist = []
        for _ in range(hist_len):
            p, _ = core.check(batch(rng), hist, key=["id"]); hist.append(p)
        test = batch(rng)
        fp += bool(core.check(test, hist, key=["id"])[1])
        for (k, s) in det:
            _, iss = core.check(inject(test, k, s, rng), hist, key=["id"])
            det[(k, s)] += any(i.startswith(PREFIX[k]) for i in iss)
    return fp, det


def pct(k, n=SEEDS): return f"{k / n:.0%}"


def cell(k): return f"{pct(k)} ({wilson(k, SEEDS)[0]:.1%}-{wilson(k, SEEDS)[1]:.1%})"


def main():
    out = [f"# Detection quality\n\n{SEEDS} seeds per cell. Clean batches have random size (1.5k-2.5k rows) and a {BASE_NULL:.0%} baseline null rate in `note`.\n"]
    (fp_a, det_a), (fp_f, det_f) = run(HIST, "adaptive"), run(HIST, "fixed")
    out += [f"## Detection rate by anomaly and severity (history = {HIST} runs)\n", "| anomaly | severity | adaptive | fixed thresholds |", "|---|---|---|---|"]
    for (k, s), v in det_a.items():
        out.append(f"| {k} | {'' if s is None else s} | {pct(v)} | {pct(det_f[(k, s)])} |")
    out += ["\n## False-positive rate on clean batches (95% Wilson CI)\n", "| history length | adaptive | fixed thresholds |", "|---|---|---|"]
    for h in (3, 5, 12, 30):
        fa, ff = (fp_a, fp_f) if h == HIST else (run(h, "adaptive")[0], run(h, "fixed")[0])
        out.append(f"| {h} | {cell(fa)} | {cell(ff)} |")
    global VOLATILE
    VOLATILE = True
    out += ["\n## False-positive rate when the baseline null rate is volatile (1-9% per batch)\n", "| history length | adaptive | fixed thresholds |", "|---|---|---|"]
    for h in (5, 12, 30):
        fa, ff = run(h, "adaptive")[0], run(h, "fixed")[0]
        out.append(f"| {h} | {cell(fa)} | {cell(ff)} |")
    VOLATILE = False
    # overall precision at the default setting: every anomaly cell is a positive, every clean batch a negative
    tp = sum(det_a.values()); pos = SEEDS * len(det_a)
    out.append(f"\nOverall (adaptive, history {HIST}): recall {tp / pos:.1%} over {len(det_a)} anomaly settings, "
               f"precision {tp / (tp + fp_a):.1%} when each clean batch is paired with one anomalous batch per setting.")
    text = "\n".join(out); print(text)
    pathlib.Path(__file__).with_name("RESULTS.md").write_text(text + "\n")


if __name__ == "__main__":
    main()
