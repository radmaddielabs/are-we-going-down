import sys
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))
import backtest
from doom.data import Match
from doom.model import Settings

START = datetime(2024, 8, 17, 15, tzinfo=timezone.utc)
CUTOFF = 2  # 20 games seen, 10 left
S = Settings(w_chance=0.3, w_odds=0.3, rest_coef=0.01)


def season():
    """Six clubs, 30 games, one a day. The home side always wins 2-1."""
    return [Match(h, a, START + timedelta(days=i), 2, 1, hsot=5, asot=4, ho=1.6, ao=1.1)
            for i, (h, a) in enumerate(permutations("ABCDEF", 2))]


def rewritten(m):
    return replace(m, hg=0, ag=9, hsot=0, asot=20, ho=0.1, ao=6.0, hc=0.0, ac=9.0)


def test_fit_never_sees_matches_after_cutoff():
    ms = season()
    changed = ms[:20] + [rewritten(m) for m in ms[20:]]
    seen = backtest.as_seen(ms, CUTOFF)
    assert backtest.as_seen(changed, CUTOFF) == seen
    assert [m.hg is None for m in seen] == [False] * 20 + [True] * 10
    assert backtest.forecast(changed, CUTOFF, S, n=200) == backtest.forecast(ms, CUTOFF, S, n=200)
    # the check has teeth: an earlier result does change the forecast
    earlier = [rewritten(ms[0])] + ms[1:]
    assert backtest.forecast(earlier, CUTOFF, S, n=200) != backtest.forecast(ms, CUTOFF, S, n=200)


def test_cutoff_goes_by_kickoff_not_file_order():
    ms = season()
    assert backtest.as_seen(ms[::-1], CUTOFF) == backtest.as_seen(ms, CUTOFF)


def test_chance_quality_is_shots_on_target_at_the_rate_seen_so_far():
    ms = [replace(m, hc=9.0, ac=9.0) for m in season()]  # any real xG is ignored
    ms[25] = replace(ms[25], hg=50)
    first = backtest.as_seen(ms, CUTOFF)[0]
    assert (first.hc, first.ac) == pytest.approx((5 * 3 / 9, 4 * 3 / 9))


def test_perfect_forecast_scores_zero(monkeypatch):
    ms = season()
    down = {"D", "E", "F"}
    monkeypatch.setattr(backtest, "load_season", lambda code: ms)
    monkeypatch.setattr(backtest, "relegated", lambda code, matches: down)
    monkeypatch.setattr(backtest, "rates", lambda *a, **k: (40.0, 1e-12))
    monkeypatch.setattr(backtest, "relegation_odds",
                        lambda *a, **k: {c: float(c in down) for c in "ABCDEF"})
    assert backtest.score(["x"], S, cutoffs=(CUTOFF,)) == pytest.approx(
        {"log_loss": 0, "brier": 0}, abs=1e-9)


def test_result_probabilities():
    p = backtest.result_probabilities(np.array([1.0, 2.0]), np.array([1.0, 0.5]))
    assert p.sum(axis=1) == pytest.approx([1, 1])
    assert p[0] == pytest.approx([0.34574, 0.30851, 0.34574], abs=1e-4)
    assert p[1, 0] > p[1, 1] > p[1, 2]


def test_scores_by_hand(monkeypatch):
    monkeypatch.setattr(backtest, "load_season", lambda code: season())
    monkeypatch.setattr(backtest, "relegated", lambda code, matches: {"D", "E", "F"})
    monkeypatch.setattr(backtest, "rates", lambda *a, **k: (1.0, 1.0))
    monkeypatch.setattr(backtest, "relegation_odds", lambda *a, **k: dict.fromkeys("ABCDEF", 0.5))
    got = backtest.score(["x"], S, cutoffs=(CUTOFF,))
    assert got["log_loss"] == pytest.approx(-np.log(0.34574), abs=1e-4)
    assert got["brier"] == pytest.approx(0.25)


def test_relegated_uses_real_points_deductions():
    # A, B and C win at home, D, E and F lose at home
    ms = [replace(m, hg=3 if m.home in "ABC" else 0, ag=0 if m.home in "ABC" else 1)
          for m in season()]
    assert backtest.relegated("2425", ms) == {"D", "E", "F"}
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(backtest.DEDUCTIONS, "2425", {"A": 99})
        assert "A" in backtest.relegated("2425", ms)


@pytest.mark.parametrize("factor, expected", [
    ("chance quality", dict(w_chance=0, w_odds=0.25)),
    ("odds", dict(w_chance=0.2 / 0.4, w_odds=0)),
])
def test_removing_a_factor_shares_its_weight_out(factor, expected):
    s = backtest.without(factor, Settings(w_chance=0.2, w_odds=0.2 if factor != "odds" else 0.6))
    assert (s.w_chance, s.w_odds) == pytest.approx((expected["w_chance"], expected["w_odds"]))


def test_removing_the_only_signal_leaves_goals():
    s = backtest.without("odds", Settings(w_chance=0, w_odds=1))
    assert (s.w_chance, s.w_odds) == (0, 0)


def test_near_ties_go_to_the_setting_closest_to_the_defaults():
    near, far = Settings(half_life_days=90), Settings(half_life_days=30, prior=1)
    assert backtest.pick([near, far], [0.9503, 0.9500]) == near
    assert backtest.pick([near, far], [0.9520, 0.9500]) == far


def test_sigma_only_moves_off_the_default_on_clear_evidence():
    base = np.array([0.05, 0.06, 0.04, 0.05, 0.05])
    noise = np.array([0.002, -0.003, 0.001, -0.002, 0.001])
    briers = np.column_stack([base] * len(backtest.SIGMAS))
    first = 0
    briers[:, first] = base + noise - 0.0003  # best on average, but within noise
    assert backtest.pick_sigma(briers) == 0.12
    briers[:, first] = base - 0.004  # better in every season
    assert backtest.pick_sigma(briers) == backtest.SIGMAS[first]
