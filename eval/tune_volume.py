"""Row-count cutoff: flat (vs last run) vs adaptive (vs history band), on wide- and tight-volume feeds."""
import numpy as np
import dqm.core as core
import run_eval as E

E.SEEDS = 150
KINDS, SEVS = ["volume", "volume up"], {"volume": [.1, .2, .3, .5], "volume up": [.1, .2, .3, .5]}


def go(seed0, nrange, min_hist):
    E.SEED0, E.NRANGE, core.MIN_HISTORY = seed0, nrange, min_hist
    fp, det = 0, {}
    for seed in range(seed0, seed0 + E.SEEDS):
        rng = np.random.default_rng(seed); hist = []
        for _ in range(E.HIST):
            p, _ = core.check(E.batch(rng), hist, key=["id"]); hist.append(p)
        test = E.batch(rng)
        fp += any(i.startswith("volume") for i in core.check(test, hist, key=["id"])[1])
        for k in KINDS:
            for s in SEVS[k]:
                det[(k, s)] = det.get((k, s), 0) + any(i.startswith("volume") for i in core.check(E.inject(test, k, s, rng), hist, key=["id"])[1])
    return fp / E.SEEDS, " ".join(f"{'-' if k == 'volume' else '+'}{s:.0%}:{v / E.SEEDS:.0%}" for (k, s), v in det.items())


if __name__ == "__main__":
    import sys
    seed0 = 1000 if "validate" in sys.argv else 0
    for label, nr in [("wide (1.5k-2.5k)", (1500, 2500)), ("tight (1.95k-2.05k)", (1950, 2050))]:
        print(f"\n## {label}")
        for pre in [.2, .3, .4, .5]:
            core.VOL_PRE = pre; f, d = go(seed0, nr, 10**9); print(f"flat {pre:<5} FPR {f:.0%} | {d}")
        core.VOL_PRE = .5
        for fl in [.03, .05, .1, .15, .2]:
            core.VOL_FLOOR = fl; f, d = go(seed0, nr, 5); print(f"adaptive floor {fl:<5} FPR {f:.0%} | {d}")
