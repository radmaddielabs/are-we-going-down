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
from doom.simulate import Seasons, table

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


def test_near_ties_go_to_the_setting_closest_to_the_starting_values():
    near = replace(backtest.STARTING, half_life_days=90)
    far = replace(backtest.STARTING, half_life_days=30, prior=1)
    assert backtest.pick([near, far], [0.9503, 0.9500]) == near
    assert backtest.pick([near, far], [0.9520, 0.9500]) == far


def test_sigma_only_moves_off_the_starting_value_on_clear_evidence():
    base = np.array([0.05, 0.06, 0.04, 0.05, 0.05])
    noise = np.array([0.002, -0.003, 0.001, -0.002, 0.001])
    briers = np.column_stack([base] * len(backtest.SIGMAS))
    first = 0
    briers[:, first] = base + noise - 0.0003  # best on average, but within noise
    assert backtest.pick_sigma(briers) == 0.12
    briers[:, first] = base - 0.004  # better in every season
    assert backtest.pick_sigma(briers) == backtest.SIGMAS[first]


def test_rest_stays_off_unless_it_helps_on_both_sets():
    off = backtest.RESTS.index(0.0)
    flat = np.full(len(backtest.RESTS), 0.95)
    better = flat.copy()
    better[off + 1] = 0.94
    assert backtest.pick_rest(better, flat) == 0
    assert backtest.pick_rest(flat, better) == 0
    assert backtest.pick_rest(better, better) == backtest.RESTS[off + 1]


def test_late_signals_are_blanked_for_the_last_games_seen():
    ms = season()
    late = backtest.as_seen(ms, CUTOFF, late=7)
    full = backtest.as_seen(ms, CUTOFF)
    assert late[:13] == full[:13] and late[20:] == full[20:]
    assert all((m.hg, m.ag) == (2, 1) and m.hc is m.ac is m.hsot is m.ho is m.ao is None
               for m in late[13:20])
    # the old rule used the score itself, at full weight
    old = backtest.as_seen(ms, CUTOFF, late=7, old_rule=True)
    assert all((m.hc, m.ac, m.ho, m.ao) == (2, 1, 2, 1) for m in old[13:20])


def test_shots_that_have_not_arrived_do_not_set_the_goals_per_shot():
    ms = season()
    ms[19] = replace(ms[19], hsot=50, asot=50)
    first = backtest.as_seen(ms, CUTOFF, late=1)[0]
    assert (first.hc, first.ac) == pytest.approx((5 * 3 / 9, 4 * 3 / 9))


def test_bottom_three_odds_by_hand(monkeypatch):
    # A beats everyone, B all but A and so on, so D, E and F are the bottom three
    ms = [replace(m, hg=int(m.home < m.away), ag=int(m.home > m.away)) for m in season()]
    monkeypatch.setattr(backtest, "load_season", lambda code: ms)
    odds = backtest.bottom_three_odds("x", 3, 0.8)
    assert odds == pytest.approx(dict(A=0.2, B=0.2, C=0.2, D=0.8, E=0.8, F=0.8))  # adds up to 3


def test_result_rate_losses_by_hand(monkeypatch):
    # 20 games seen: 10 home wins, 5 draws, 5 away wins. Later: 6 home wins, 4 draws.
    scores = [(1, 0)] * 10 + [(1, 1)] * 5 + [(0, 1)] * 5 + [(1, 0)] * 6 + [(1, 1)] * 4
    ms = [replace(m, hg=h, ag=a) for m, (h, a) in zip(season(), scores)]
    monkeypatch.setattr(backtest, "load_season", lambda code: ms)
    monkeypatch.setattr(backtest, "CUTOFFS", (CUTOFF,))
    assert backtest.result_rate_losses("x") == pytest.approx(0.6 * np.log(2) + 0.4 * np.log(4))


def test_interval_by_hand():
    assert backtest.interval([0.3, 0.3, 0.3]) == pytest.approx((0.3, 0.3))
    # two seasons: resampled means are 0, 0.5, 1 with chances 1/4, 1/2, 1/4
    assert backtest.interval([0, 1]) == (0, 1)
    # one odd season in ten: means of 0 (35% of the time) up to 0.3 (98.7% at or below)
    assert backtest.interval([1] + [0] * 9) == pytest.approx((0, 0.3))


def test_finish_scores_by_hand(monkeypatch):
    # F, bottom at the cutoff, wins every game still to come, so places move
    ms = season()
    ms[20:] = [replace(m, hg=9 * (m.home == "F"), ag=9 * (m.away == "F"))
               if "F" in (m.home, m.away) else m for m in ms[20:]]
    monkeypatch.setattr(backtest, "load_season", lambda code: ms)
    shares = (0, 0.5, 0.5, 0, 0, 0)  # 2nd to 3rd, middle 2nd
    monkeypatch.setattr(backtest, "play_out",
                        lambda *a, **k: Seasons({}, dict.fromkeys("ABCDEF", shares), {}))
    got = backtest.finish_scores("x", S, cutoffs=(CUTOFF,))
    assert got.shape == (6, 4)
    assert got[:, 0] == pytest.approx([1] * 6)
    assert got[:, 1].sum() == 2
    assert got[:, 2].sum() == 11  # real places 1 to 6 against 2
    now, end = ([row[0] for row in table(games, {})]
                for games in (backtest.as_seen(ms, CUTOFF), ms))
    assert got[:, 3].sum() == sum(abs(now.index(c) - end.index(c)) for c in end) > 0


@pytest.mark.parametrize("row, passes", [
    ((0.89, 1, 1.9, 2.0), False),  # 0.11 more in range than promised
    ((0.89, 0.8, 1.9, 2.0), True),
    ((0.89, 0.7, 1.9, 2.0), False),
    ((0.89, 0.89, 2.0, 2.0), False),  # no better than staying put
])
def test_finishes_pass_on_the_confirm_seasons_only(monkeypatch, row, passes):
    bad = (1, 0, 9, 0)
    monkeypatch.setattr(backtest, "finish_scores",
                        lambda code, s: np.array([row if code in backtest.CONFIRM else bad]))
    assert backtest.check_finishes(S) is passes
