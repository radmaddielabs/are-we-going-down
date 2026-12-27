import json
import math
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from doom.data import Absence, Match
from doom.model import Ratings, Settings, fit, load_settings, rates, rest_days
from doom.simulate import table

START = datetime(2026, 8, 15, 15, tzinfo=timezone.utc)
GOALS_ONLY = Settings(w_chance=0, w_odds=0)
EVEN = Ratings({"A": 1.0, "B": 1.0}, {"A": 1.0, "B": 1.0}, home_mu=1.5, away_mu=1.2)


def day(n):
    return START + timedelta(days=n)


def test_default_settings_file_matches_dataclass_and_rejects_unknown_keys(tmp_path):
    assert load_settings(Path(__file__).parents[1] / "config/settings.json") == Settings()
    bad = tmp_path / "s.json"
    bad.write_text(json.dumps({"half_life_day": 30}))
    with pytest.raises(TypeError, match="half_life_day"):
        load_settings(bad)


@pytest.mark.parametrize("bad", [
    {"w_chance": -0.1}, {"w_odds": -0.1}, {"w_chance": 0.6, "w_odds": 0.5},
    {"half_life_days": 0}, {"prior": 0}, {"sigma": -0.1},
    {"injury_cap": -0.01}, {"injury_cap": 1.01},
])
def test_impossible_settings_raise(bad):
    with pytest.raises(ValueError, match=next(iter(bad))):
        Settings(**bad)


def test_edge_settings_are_allowed():
    Settings(half_life_days=math.inf, w_chance=0.7, w_odds=0.3, sigma=0, injury_cap=0)
    Settings(w_chance=0, w_odds=0, injury_cap=1)


def test_stronger_scorer_gets_higher_attack():
    r = fit([Match("A", "B", day(0), 4, 0), Match("B", "A", day(7), 0, 3)],
            GOALS_ONLY, day(8))
    assert r.attack["A"] > 1 > r.attack["B"]
    assert r.defence["B"] > 1 > r.defence["A"]  # higher = concedes more


def test_fit_solves_the_shrinkage_equations():
    ms = [Match("A", "B", day(0), 4, 0), Match("B", "C", day(7), 1, 3),
          Match("C", "A", day(14), 2, 2)]
    s = Settings(w_chance=0, w_odds=0, half_life_days=math.inf, prior=8)
    r = fit(ms, s, day(20))
    assert r.attack["A"] == pytest.approx(
        (4 + 2 + 8) / (r.home_mu * r.defence["B"] + r.away_mu * r.defence["C"] + 8))
    assert r.defence["A"] == pytest.approx(
        (0 + 2 + 8) / (r.away_mu * r.attack["B"] + r.home_mu * r.attack["C"] + 8))
    # 1.0 really is the average club, which the "average opponent" switches rely on
    assert sum(r.attack.values()) == pytest.approx(3)
    assert sum(r.defence.values()) == pytest.approx(3)


def test_recent_games_count_more():
    # The C-D draws stop home advantage from explaining A's results
    draws = [Match(h, a, day(n), 1, 1) for h, a in ("CD", "DC") for n in (0, 100)]

    def attack(first, last):
        return fit(draws + [Match("A", "C", day(0), first, 1), Match("A", "C", day(100), last, 1)],
                   GOALS_ONLY, day(101)).attack["A"]

    assert attack(0, 3) > attack(3, 0)


def test_fit_ignores_unplayed_and_later_games():
    past = [Match("A", "B", day(0), 2, 1)]
    later = [Match("A", "C", day(9), 9, 0), Match("B", "C", day(1), None, None),
             Match("B", "A", None, None, None)]
    r = fit(past + later, GOALS_ONLY, day(5))
    assert (r.attack["C"], r.defence["C"]) == (1.0, 1.0)
    alone = fit(past, GOALS_ONLY, day(5))
    assert r.attack["A"] == pytest.approx(alone.attack["A"])


def test_a_game_counts_by_the_weight_of_the_signals_it_has():
    s = Settings(w_chance=0.3, w_odds=0.3, half_life_days=math.inf, prior=1e9)

    def home_mu(**signals):  # ratings pinned to 1, so this is the weighted mean signal
        full = Match("A", "B", day(0), 4, 4, hc=4.0, ac=4.0, ho=4.0, ao=4.0)
        return fit([full, Match("B", "A", day(1), 2, 2, **signals)], s, day(2)).home_mu

    chance, odds = dict(hc=1.0, ac=1.0), dict(ho=1.0, ao=1.0)
    assert home_mu() == pytest.approx((4 + 0.4 * 2) / 1.4)
    assert home_mu(**chance) == pytest.approx((4 + 0.4 * 2 + 0.3 * 1) / 1.7)
    assert home_mu(**odds) == pytest.approx((4 + 0.4 * 2 + 0.3 * 1) / 1.7)
    assert home_mu(**chance, **odds) == pytest.approx((4 + 0.4 * 2 + 0.6 * 1) / 2)


def test_game_with_no_usable_signal_moves_the_table_but_not_the_ratings():
    s = Settings(w_chance=0.1, w_odds=0.9)
    known = [Match("A", "B", day(0), 2, 1, hc=1.5, ac=1.0, ho=1.8, ao=0.9),
             Match("B", "A", day(3), 0, 0, ho=1.2, ao=1.3)]
    late = Match("A", "B", day(7), 0, 9)
    assert fit([*known, late], s, day(8)) == fit(known, s, day(8))
    assert table([*known, late], {}) != table(known, {})
    # nothing usable at all: every club is average, as before any game
    assert fit([late], s, day(8)) == fit([replace(late, hg=None, ag=None)], s, day(8))


def test_injury_effect_capped_and_expires():
    s = Settings(injury_cap=0.08)
    until = day(20).date()
    small = [Absence("A", "x", 0.02, until, ""), Absence("A", "y", 0.03, until, "")]
    big = [Absence("A", "x", 0.5, until, "")]

    def at(kickoff, absences, as_of=day(0)):
        return rates(Match("A", "B", kickoff, None, None), EVEN, s, absences, as_of=as_of)

    assert at(day(5), small) == pytest.approx((1.5 * 0.95, 1.2 * 1.05))
    assert at(day(5), big) == pytest.approx((1.5 * 0.92, 1.2 * 1.08))
    assert at(day(19), big) != (1.5, 1.2)
    assert at(day(20), big) == (1.5, 1.2)  # back on the day itself
    assert at(None, big) == (1.5, 1.2)
    # already back, though this unplayed game still carries an old date
    assert at(day(5), big, as_of=day(25)) == (1.5, 1.2)


def test_unknown_return_lasts_sixty_days():
    unknown = [Absence("B", "x", 0.05, None, "")]

    def at(kickoff, as_of):
        return rates(Match("A", "B", kickoff, None, None), EVEN, Settings(injury_cap=0.08), unknown,
                     as_of=as_of)

    assert at(day(59), day(0)) == pytest.approx((1.5 * 1.05, 1.2 * 0.95))
    assert at(day(60), day(0)) == (1.5, 1.2)
    with pytest.raises(ValueError, match="as_of"):
        at(day(1), None)


def test_rest_helps_the_fresher_club():
    m = Match("A", "B", day(0), None, None)
    assert rates(m, EVEN, Settings(rest_coef=0.0), rest=(7, 3)) == (1.5, 1.2)
    assert rates(m, EVEN, Settings(rest_coef=0.01), rest=(7, 3)) == pytest.approx(
        (1.5 * math.exp(0.04), 1.2 * math.exp(-0.04)))


def test_rest_days_capped_and_default_to_seven():
    ms = [Match("A", "B", day(3), None, None), Match("A", "C", day(0), 1, 0),
          Match("C", "B", day(30), None, None), Match("A", "C", None, None, None)]
    assert rest_days(ms) == [(3, 7), (7, 7), (7, 7), (7, 7)]
