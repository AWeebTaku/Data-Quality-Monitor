"""Long-run behaviour: does the drift check follow data that legitimately trends, without going blind to real changes?
`uv run python eval/longrun.py` simulates 120 daily runs per scenario (5 seeds) and prints how often drift is flagged in each phase.
Production keeps the first profile plus the 59 most recent; this mirrors that."""
import numpy as np, polars as pl
import dqm.core as core

RUNS = 120


def series(scenario: str, seed: int, runs: int = RUNS, shift_at: int = 60) -> list[list[str]]:
    rng = np.random.default_rng(seed); hist, flags = [], []
    for t in range(runs):
        n, mu, weekend = 2000, 100.0, t % 7 in (5, 6)
        if scenario == "slow growth": mu += 15 * 0.02 * t                        # +0.02 sd per run: 2.4 sd after 120 runs
        if scenario == "level shift": mu += 15 * (1.0 if t >= shift_at else 0.0)  # +1 sd, permanent
        if scenario == "weekly rhythm": n = int(2000 * (0.6 if weekend else 1.0)); mu += 3 * weekend
        nulls = 0.10 if (scenario == "weekly rhythm" and weekend) else 0.03
        df = pl.DataFrame({"id": np.arange(n), "amt": rng.normal(mu, 15, n), "note": np.where(rng.random(n) < nulls, None, "x").tolist()})
        h = hist[:1] + hist[-59:] if len(hist) > 60 else hist
        p, issues = core.check(df, h, key=["id"]); hist.append(p); flags.append(issues)
    return flags


def frac(allf, lo, hi, prefix):
    return float(np.mean([any(i.startswith(prefix) for i in f) for fl in allf for f in fl[lo:hi]]))


if __name__ == "__main__":
    for scenario in ["stable", "slow growth", "level shift", "weekly rhythm"]:
        allf = [series(scenario, s) for s in range(5)]
        if scenario == "level shift":
            print(f"{scenario:14} drift flagged: before shift {frac(allf,10,60,'drift'):.0%} | first week after {frac(allf,60,67,'drift'):.0%} | "
                  f"weeks 2-4 {frac(allf,67,90,'drift'):.0%} | after that {frac(allf,90,120,'drift'):.0%}")
        else:
            print(f"{scenario:14} drift flagged: runs 10-40 {frac(allf,10,40,'drift'):.0%} | 40-80 {frac(allf,40,80,'drift'):.0%} | 80-120 {frac(allf,80,120,'drift'):.0%}"
                  f"   volume {frac(allf,10,120,'volume'):.0%}   missing {frac(allf,10,120,'missing'):.0%}")
