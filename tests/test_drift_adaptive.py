"""The drift reference is the pooled recent runs, so it follows legitimate trends and rhythms but still catches sudden changes."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "eval"))
from longrun import frac, series  # noqa: E402


def test_follows_trends_and_rhythms_but_flags_a_sudden_change():
    stable = [series("stable", s, 70) for s in range(2)]
    growth = [series("growth".replace("growth", "slow growth"), s, 70) for s in range(2)]
    weekly = [series("weekly rhythm", s, 70) for s in range(2)]
    shift = [series("level shift", s, 90, shift_at=40) for s in range(2)]
    assert frac(stable, 5, 70, "drift") == 0                                  # nothing to see
    assert frac(growth, 15, 70, "drift") < 0.2                                # slow growth is the new normal, not a permanent alarm (was 100%)
    assert frac(weekly, 15, 70, "drift") < 0.1                                # a weekly rhythm is not drift (was 13%)
    assert frac(shift, 40, 44, "drift") == 1.0                                # a real level change is flagged on its first runs...
    assert frac(shift, 70, 90, "drift") < 0.1                                 # ...and accepted as the new normal after about two weeks, no manual reset
    assert frac(shift, 5, 40, "drift") == 0
