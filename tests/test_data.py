import json
import math
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

from doom.data import Match, implied_goals, merge, parse_fd_csv, parse_fpl

FIXTURES = Path(__file__).parent / "fixtures"
TODAY = date(2026, 12, 27)


def bootstrap():
    return json.loads((FIXTURES / "bootstrap.json").read_text())


def fixtures():
    return json.loads((FIXTURES / "fixtures.json").read_text())


def fd(name="e0.csv"):
    return parse_fd_csv((FIXTURES / name).read_text())


def matches():
    return {(m.home, m.away): m for m in parse_fpl(bootstrap(), fixtures(), today=TODAY)[0]}


def absences(boot=None):
    found = parse_fpl(boot or bootstrap(), fixtures(), today=TODAY)[1]
    return {a.player: a for a in found}


def test_in_progress_match_is_unplayed():
    m = matches()["Coventry City", "Chelsea"]
    assert (m.hg, m.ag) == (None, None)


def test_provisional_final_counts_as_played():
    m = matches()["Aston Villa", "Leeds"]
    assert (m.hg, m.ag) == (2, 0)
    assert m.kickoff == datetime(2026, 12, 26, 12, 30, tzinfo=timezone.utc)


def test_null_kickoff_kept_unplayed():
    blank = {"team_h": 9, "team_a": 1, "team_h_score": None, "team_a_score": None,
             "kickoff_time": None, "finished": False, "finished_provisional": False}
    found, _ = parse_fpl(bootstrap(), [blank], today=TODAY)
    assert found == [Match("Everton", "Arsenal", None, None, None)]


def test_match_missing_from_fd_keeps_goals_and_no_signals():
    fpl = list(matches().values())
    merged = merge(fpl, fd())
    assert len(merged) == len(fpl)
    m = next(m for m in merged if m.home == "Aston Villa")
    assert (m.hg, m.ag) == (2, 0)
    assert (m.hc, m.ac, m.hsot, m.asot, m.ho, m.ao) == (None,) * 6


def test_merge_adds_signals_and_keeps_fpl_result():
    merged = {(m.home, m.away): m for m in merge(list(matches().values()), fd())}
    m = merged["Everton", "Crystal Palace"]
    assert (m.hg, m.ag, m.hc, m.ac, m.hsot, m.asot) == (2, 0, 1.12, 1.96, 5, 4)
    # closing odds (2.32 / 3.36 / 3.05), not the earlier ones
    assert (m.ho, m.ao) == implied_goals(2.32, 3.36, 3.05, 1.93, 1.83)


def test_name_map_merges_man_utd_and_spurs():
    merged = {(m.home, m.away): m for m in merge(list(matches().values()), fd())}
    assert merged["Hull City", "Man Utd"].hc == 1.01
    assert merged["Brentford", "Spurs"].hc == 3.88
    assert merged["Arsenal", "Coventry City"].hc == 1.88


def test_unknown_club_raises():
    with pytest.raises(ValueError, match="Wrexham"):
        merge(list(matches().values()), [Match("Wrexham", "Everton", None, 1, 0)])


def test_csv_times_are_uk_local_stored_utc():
    assert fd()[2].kickoff == datetime(2026, 8, 22, 14, 0, tzinfo=timezone.utc)


def test_old_season_without_time_or_xg():
    brighton, everton = fd("old.csv")
    assert (brighton.away, everton.home, everton.hg, everton.ag) == ("Man City", "Everton", 1, 0)
    assert everton.kickoff == datetime(2017, 8, 12, 14, 0, tzinfo=timezone.utc)  # 15:00 BST
    assert (everton.hc, everton.hsot, everton.asot) == (None, 4, 1)
    assert (everton.ho, everton.ao) == implied_goals(1.69, 3.69, 5.5, 2.08, 1.76)


def test_two_digit_year_blank_row_and_no_odds():
    text = "Date,HomeTeam,AwayTeam,FTHG,FTAG\n13/01/18,Tottenham,Everton,4,0\n,,,,\n"
    assert parse_fd_csv(text) == [
        Match("Spurs", "Everton", datetime(2018, 1, 13, 15, tzinfo=timezone.utc), 4, 0)
    ]


def test_departed_player_is_not_absent():
    found = absences()
    assert "Beto" not in found and "Patterson" not in found  # status u
    assert "Onana" not in found  # injured, never played
    assert "Johnson" not in found  # available


def test_absence_shares():
    found = absences()
    assert found["Nørgaard"].share == pytest.approx(10 / 990)  # one match played
    assert found["Alysson"].share == pytest.approx(0.25 * 663 / 990)  # 75% to play
    assert found["Nørgaard"].club == "Everton"
    assert found["Nørgaard"].until is None


def test_expected_back_date_rolls_to_next_year():
    found = absences()
    assert found["Grealish"].until == date(2027, 1, 1)
    assert found["Gomes"].until == date(2027, 1, 2)  # "Suspended until"
    boot = bootstrap()
    boot["elements"][2]["news"] = "Knock - Expected back 30 Dec"
    assert absences(boot)["Grealish"].until == date(2026, 12, 30)


def poisson_odds(lh, la, margin=1.06):
    p = lambda lam, k: math.exp(-lam) * lam**k / math.factorial(k)
    grid = {(i, j): p(lh, i) * p(la, j) for i in range(15) for j in range(15)}
    total = lambda cond: sum(v for (i, j), v in grid.items() if cond(i, j))
    conds = (lambda i, j: i > j, lambda i, j: i == j, lambda i, j: i < j,
             lambda i, j: i + j > 2, lambda i, j: i + j <= 2)
    return [1 / (total(c) * margin) for c in conds]


def test_implied_goals_recovers_known_rates():
    h, d, a, over, under = poisson_odds(1.6, 1.1)
    for totals in ((over, under), (None, None)):
        assert implied_goals(h, d, a, *totals) == pytest.approx((1.6, 1.1), abs=0.05)
