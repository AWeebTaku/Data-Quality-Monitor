"""Tune thresholds one at a time on seeds 0-99, then validate the chosen set on held-out seeds 1000-1199.
Each threshold only governs one issue type, so we count false positives of that type only."""
import sys, numpy as np
import dqm.core as core
import run_eval as E

E.SEEDS = 100
GRID = {"PSI_LIMIT": ([.03, .05, .08, .1, .15, .25], ["mean shift", "variance"], "drift"),
        "NULL_FLOOR": ([.01, .02, .03, .05], ["missing"], "missing"),
        "DUP_FLOOR": ([.003, .005, .01, .02], ["duplicates"], "duplicates")}


def measure(kinds, prefix, volatile):
    """(false-positive rate of `prefix` issues on clean batches, {kind,sev: detection rate})"""
    E.VOLATILE = volatile; core.MIN_HISTORY = 5
    fp, det, n = 0, {}, 0
    for seed in range(E.SEED0, E.SEED0 + E.SEEDS):
        rng = np.random.default_rng(seed); hist = []
        for _ in range(E.HIST):
            p, _ = core.check(E.batch(rng), hist, key=["id"]); hist.append(p)
        test = E.batch(rng)
        fp += any(i.startswith(prefix) for i in core.check(test, hist, key=["id"])[1])
        for k in kinds:
            for s in E.SWEEP[k]:
                iss = core.check(E.inject(test, k, s, rng), hist, key=["id"])[1]
                det[(k, s)] = det.get((k, s), 0) + any(i.startswith(prefix) for i in iss)
    return fp / E.SEEDS, {k: v / E.SEEDS for k, v in det.items()}


if __name__ == "__main__" and "validate" not in sys.argv:
    for name, (vals, kinds, prefix) in GRID.items():
        default = getattr(core, name)
        print(f"\n== {name} ({prefix}) ==")
        for v in vals:
            setattr(core, name, v)
            fs, d = measure(kinds, prefix, False); fv, _ = measure(kinds, prefix, True)
            print(f"{v:<6} FPR stable {fs:.0%} volatile {fv:.0%} | " + " ".join(f"{k[1]}:{x:.0%}" for k, x in d.items()))
        setattr(core, name, default)


def validate():
    """Held-out seeds; old vs new defaults; large and small batches."""
    E.SEED0, E.SEEDS = 1000, 200
    sets = {"old": dict(PSI_LIMIT=.25, NULL_FLOOR=.05, DUP_FLOOR=.02), "new": dict(PSI_LIMIT=.03, NULL_FLOOR=.02, DUP_FLOOR=.005)}
    for nr in [(1500, 2500), (150, 250)]:
        E.NRANGE = nr
        for tag, vals in sets.items():
            for k, v in vals.items(): setattr(core, k, v)
            line = []
            for name, (_, kinds, prefix) in GRID.items():
                fs, d = measure(kinds, prefix, False); fv, _ = measure(kinds, prefix, True)
                line.append(f"{prefix}: FPR {fs:.0%}/{fv:.0%} det " + ",".join(f"{x:.0%}" for x in d.values()))
            print(f"n={nr} {tag}: " + " | ".join(line))

if __name__ == "__main__" and "validate" in sys.argv:
    validate()
