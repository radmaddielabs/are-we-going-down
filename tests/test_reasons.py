import ast
import math
from dataclasses import replace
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
    ("W", "Won the last league game"),
    ("LW", "Won the last league game"),
    ("LWW", "Two league wins in a row"),
    ("DWWW", "Three league wins in a row"),
    ("LDWDW", "Unbeaten in four league games"),
    ("LDWW", "Unbeaten in three league games"),
    ("D", "Drew the last league game"),
    ("WLD", "Drew the last league game"),
    ("LWDD", "Unbeaten in three league games"),
    ("WLDLDLLL", "Seven league games without a win"),
    ("WLLL", "Three league defeats in a row"),
    ("WLL", "Two league defeats in a row"),
    ("WDL", "Lost the last league game"),
    ("DDD", "Three league games without a win"),
    ("W" + "L" * 25, "25 league defeats in a row"),
])
def test_form_text_names_the_run(results, text):
    assert why.form_text(played(results), 0).startswith(text + ", ")


@pytest.mark.parametrize("results, delta, clause", [
    ("LLL", 0.5, "and it's dragging our rating down."),
    ("LLL", 0.4, "but it's barely changed how we're rated."),
    ("LLL", -0.4, "but it's barely changed how we're rated."),
    ("LLL", -0.5, "but we're still rated better than earlier in the season."),
    ("WWW", 0.5, "but we're still rated worse than earlier in the season."),
    ("WWW", 0, "but it's barely changed how we're rated."),
    ("WWW", -0.5, "and it's pushing our rating up."),
    ("LDWD", -0.5, "and it's pushing our rating up."),
    ("LW", 0.5, "but we're rated worse than earlier in the season."),
    ("LW", 0, "and we're rated much the same as earlier in the season."),
    ("LW", -0.5, "and we're rated better than earlier in the season."),
    ("WL", 0.5, "and we're rated worse than earlier in the season."),
    ("WL", -0.5, "but we're rated better than earlier in the season."),
    ("WLD", 0.5, "and we're rated worse than earlier in the season."),
    ("WLD", -0.5, "and we're rated better than earlier in the season."),
])
def test_form_text_agrees_with_its_delta(results, delta, clause):
    assert why.form_text(played(results), delta).split(", ", 1)[1] == clause


def test_form_before_any_games():
    assert why.form_text([], 0) == "No league games played yet."


def test_form_goes_by_kickoff_not_list_order():
    assert why.form_text(played("WLLL")[::-1], 0).startswith("Three league defeats in a row")


def upcoming(*games):
    return [Match(home, away, when, None, None) for home, away, when in games]


CITY = ("Everton", "Man City", day(10))
LEEDS = ("Leeds", "Everton", day(17))
ARSENAL_TBC = ("Arsenal", "Everton", None)
STARTED = ("Everton", "Spurs", day(5) - timedelta(hours=1))


@pytest.mark.parametrize("games, text", [
    ([LEEDS, CITY], "Man City at home next in the league, then Leeds away."),
    ([CITY, ARSENAL_TBC], "Man City at home next in the league, with one more to play."),
    ([CITY, ARSENAL_TBC, ARSENAL_TBC], "Man City at home next in the league, with two more to play."),
    ([STARTED, CITY, LEEDS], "Man City at home next in the league, then Leeds away."),
    ([LEEDS], "One league game left: Leeds away."),
    ([("Everton", "Coventry City", day(9))], "One league game left: Coventry at home."),
    ([ARSENAL_TBC], "One league game left: Arsenal away."),
    ([ARSENAL_TBC, ARSENAL_TBC], "Two league games left, dates to be confirmed."),
    ([], "No league games left."),
])
def test_fixtures_text(games, text):
    others = upcoming(("Leeds", "Man City", day(6)))
    assert why.fixtures_text(others + upcoming(*games), day(5)) == text


def out(player, share, until=None, club="Everton"):
    return Absence(club, player, share, until, "")


A, B, C, D = out("A", 0.01), out("B", 0.09), out("C", 0.05), out("D", 0.02)


@pytest.mark.parametrize("absences, who", [
    ([], "Nobody listed as missing for us"),
    ([out("Salah", 0.09, club="Liverpool")], "Nobody listed as missing for us"),
    ([out("Back", 0.09, date(2026, 8, 15)), out("Certain", 0.0)], "Nobody listed as missing for us"),
    ([A], "Out or doubtful: A"),
    ([A, B], "Out or doubtful: B and A"),
    ([A, B, C], "Out or doubtful: B, C and A"),
    ([A, B, C, D], "Out or doubtful: B, C, D and one more"),
])
def test_injuries_text_names_who_is_missing(absences, who):
    for delta in (-1, 0, 1):
        text = why.injuries_text(absences, START, delta)
        assert text.startswith(who + ", ") and text.endswith(" (estimate)")


@pytest.mark.parametrize("absences, delta, clause", [
    ([A], -0.5, "but other clubs are missing more"),
    ([A], -0.4, "but it about evens out across the league"),
    ([A], 0.4, "but it about evens out across the league"),
    ([A], 0.5, "and it hurts us more than most"),
    ([A, B], -1.5, "but other clubs are missing more"),
    ([A, B], 0, "but it about evens out across the league"),
    ([A, B], 1.5, "and it hurts us more than most"),
    ([], -0.5, "while other clubs are missing players"),
    ([], 0, "and injuries elsewhere about even out"),
    ([], 0.5, "but injuries elsewhere are hurting our chances"),
])
def test_injuries_text_agrees_with_its_delta(absences, delta, clause):
    text = why.injuries_text(absences, START, delta)
    assert text.endswith(f", {clause} (estimate)")


def rated(clubs, **strength):
    ratio = {"Everton": 0.5} | {c: strength.get(c.split()[0], 1.0) for c in clubs}
    # Split across both ratings, so ranking by attack or defence alone would fail
    return Ratings({c: 2 * v if c == "Hull City" else v for c, v in ratio.items()},
                   {c: 2.0 if c == "Hull City" else 1.0 for c in ratio}, 1.5, 1.2)


@pytest.mark.parametrize("strength, far, text", [
    (dict(Ipswich=0.6, Coventry=0.7, Crystal=0.8, Hull=0.9), {},
     "The lowest rated near us: Ipswich, Coventry and Crystal Palace."),
    (dict(Hull=0.6, Crystal=0.8), {}, "The lowest rated near us: Hull and Crystal Palace."),
    (dict(Hull=0.6), {}, "The lowest rated near us: Hull."),
    (dict(Hull=0.6, Crystal=0.8), {"Hull City": 11}, "The lowest rated near us: Crystal Palace."),
    (dict(Hull=0.6), {"Hull City": 10}, "The lowest rated near us: Hull."),
    (dict(Hull=1.2), {}, "Nobody within ten points of us is rated below average."),
    (dict(Hull=0.6), {"Everton": 11}, "No other club is within ten points of us."),
])
def test_rivals_text(strength, far, text):
    clubs = ["Ipswich Town", "Coventry City", "Crystal Palace", "Hull City", "Arsenal"]
    ms = upcoming(("Everton", clubs[0], day(1)), (clubs[1], clubs[2], day(1)),
                  (clubs[3], clubs[4], day(1)))
    assert why.rivals_text(ms, rated(clubs, **strength), far) == text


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
    all_season = fit(ms, replace(s, half_life_days=math.inf), now)
    reruns = {
        "form": simulate(ms, all_season, s, absences, {}, as_of=now),
        "fixtures": simulate(ms, r, s, absences, {}, as_of=now, neutral_opponents=True),
        "injuries": simulate(ms, r, s, (), {}, as_of=now),
        "rivals": simulate(ms, r, s, absences, {}, as_of=now, average_rivals=True),
    }
    deltas = {reason["id"]: reason["delta"] for reason in found}
    assert deltas == pytest.approx({name: base.pct - o.pct for name, o in reruns.items()}, abs=0.051)
    assert all(abs(delta) > 0.1 for delta in deltas.values())  # or the test proves nothing
    assert deltas["injuries"] > 0  # only Everton have anyone missing
    assert found[0]["text"] == why.form_text(ms, deltas["form"])
    assert found[2]["text"] == why.injuries_text(absences, now, deltas["injuries"])
