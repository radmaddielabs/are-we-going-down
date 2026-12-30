import time
from datetime import datetime, timedelta, timezone
from itertools import permutations

import pytest

from doom.data import Absence, Match
from doom.model import Ratings, Settings
from doom.simulate import finish_range, play_out, relegation_odds, simulate, table

START = datetime(2026, 8, 15, 15, tzinfo=timezone.utc)
CLUBS = ["Everton"] + [f"Club{i:02d}" for i in range(1, 20)]
S = Settings()


def result(home, away, hg=None, ag=None):
    return Match(home, away, START, hg, ag)


def ratings(clubs=CLUBS, **attack):
    return Ratings({c: attack.get(c, 1.0) for c in clubs}, dict.fromkeys(clubs, 1.0), 1.5, 1.2)


def spread():
    """Club01 strongest ... Club19 weakest, Everton in the lower middle."""
    r = ratings()
    for i, c in enumerate(CLUBS[1:]):
        r.attack[c] = 1.4 - 0.04 * i
    r.attack["Everton"] = 0.9
    return r


def season(played=0):
    """All 380 games; the first `played` finished 1-1."""
    pairs = sorted(permutations(CLUBS, 2), key=lambda p: (CLUBS.index(p[0]) * 7
                                                         + CLUBS.index(p[1]) * 11) % 20)
    return [Match(h, a, START + timedelta(days=i * 0.7), *((1, 1) if i < played else (None, None)))
            for i, (h, a) in enumerate(pairs)]


def wins(club, count, over="Filler"):
    return [result(club, over, 1, 0)] * count


def odds(matches, r, s=S, n=4000, seed=1, **kw):
    return relegation_odds(matches, r, s, kw.pop("absences", ()), kw.pop("deductions", {}),
                           n, seed, **kw)


def test_table_breaks_ties_on_gd_then_goals():
    rows = table([result("A", "X", 1, 0), result("B", "X", 3, 0), result("C", "X", 4, 1),
                  result("D", "X")], {})
    assert rows == [("C", 3, 3, 4), ("B", 3, 3, 3), ("A", 3, 1, 1), ("D", 0, 0, 0),
                    ("X", 0, -7, 1)]


def test_deduction_moves_club_down():
    ms = [result("A", "B", 1, 0), result("C", "D", 0, 0)]
    assert [r[0] for r in table(ms, {})][0] == "A"
    assert table(ms, {"A": 6})[-1] == ("A", -3, 1, 1)
    with pytest.raises(ValueError, match="Evertn"):
        table(ms, {"Evertn": 6})


def test_deduction_raises_relegation_odds():
    ms = season(190)
    assert odds(ms, ratings(), deductions={"Everton": 10})["Everton"] > \
        odds(ms, ratings())["Everton"] + 0.2


def test_simulation_is_repeatable():
    ms, r = season(190), spread()
    first = simulate(ms, r, S, (), {}, n=2000, seed=5)
    assert first == simulate(ms, r, S, (), {}, n=2000, seed=5)
    assert first != simulate(ms, r, S, (), {}, n=2000, seed=6)
    assert first.pct == 100 * odds(ms, r, n=2000, seed=5)["Everton"]


def test_relegation_probabilities_sum_to_three():
    p = odds(season(190), spread())
    assert set(p) == set(CLUBS)
    assert sum(p.values()) == pytest.approx(3, abs=0.001)
    assert p["Club19"] > p["Everton"] > p["Club01"]


def test_identical_clubs_have_equal_odds():
    for p in odds(season(), ratings(), n=20000).values():
        assert p == pytest.approx(0.15, abs=0.012)


def test_complete_ties_are_broken_at_random():
    clubs = ["Everton", "A", "B", "C", "D", "E"]
    finished = [result(h, a, 0, 0) for h, a in permutations(clubs, 2)]
    for p in odds(finished, ratings(clubs)).values():
        assert p == pytest.approx(0.5, abs=0.03)


def test_more_sigma_moves_extremes_towards_middle():
    certain = odds(season(190), spread(), Settings(sigma=0))
    unsure = odds(season(190), spread(), Settings(sigma=0.4))
    assert unsure["Club19"] < certain["Club19"]
    assert unsure["Club01"] > certain["Club01"]


def test_injuries_raise_relegation_odds():
    ms = season(190)
    out = [Absence("Everton", "x", 0.5, (START + timedelta(days=400)).date(), "")]
    assert odds(ms, ratings(), absences=out)["Everton"] > odds(ms, ratings())["Everton"]


def test_switches_that_change_nothing_give_identical_draws():
    ms, r = season(190), ratings()  # every club is already average
    base = odds(ms, r)
    assert odds(ms, r, neutral_opponents=True) == base
    assert odds(ms, r, average_rivals=True) == base


def test_each_switch_leaves_the_others_games_alone():
    r = spread()

    # All clubs are level, so every one of them is a rival
    own = [m for m in season() if "Everton" in (m.home, m.away)]
    others = [m for m in season() if m not in own] + [result("Everton", "Club01", 0, 0)]
    assert odds(own, r, average_rivals=True) == odds(own, r)
    assert odds(own, r, neutral_opponents=True) != odds(own, r)
    assert odds(others, r, neutral_opponents=True) == odds(others, r)
    assert odds(others, r, average_rivals=True) != odds(others, r)


def test_neutral_opponents_helps_against_strong_opponents():
    r = ratings(**dict.fromkeys(CLUBS[1:], 1.4))
    ms = season(190)
    assert odds(ms, r, neutral_opponents=True)["Everton"] < odds(ms, r)["Everton"] - 0.1


def test_average_rivals_hurts_when_rivals_are_weak():
    r = ratings(**dict.fromkeys(CLUBS[1:4], 0.6))
    ms = season()  # all level, so all are rivals
    # A modest rise, as Everton's own games are still against the weak versions
    assert odds(ms, r, average_rivals=True)["Everton"] > odds(ms, r)["Everton"] + 0.02


@pytest.mark.parametrize("switch", [{}, {"neutral_opponents": True}, {"average_rivals": True}])
def test_unknown_club_raises(switch):
    with pytest.raises(ValueError, match="Evertn"):
        odds(season(), ratings(), club="Evertn", **switch)


def test_rest_coef_favours_the_rested_club():
    clubs = ["Everton", "Busy", *CLUBS[1:7]]
    ms = []
    for week, opponent in enumerate(CLUBS[1:7]):  # each opponent played two days earlier
        day = START + timedelta(days=7 * week)
        ms += [Match(opponent, "Busy", day - timedelta(days=2), 0, 0),
               Match("Everton", opponent, day, None, None)]
    r = ratings(clubs)
    assert odds(ms, r, Settings(rest_coef=0.05))["Everton"] < odds(ms, r)["Everton"] - 0.02


def test_average_rivals_only_covers_clubs_within_ten_points():
    clubs = ["Everton", "Near", "Far", "P", "Q", "Filler"]
    ms = wins("Near", 3) + [result("Near", "P", 0, 0)] + wins("Far", 4) + \
        wins("P", 9) + wins("Q", 9) + [result("Everton", "Filler")]
    # Everton 0, Near 10, Far 12
    for club, changes in (("Near", True), ("Far", False)):
        games = ms + [result(club, "P")] * 6
        r = ratings(clubs, **{club: 3.0})
        assert (odds(games, r, average_rivals=True) != odds(games, r)) is changes


def test_position_and_gap():
    clubs = {"A": 5, "B": 4, "C": 3, "D": 1}
    ms = [m for c, k in clubs.items() for m in wins(c, k)]  # Filler bottom on 0
    r = ratings([*clubs, "Filler"])

    def of(club):
        o = simulate(ms + [result("A", "D")], r, S, (), {}, club=club, n=10)
        return o.position, o.points, o.gap

    assert of("B") == (2, 12, 3)  # 18th-place equivalent is C on 9
    assert of("D") == (4, 3, -9)  # in the bottom three: behind B on 12


def test_settled_safe_and_down():
    clubs = ["Everton", "A", "B", "C", "D"]

    def settled(ms):
        return simulate(ms, ratings([*clubs]), S, (), {}, n=200)

    # Everton 3 points; B, C, D can reach at most 3, 1, 1
    level = [result("Everton", "A", 1, 0), result("C", "D", 0, 0), result("B", "A")]
    assert settled(level).settled is None  # B can still draw level
    clear = [result("Everton", "A", 1, 0), result("C", "D", 0, 0), result("B", "A", 0, 0)]
    o = settled(clear)
    assert (o.settled, o.pct) == ("safe", 0)

    # Two of the five stay up. Everton can reach 3.
    behind = [result("A", "C", 1, 0), result("A", "D", 0, 0), result("B", "C", 1, 0),
              result("Everton", "D")]
    assert settled(behind).settled is None  # B's 3 can be equalled
    o = settled(behind + [result("B", "C", 0, 0)])
    assert (o.settled, o.pct) == ("down", 100)


def test_full_run_under_five_seconds():
    started = time.perf_counter()
    simulate(season(180), spread(), S, (), {})
    assert time.perf_counter() - started < 5


def test_what_if_fixes_one_game_and_nothing_else():
    ms, r = season(190), spread()
    game = next(m for m in ms if m.hg is None and m.home == "Everton")
    win, draw, lose = (odds(ms, r, what_if={game: score}) for score in ((1, 0), (1, 1), (0, 1)))
    assert win["Everton"] < draw["Everton"] < lose["Everton"]
    assert win["Everton"] <= odds(ms, r)["Everton"] <= lose["Everton"]
    assert odds(ms, r, what_if={}) == odds(ms, r)
    # A rival that loses to us is worse off than one that beats us
    assert win[game.away] >= lose[game.away]


def test_outcome_carries_every_clubs_odds():
    ms, r = season(190), spread()
    assert simulate(ms, r, S, (), {}, n=2000, seed=5).odds == odds(ms, r, n=2000, seed=5)


def test_finishes_agree_with_the_relegation_odds():
    ms, r = season(190), spread()
    seen = play_out(ms, r, S, (), {}, 4000, 1)
    assert seen.odds == odds(ms, r)
    for club, shares in seen.finishes.items():
        assert len(shares) == 20 and sum(shares) == pytest.approx(1)
        assert sum(shares[-3:]) == pytest.approx(seen.odds[club])
    for place in zip(*seen.finishes.values()):
        assert sum(place) == pytest.approx(1)  # one club in each place


def test_watching_games_changes_nothing_else():
    ms, r = season(190), spread()
    game = next(m for m in ms if m.hg is None and m.home == "Club01" and m.away == "Club19")
    plain = simulate(ms, r, S, (), {}, n=2000, seed=5)
    watched = simulate(ms, r, S, (), {}, n=2000, seed=5, watch=[game])
    assert (watched.pct, watched.odds, watched.finish) == (plain.pct, plain.odds, plain.finish)
    assert plain.results == {} and list(watched.results) == [game]
    win, draw, lose = watched.results[game]
    assert win > lose and win + draw + lose == pytest.approx(1)


def test_finish_range():
    assert finish_range([0.05, 0.05, 0.3, 0.2, 0.3, 0.1]) == (4, 2, 5)
    assert finish_range([0, 1, 0]) == (2, 2, 2)
