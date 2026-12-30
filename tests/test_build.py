import json
import re
from datetime import datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace

import anthropic
import pytest

from doom import build, data, mood
from doom.data import Match

START = datetime(2026, 8, 15, 15, tzinfo=timezone.utc)
NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
LATER = NOW + timedelta(days=1)
CLUBS = ["Everton", "A", "B", "C", "D", "E"]


def season(played=18, everton_goals=1, odds=1.3):
    """Six clubs, 30 games. Everton score `everton_goals` in each game they have played."""
    games = []
    for i, (h, a) in enumerate(permutations(CLUBS, 2)):
        score = (None, None)
        if i < played:
            score = (everton_goals if h == "Everton" else 1, everton_goals if a == "Everton" else 1)
        # Odds favour the clubs later in the list, so that they are not all rated the same
        ho, ao = (odds and odds + CLUBS.index(club) / 10 for club in (h, a))
        games.append(Match(h, a, START + timedelta(days=i * 5), *score, ho=ho, ao=ao))
    return games


def fetch():
    return season(), []


def moved_on():
    """The season with its unplayed games moved on, so that some of ours are still to come."""
    return [m if m.hg is not None else data.replace(m, kickoff=m.kickoff + timedelta(days=60))
            for m in season()]


def gloomy(gloom=82):
    return lambda: {"gloom": gloom, "face": mood.face_for(gloom), "reason": "Boos.", "links": []}


def fail():
    raise OSError("feed is down")


def saved(out, name="latest"):
    return json.loads((out / f"{name}.json").read_text(encoding="utf-8"))


def test_saves_both_sections(tmp_path):
    out = tmp_path / "site/data"  # made on the first run
    doc = build.update(out, fetch, gloomy(), NOW)
    assert saved(out) == doc
    assert list(doc) == ["season", "number", "mood"]
    assert doc["season"] == "2026-27"
    assert set(doc["number"]) == {"as_of", "pct", "display", "verdict", "position", "points",
                                  "gap", "settled", "final", "reasons", "next", "drop",
                                  "finish", "upcoming", "penalty"}
    assert doc["number"]["as_of"] == doc["mood"]["as_of"] == "2026-12-27T12:00:00+00:00"
    assert doc["number"]["final"] is False
    assert len(doc["number"]["reasons"]) == 4
    assert all(set(r) == {"id", "delta", "without", "text"} for r in doc["number"]["reasons"])
    assert set(doc["mood"]) == {"as_of", "gloom", "face", "reason", "links"}
    assert saved(out, "history") == [{"date": "2026-12-27", "pct": doc["number"]["pct"],
                                      "display": doc["number"]["display"],
                                      "gloom": 82, "face": "miserable"}]
    assert sorted(p.name for p in out.iterdir()) == ["history.json", "latest.json"]


def test_mood_cannot_change_number(tmp_path):
    calm = build.update(tmp_path / "a", lambda: (moved_on(), []), gloomy(0), NOW)
    doomed = build.update(tmp_path / "b", lambda: (moved_on(), []), gloomy(100), NOW)
    assert calm["number"] == doomed["number"]
    assert calm["number"]["finish"] and calm["number"]["upcoming"]
    assert calm["mood"] != doomed["mood"]


def penalty(what_if, deductions=None, matches=None):
    s = build.load_settings(build.ROOT / "config/settings.json")
    matches = matches or moved_on()
    return build._penalty(matches, build.fit(matches, s, NOW), s, [], deductions or {},
                          what_if, NOW)


def test_penalty_shows_our_number_if_a_club_were_docked():
    small, big = (penalty({"club": "A", "points": points}) for points in (0, 100))
    assert set(big) == {"club", "points", "display"}
    assert (big["club"], big["points"]) == ("A", 100)
    base = build._number(moved_on(), [], NOW)
    assert small["display"] == base["display"]
    assert big["display"] != small["display"]


def test_no_penalty_without_a_club_to_dock():
    dock = {"club": "A", "points": 50}
    assert penalty({}) is None
    assert penalty(dock | {"club": "Man City"}) is None  # not in the league
    assert penalty(dock, {"A": 10}) is None  # no longer a what-if
    assert build._number(season(), [], NOW)["penalty"] is None


def test_football_failure_keeps_old_number_and_date(tmp_path, capsys):
    old = build.update(tmp_path, fetch, gloomy(82), NOW)
    new = build.update(tmp_path, fail, gloomy(10), LATER)
    assert new["number"] == old["number"]
    assert new["mood"]["gloom"] == 10
    assert saved(tmp_path) == new
    assert "feed is down" in capsys.readouterr().err


def test_missing_odds_keep_old_number_and_date(tmp_path, capsys):
    old = build.update(tmp_path, fetch, None, NOW)
    new = build.update(tmp_path, lambda: (season(odds=None), []), None, LATER)
    assert new == old == saved(tmp_path)
    assert "no odds for 18 finished games" in capsys.readouterr().err


def test_news_failure_keeps_old_mood_and_date(tmp_path):
    old = build.update(tmp_path, fetch, gloomy(), NOW)
    for broken in (fail, lambda: None):
        new = build.update(tmp_path, fetch, broken, LATER)
        assert new["mood"] == old["mood"]
        assert new["number"]["as_of"] == LATER.isoformat()


def test_none_skips_a_part(tmp_path):
    first = build.update(tmp_path, fetch, None, NOW)
    assert first["mood"] is None
    assert saved(tmp_path, "history")[0] | {"pct": 0, "display": ""} == {
        "date": "2026-12-27", "pct": 0, "display": "", "gloom": None, "face": None}
    second = build.update(tmp_path, None, gloomy(), NOW)
    assert second["number"] == first["number"]
    assert saved(tmp_path, "history")[0]["gloom"] == 82


def test_history_waits_for_a_number(tmp_path):
    doc = build.update(tmp_path, None, gloomy(), NOW)
    assert doc["number"] is None
    assert not (tmp_path / "history.json").exists()


def test_history_never_dates_old_values_as_today(tmp_path):
    build.update(tmp_path, fetch, gloomy(), NOW)
    build.update(tmp_path, fail, gloomy(), LATER)
    assert [day["date"] for day in saved(tmp_path, "history")] == ["2026-12-27"]
    build.update(tmp_path, fetch, fail, LATER + timedelta(days=1))
    assert saved(tmp_path, "history")[-1]["date"] == "2026-12-29"
    assert saved(tmp_path, "history")[-1]["face"] is None


def test_same_day_rerun_replaces_history(tmp_path):
    build.update(tmp_path, fetch, gloomy(82), NOW - timedelta(days=1))
    build.update(tmp_path, fetch, gloomy(82), NOW)
    build.update(tmp_path, fetch, gloomy(10), NOW + timedelta(hours=11))
    assert [(d["date"], d["gloom"]) for d in saved(tmp_path, "history")] == [
        ("2026-12-26", 82), ("2026-12-27", 10)]


def test_history_keeps_older_days_without_a_display(tmp_path):
    old = {"date": "2026-12-26", "pct": 8.5, "gloom": None, "face": None}
    (tmp_path / "history.json").write_text(json.dumps([old]))
    number = build.update(tmp_path, fetch, None, NOW)["number"]
    days = saved(tmp_path, "history")
    assert days[0] == old
    assert days[1]["display"] == number["display"]


def test_history_uses_the_uk_date(tmp_path):
    build.update(tmp_path, fetch, None, datetime(2026, 10, 1, 23, 15, tzinfo=timezone.utc))
    assert saved(tmp_path, "history")[0]["date"] == "2026-10-02"


@pytest.mark.parametrize("text", ["{oops", "", "[]", '{"number": 5}',
                                  '{"mood": {"as_of": "soon"}}', '{"mood": {"as_of": 5}}', "\udcff"])
def test_corrupt_latest_is_treated_as_missing(tmp_path, capsys, text):
    path = tmp_path / "latest.json"
    path.write_bytes(text.encode("utf-8", "surrogateescape"))
    doc = build.update(tmp_path, fetch, None, NOW)
    assert doc["mood"] is None
    assert saved(tmp_path) == doc
    assert "latest.json" in capsys.readouterr().err


def test_total_failure_writes_nothing(tmp_path):
    build.update(tmp_path, fail, fail, NOW)
    assert list(tmp_path.iterdir()) == []


def test_interrupted_write_leaves_the_old_file(tmp_path, monkeypatch):
    old = build.update(tmp_path, fetch, None, NOW)

    def crash(*args):
        raise KeyboardInterrupt
    monkeypatch.setattr(build.os, "replace", crash)
    with pytest.raises(KeyboardInterrupt):
        build.update(tmp_path, fetch, None, LATER)
    assert saved(tmp_path) == old


@pytest.mark.parametrize("goals, settled, pct, display, verdict", [
    (3, "safe", 0, "0%", "Safe!"), (0, "down", 100, "100%", "Down."),
])
def test_finished_season_is_settled_by_position_then_frozen(
        tmp_path, goals, settled, pct, display, verdict):
    done = build.update(tmp_path, lambda: (season(30, goals), []), gloomy(), NOW)
    number = done["number"]
    assert (number["settled"], number["pct"], number["display"], number["verdict"],
            number["final"]) == (settled, pct, display, verdict, True)
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}

    def never():
        raise AssertionError("the season is over")
    assert build.update(tmp_path, never, never, LATER) == done
    assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before


def test_level_on_points_at_the_end_is_settled_by_the_table(tmp_path):
    # Every game drawn: only the table's order separates them, and Everton sort last
    number = build.update(tmp_path, lambda: (season(30), []), None, NOW)["number"]
    assert (number["position"], number["settled"], number["display"]) == (6, "down", "100%")
    assert [reason["delta"] for reason in number["reasons"]] == [0, 0, 0, 0]


def test_missing_fixtures_do_not_end_the_season(tmp_path):
    number = build.update(tmp_path, lambda: (season(30)[:-1], []), None, NOW)["number"]
    assert number["final"] is False


@pytest.mark.parametrize("pct, text", [
    (0, "<1%"), (0.99, "<1%"), (1, "1%"), (13.4, "13%"), (98.7, "99%"), (99, "99%"),
    (99.01, ">99%"), (100, ">99%"),
])
def test_display_under_one_and_over_ninety_nine(pct, text):
    assert build.display(pct, None) == text


@pytest.mark.parametrize("pct, delta, text", [
    (8.53, -0.4, "9%"), (8.53, -12.6, "21%"), (8.53, 6.0, "3%"), (5, 5, "<1%"),
    (5, 5.1, "<1%"), (99.5, -0.6, ">99%"), (50, -50, ">99%"),
])
def test_without_is_the_number_minus_its_delta(pct, delta, text):
    assert build.without(pct, delta) == text


def test_each_reason_says_the_number_without_it(tmp_path):
    number = build.update(tmp_path, fetch, None, NOW)["number"]
    assert any(abs(r["delta"]) >= 0.5 for r in number["reasons"])
    for r in number["reasons"]:
        assert r["without"] == build.without(number["pct"], r["delta"])


def test_settled_shows_zero_or_hundred():
    assert build.display(0, "safe") == "0%"
    assert build.display(100, "down") == "100%"


@pytest.mark.parametrize("pct, text", [
    (0, "Nah."), (4.9, "Nah."), (5, "Probably not."), (19.9, "Probably not."),
    (20, "Getting twitchy."), (40, "Coin flip."), (60, "Looking grim."), (80, "Oh dear."),
    (100, "Oh dear."),
])
def test_verdicts(pct, text):
    assert build.verdict(pct, None) == text


def run(monkeypatch, out, part, fetched=fetch):
    monkeypatch.setattr(build, "OUT", out)
    monkeypatch.setattr(build.data, "fetch_current", fetched)
    return build.main([part])


def test_command_line_number(tmp_path, monkeypatch):
    assert run(monkeypatch, tmp_path, "number") == 0
    assert saved(tmp_path)["mood"] is None
    before = saved(tmp_path)
    assert run(monkeypatch, tmp_path, "number", fail) == 1
    assert saved(tmp_path) == before


def test_no_key_keeps_the_mood_and_exits_non_zero(tmp_path, monkeypatch, capsys):
    old = build.update(tmp_path, fetch, gloomy(), NOW)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")  # what GitHub passes for a missing secret
    assert run(monkeypatch, tmp_path, "mood") == 1
    assert saved(tmp_path) == old
    assert "ANTHROPIC_API_KEY is not set" in capsys.readouterr().err


def test_mood_command_with_a_key(tmp_path, monkeypatch):
    items = [{"title": "Boos", "summary": "", "url": "https://example.com/1", "source": "BBC Sport"}]
    answer = json.dumps({"gloom": 82, "reason": "Booed off.", "links": [1]})
    response = SimpleNamespace(stop_reason="end_turn",
                               content=[SimpleNamespace(type="text", text=answer)])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **request: response))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake")
    monkeypatch.setattr(anthropic, "Anthropic", lambda **options: client)
    monkeypatch.setattr(mood, "read_feeds", lambda urls: items if urls == mood.FEEDS else [])
    assert run(monkeypatch, tmp_path, "mood") == 0
    assert saved(tmp_path)["mood"]["face"] == "miserable"
    assert saved(tmp_path)["mood"]["links"][0]["url"] == "https://example.com/1"


def test_finished_season_exits_zero_even_without_a_key(tmp_path, monkeypatch):
    build.update(tmp_path, lambda: (season(30), []), None, NOW)
    assert run(monkeypatch, tmp_path, "mood") == 0
    assert run(monkeypatch, tmp_path, "number", fail) == 0


def test_workflow_checks_every_feed_and_guards_the_key():
    text = (Path(__file__).parents[1] / ".github/workflows/update.yml").read_text()
    for url in [data.FPL_URL, "football-data.co.uk/mmz4281/", *mood.FEEDS]:
        assert url in text
    assert "pull_request" not in text
    assert text.count("secrets.") == 1


def test_workflow_runs_before_midnight_in_british_summer_time():
    text = (Path(__file__).parents[1] / ".github/workflows/update.yml").read_text()
    crons = re.findall(r'cron: "(\d+) (\d+) \* \* \*"', text)
    assert crons == [("30", "6"), ("15", "22")]


def test_workflow_starts_from_the_branch_tip():
    # The default is the triggering commit, which a queued run finds out of date
    text = (Path(__file__).parents[1] / ".github/workflows/update.yml").read_text()
    assert "ref: ${{ github.ref_name }}" in text


def percent(shown):
    return float(shown.strip("<>%"))


def test_next_game_shows_what_each_result_would_do(tmp_path):
    games = moved_on()
    coming = min((m for m in games if m.hg is None and "Everton" in (m.home, m.away)
                  and m.kickoff > NOW), key=lambda m: m.kickoff)
    found = build.update(tmp_path, lambda: (games, []), None, NOW)["number"]["next"]
    home = coming.home == "Everton"
    assert found["club"] == (coming.away if home else coming.home)
    assert found["home"] is home
    assert found["kickoff"] == coming.kickoff.isoformat()
    assert percent(found["win"]) <= percent(found["draw"]) <= percent(found["lose"])
    assert percent(found["win"]) < percent(found["lose"])


def test_no_next_game_without_a_date(tmp_path):
    games = [m if m.hg is not None else data.replace(m, kickoff=None) for m in season()]
    assert build.update(tmp_path, lambda: (games, []), None, NOW)["number"]["next"] is None


def test_drop_lists_the_most_doomed_and_us(tmp_path):
    number = build.update(tmp_path, fetch, None, NOW)["number"]
    rows = number["drop"]
    assert len(rows) == 6 and sum(row["us"] for row in rows) == 1
    us = next(row for row in rows if row["us"])
    assert (us["club"], us["display"], us["points"]) == ("Everton", number["display"], number["points"])
    shown = [percent(row["display"]) for row in rows]
    assert shown == sorted(shown, reverse=True)


def test_drop_after_the_last_game_is_the_table(tmp_path):
    number = build.update(tmp_path, lambda: (season(played=30), []), None, NOW)["number"]
    assert number["final"] is True and number["next"] is None
    assert [row["display"] for row in number["drop"]] == ["100%"] * 3 + ["0%"] * 3
    assert next(r for r in number["drop"] if r["us"])["display"] == number["display"]


def test_drop_uses_short_names_and_real_decisions():
    standings = [("Everton", 40, 0, 0), ("A", 39, 0, 0), ("B", 38, 0, 0),
                 ("Hull City", 5, 0, 0), ("C", 4, 0, 0), ("D", 3, 0, 0)]
    odds = {"Everton": 0.0, "A": 0.0, "B": 0.0, "Hull City": 1.0, "C": 1.0, "D": 1.0}
    rows = build._drop([], standings, odds, False)
    assert [r["club"] for r in rows] == ["D", "C", "Hull", "B", "A", "Everton"]
    assert [r["display"] for r in rows] == ["100%"] * 3 + ["0%"] * 3


def test_a_deciding_game_says_so(tmp_path):
    # Every other game was a draw, so one win sends us top and one defeat sends us down
    games = season(played=30)
    last = max((m for m in games if "Everton" in (m.home, m.away)), key=lambda m: m.kickoff)
    games = [data.replace(m, hg=None, ag=None, kickoff=LATER) if m is last else m for m in games]
    found = build.update(tmp_path, lambda: (games, []), None, NOW)["number"]["next"]
    assert (found["win"], found["lose"]) == ("0%", "100%")
    assert found["draw"] not in ("0%", "100%")


@pytest.mark.parametrize("shares, whole", [
    ((0.274, 0.263, 0.463), [28, 26, 46]), ((1 / 3, 1 / 3, 1 / 3), [34, 33, 33]),
    ((1.0, 0.0, 0.0), [100, 0, 0])])
def test_whole_percents_add_up(shares, whole):
    assert build.whole_percents(shares) == whole


# A few games in, so that there is something to rate clubs on
EARLY = START + timedelta(days=14)


def strong_everton():
    """Everton much better than A, whom they have played at home and away.

    Both, or their strength would pass for home advantage. Four of the next five are at home.
    """
    games = [data.replace(m, ho=3.0 if m.home == "Everton" else 0.8,
                          ao=3.0 if m.away == "Everton" else 0.8) for m in season(played=0)]
    games[0] = data.replace(games[0], hg=3, ag=0)  # Everton v A
    games[5] = data.replace(games[5], hg=0, ag=3, kickoff=START + timedelta(days=1))  # A v Everton
    return games


def upcoming(out, games):
    return build.update(out, lambda: (games, []), None, EARLY)["number"]["upcoming"]


def test_upcoming_lists_our_next_games(tmp_path):
    after_both = START + timedelta(days=2)
    number = build.update(tmp_path, lambda: (strong_everton(), []), None, after_both)["number"]
    games, first = number["upcoming"]["games"], number["next"]
    assert [(g["club"], g["home"]) for g in games] == [
        ("B", True), ("C", True), ("D", True), ("E", True), ("B", False)]
    assert [g["kickoff"] for g in games] == sorted(g["kickoff"] for g in games)
    assert all(games[0][key] == first[key] for key in ("club", "home", "kickoff"))
    assert all(g["win"] + g["draw"] + g["lose"] == 100 for g in games)
    assert all(g["win"] > g["lose"] for g in games)
    rebuilt = sum(3 * g["win"] + g["draw"] for g in games) / 100
    assert number["upcoming"]["points"] == pytest.approx(rebuilt, abs=0.2)


def test_upcoming_skips_a_postponed_game(tmp_path):
    games = season(played=3)
    before = upcoming(tmp_path / "a", games)["games"]
    games[3] = data.replace(games[3], kickoff=None)  # Everton v D
    after = upcoming(tmp_path / "b", games)["games"]
    assert [g["kickoff"] for g in after[:4]] == [g["kickoff"] for g in before[1:]]
    assert len(after) == 5 and after[4]["kickoff"] > before[4]["kickoff"]


def test_finish_matches_the_number(tmp_path):
    number = build.update(tmp_path, fetch, None, NOW)["number"]
    finish = number["finish"]
    assert len(finish["places"]) == len(CLUBS)
    assert sum(finish["places"][-3:]) == pytest.approx(number["pct"] / 100, abs=0.001)
    assert finish["low"] <= finish["middle"] <= finish["high"]


def test_settled_and_final_hide_what_is_over(tmp_path):
    games = [m if m.hg is not None else data.replace(m, kickoff=m.kickoff + timedelta(days=60))
             for m in season(25, 3)]
    safe = build.update(tmp_path / "a", lambda: (games, []), None, NOW)["number"]
    assert (safe["settled"], safe["final"]) == ("safe", False)
    assert build.coming_up(games, NOW)
    assert safe["upcoming"] is None and safe["finish"]
    done = build.update(tmp_path / "b", lambda: (season(30), []), None, NOW)["number"]
    assert done["finish"] is None and done["upcoming"] is None
