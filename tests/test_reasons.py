import ast
from datetime import date, datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path

import pytest

from doom import reasons as why
from doom.data import Absence, Match
from doom.model import Ratings, Settings, fit
from doom.simulate import simulate

START = datetime(2026, 8, 15, 15, tzinfo=timezone.utc)
SRC = Path(__file__).parents[1] / "src/doom"


def day(n):
    return START + timedelta(days=n)


def played(results):
    """Everton's results in order, e.g. "WDL". Home and away alternate."""
    scores = {"W": (2, 0), "D": (1, 1), "L": (0, 2)}
    games = []
    for i, letter in enumerate(results):
        us, them = scores[letter]
        games.append(Match("Everton", "Leeds", day(i), us, them) if i % 2
                     else Match("Leeds", "Everton", day(i), them, us))
    return games


@pytest.mark.parametrize("module", ["data", "model", "simulate", "reasons"])
def test_number_modules_do_not_import_mood(module):
    imported = set()
    for node in ast.walk(ast.parse((SRC / f"{module}.py").read_text())):
        if isinstance(node, ast.Import):
            imported |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            imported |= {f"{node.module}.{alias.name}" for alias in node.names}
    assert not [name for name in imported if "mood" in name or "build" in name]


@pytest.mark.parametrize("results, text", [
    ("", "No games played yet."),
    ("W", "Won the last one."),
    ("LW", "Won the last one."),
    ("LWW", "Two wins in a row."),
    ("DWWW", "Three wins in a row."),
    ("LDWDW", "Unbeaten in four."),
    ("LDWW", "Unbeaten in three."),
    ("D", "Drew the last one."),
    ("WLD", "Drew the last one."),
    ("LWDD", "Unbeaten in three."),
    ("WLDLDLLL", "Seven without a win."),
    ("WLLL", "Three defeats in a row."),
    ("WLL", "Two defeats in a row."),
    ("WDL", "Lost the last one."),
    ("DDD", "Three without a win."),
    ("W" + "L" * 25, "25 defeats in a row."),
])
def test_form_text(results, text):
    assert why.form_text(played(results)) == text


def test_form_goes_by_kickoff_not_list_order():
    assert why.form_text(played("WLLL")[::-1]) == "Three defeats in a row."


def upcoming(*games):
    return [Match(home, away, when, None, None) for home, away, when in games]


CITY = ("Everton", "Man City", day(10))
LEEDS = ("Leeds", "Everton", day(17))
ARSENAL_TBC = ("Arsenal", "Everton", None)
STARTED = ("Everton", "Spurs", day(5) - timedelta(hours=1))


@pytest.mark.parametrize("games, text", [
    ([LEEDS, CITY], "Man City at home next, then Leeds away."),
    ([CITY, ARSENAL_TBC], "Man City at home next, with one more to play."),
    ([CITY, ARSENAL_TBC, ARSENAL_TBC], "Man City at home next, with two more to play."),
    ([STARTED, CITY, LEEDS], "Man City at home next, then Leeds away."),
    ([LEEDS], "One game left: Leeds away."),
    ([ARSENAL_TBC], "One game left: Arsenal away."),
    ([ARSENAL_TBC, ARSENAL_TBC], "Two games left, dates to be confirmed."),
    ([], "No games left."),
])
def test_fixtures_text(games, text):
    others = upcoming(("Leeds", "Man City", day(6)))
    assert why.fixtures_text(others + upcoming(*games), day(5)) == text


def out(player, share, until=None, club="Everton"):
    return Absence(club, player, share, until, "")


@pytest.mark.parametrize("absences, text", [
    ([], "No regulars missing (estimate)"),
    ([out("Salah", 0.09, club="Liverpool")], "No regulars missing (estimate)"),
    ([out("Back", 0.09, date(2026, 8, 15)), out("Certain", 0.0)], "No regulars missing (estimate)"),
    ([out("A", 0.01)], "Out or doubtful: A (estimate)"),
    ([out("A", 0.01), out("B", 0.09)], "Out or doubtful: B and A (estimate)"),
    ([out("A", 0.01), out("B", 0.09), out("C", 0.05)], "Out or doubtful: B, C and A (estimate)"),
    ([out("A", 0.01), out("B", 0.09), out("C", 0.05), out("D", 0.02)],
     "Out or doubtful: B, C, D and one more (estimate)"),
])
def test_injuries_text(absences, text):
    assert why.injuries_text(absences, START) == text


def rated(**strength):
    clubs = ["Everton", "A", "B", "C"]
    return Ratings({c: strength.get(c, 1.0) for c in clubs}, dict.fromkeys(clubs, 1.0), 1.5, 1.2)


@pytest.mark.parametrize("deductions, ratings, text", [
    ({}, rated(A=0.8), "Three clubs within ten points of us, one of them rated below average."),
    ({}, rated(A=0.8, B=0.9),
     "Three clubs within ten points of us, two of them rated below average."),
    ({}, rated(), "Three clubs within ten points of us, none of them rated below average."),
    ({}, rated(A=0.8, B=0.8, C=0.8),
     "Three clubs within ten points of us, all of them rated below average."),
    ({"B": 11, "C": 11}, rated(A=0.8), "One club within ten points of us, rated below average."),
    ({"B": 11, "C": 11}, rated(), "One club within ten points of us, rated average or better."),
    ({"A": 10, "B": 11, "C": 11}, rated(),
     "One club within ten points of us, rated average or better."),
    ({"Everton": 11}, rated(), "No other club within ten points of us."),
])
def test_rivals_text(deductions, ratings, text):
    ms = upcoming(("Everton", "A", day(1)), ("B", "C", day(1)))
    assert why.rivals_text(ms, ratings, deductions) == text


def test_reasons_are_base_minus_each_rerun():
    clubs = ["Everton", "A", "B", "C", "D", "E"]
    ms = [Match(h, a, day(i * 5), *((i % 3, i % 2) if i < 18 else (None, None)))
          for i, (h, a) in enumerate(permutations(clubs, 2))]
    s, now = Settings(w_chance=0, w_odds=0), day(88)
    absences = [out("Pickford", 0.09)]
    r = fit(ms, s, now)
    base = simulate(ms, r, s, absences, {}, as_of=now)
    found = why.reasons(ms, s, absences, {}, base, now)
    assert [reason["id"] for reason in found] == ["form", "fixtures", "injuries", "rivals"]
    assert all(set(reason) == {"id", "delta", "text"} for reason in found)
    fit_again = simulate(ms, r, s, (), {}, as_of=now)
    assert found[2]["delta"] == pytest.approx(base.pct - fit_again.pct, abs=0.051)
    assert found[2]["delta"] > 0  # only Everton have anyone missing
    average = simulate(ms, r, s, absences, {}, as_of=now, average_rivals=True)
    assert found[3]["delta"] == pytest.approx(base.pct - average.pct, abs=0.051)
