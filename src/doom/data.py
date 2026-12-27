"""Load Premier League results, chance-quality signals and player absences.

Results and availability come from the FPL API; xG, shots on target and odds
come from football-data.co.uk CSVs, which lag FPL by a few days.
"""

import csv
import io
import json
import os
import re
import urllib.request
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

FPL_URL = "https://fantasy.premierleague.com/api/"
FD_URL = "https://www.football-data.co.uk/mmz4281/{code}/E0.csv"
DOUBT_LASTS = timedelta(days=10)  # when no return date is given
ODDS_LAG = timedelta(days=10)  # the CSV normally has a game's odds within a few days
CACHE = Path(__file__).resolve().parents[2] / "cache"
UK = ZoneInfo("Europe/London")

# football-data.co.uk name -> FPL name, where they differ
NAMES = {
    "Man United": "Man Utd",
    "Tottenham": "Spurs",
    "Coventry": "Coventry City",
    "Hull": "Hull City",
    "Ipswich": "Ipswich Town",
}

SIGNALS = ("hc", "ac", "hsot", "asot", "ho", "ao")


@dataclass(frozen=True)
class Match:
    home: str
    away: str
    kickoff: datetime | None  # UTC
    hg: int | None  # None = not finished
    ag: int | None
    hc: float | None = None  # chance quality: xG
    ac: float | None = None
    hsot: int | None = None  # shots on target
    asot: int | None = None
    ho: float | None = None  # goals implied by odds
    ao: float | None = None


@dataclass(frozen=True)
class Absence:
    club: str
    player: str
    share: float  # 0..1 of club minutes / 11 players
    until: date | None  # None = unknown
    news: str


def parse_fpl(bootstrap: dict, fixtures: list,
              today: date | None = None) -> tuple[list[Match], list[Absence]]:
    """`today` anchors year-less return dates such as "Expected back 1 Jan"."""
    today = today or datetime.now(UK).date()
    clubs = {t["id"]: t["name"] for t in bootstrap["teams"]}

    matches = []
    played = dict.fromkeys(clubs.values(), 0)
    for f in fixtures:
        home, away = clubs[f["team_h"]], clubs[f["team_a"]]
        hg, ag = f["team_h_score"], f["team_a_score"]
        finished = f["finished"] or f["finished_provisional"]
        if finished and hg is not None and ag is not None:
            played[home] += 1
            played[away] += 1
        else:
            hg = ag = None
        kickoff = f["kickoff_time"] and datetime.fromisoformat(f["kickoff_time"])
        matches.append(Match(home, away, kickoff, hg, ag))

    absences = []
    for p in bootstrap["elements"]:
        club = clubs[p["team"]]
        # "a" is available, "u" has left the club
        if p["status"] not in ("i", "s", "d", "n") or not p["minutes"] or not played[club]:
            continue
        share = p["minutes"] / (played[club] * 90 * 11)
        until = _return_date(p["news"], today)
        if p["status"] == "d":
            chance = p["chance_of_playing_next_round"]
            share *= 1 - (50 if chance is None else chance) / 100
            until = until or today + DOUBT_LASTS
        absences.append(Absence(club, p["web_name"], share, until, p["news"]))
    return matches, absences


def _return_date(news: str, today: date) -> date | None:
    """The day named in the news, in whichever year puts it within 180 days of `today`.

    A date that has just passed stays in the past: the player is available again.
    """
    found = re.search(r"(?:Expected back|Suspended until) (\d{1,2} [A-Z][a-z]{2})", news)
    if not found:
        return None
    try:
        named = datetime.strptime(f"{found[1]} 2000", "%d %b %Y")  # 2000 allows 29 Feb
    except ValueError:  # no such day, such as 31 Jun
        return None

    def in_year(year):
        try:
            return date(year, named.month, named.day)
        except ValueError:  # 29 Feb outside a leap year
            return date(year, 3, 1)

    day = in_year(today.year)
    if (today - day).days > 180:
        return in_year(today.year + 1)
    if (day - today).days > 180:
        return in_year(today.year - 1)
    return day


def parse_fd_csv(text: str) -> list[Match]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if "HomeTeam" not in (reader.fieldnames or []):
        raise ValueError(f"not a results CSV, no HomeTeam column: {text[:80]!r}")
    matches = []
    for row in reader:
        if not row.get("HomeTeam"):
            continue
        home, away = (NAMES.get(row[k], row[k]) for k in ("HomeTeam", "AwayTeam"))
        ho = ao = None
        result = _first_complete(row, [(f"{p}H", f"{p}D", f"{p}A")
                                       for p in ("AvgC", "Avg", "BbAv")])
        if result:
            totals = _first_complete(row, [(f"{p}>2.5", f"{p}<2.5")
                                           for p in ("AvgC", "Avg", "BbAv")])
            ho, ao = implied_goals(*result, *(totals or (None, None)))
        matches.append(Match(
            home, away, _uk_kickoff(row["Date"], row.get("Time")),
            _num(row, "FTHG", int), _num(row, "FTAG", int),
            _num(row, "HxG", float), _num(row, "AxG", float),
            _num(row, "HST", int), _num(row, "AST", int),
            ho, ao,
        ))
    return matches


def _num(row: dict, column: str, kind: type):
    value = row.get(column)
    return kind(value) if value else None


def _first_complete(row: dict, groups: list) -> list[float] | None:
    for columns in groups:
        if all(row.get(c) for c in columns):
            return [float(row[c]) for c in columns]
    return None


def _uk_kickoff(day: str, time: str | None) -> datetime:
    year = "%Y" if len(day.rsplit("/", 1)[1]) == 4 else "%y"
    # Seasons before 2019-20 have no Time column: assume the usual 3pm.
    local = datetime.strptime(f"{day} {time or '15:00'}", f"%d/%m/{year} %H:%M")
    return local.replace(tzinfo=UK).astimezone(timezone.utc)


def merge(fpl: list[Match], fd: list[Match]) -> list[Match]:
    """Every FPL match, plus the signals of the CSV match with the same clubs."""
    clubs = {club for m in fpl for club in (m.home, m.away)}
    unknown = {club for m in fd for club in (m.home, m.away)} - clubs
    if unknown:
        raise ValueError(f"unknown club names in CSV: {sorted(unknown)}")
    extra = {(m.home, m.away): {s: getattr(m, s) for s in SIGNALS} for m in fd}
    return [replace(m, **extra.get((m.home, m.away), {})) for m in fpl]


def require_odds(matches: list[Match], now: datetime) -> None:
    """Raise if a game that finished long ago has no odds.

    Odds carry most of the rating, so without them the number would be wrong, not just old.
    """
    late = [m for m in matches if m.hg is not None and m.kickoff and m.kickoff < now - ODDS_LAG
            and (m.ho is None or m.ao is None)]
    if late:
        games = ", ".join(f"{m.home} v {m.away}" for m in late[:3])
        raise ValueError(f"no odds for {len(late)} finished games more than {ODDS_LAG.days} days "
                         f"old: {games}{', ...' if len(late) > 3 else ''}. "
                         "Has football-data.co.uk stopped updating or renamed its columns?")


def implied_goals(h: float, d: float, a: float,
                  over: float | None, under: float | None) -> tuple[float, float]:
    """Home and away Poisson goal rates that best explain the decimal odds."""
    inverse = 1 / np.array([h, d, a])
    target = list(inverse / inverse.sum())  # removes the bookmaker's margin
    if over and under:
        target.append((1 / over) / (1 / over + 1 / under))
    target = np.array(target)

    goals = np.arange(11)
    factorial = np.cumprod(np.maximum(goals, 1), dtype=float)
    margin_of_win = goals[:, None] - goals[None, :]
    over_line = goals[:, None] + goals[None, :] > 2

    def errors(log_rates):
        home, away = (lam**goals * np.exp(-lam) / factorial for lam in np.exp(log_rates))
        grid = np.outer(home, away)
        grid /= grid.sum()
        probs = [grid[margin_of_win > 0].sum(), grid[margin_of_win == 0].sum(),
                 grid[margin_of_win < 0].sum(), grid[over_line].sum()]
        return np.array(probs[: len(target)]) - target

    # Levenberg-Marquardt least squares on the log rates (keeps rates positive)
    x, damping = np.log([1.4, 1.1]), 1e-3
    r = errors(x)
    for _ in range(50):
        jacobian = np.column_stack([(errors(x + dx) - r) / 1e-6 for dx in np.eye(2) * 1e-6])
        step = np.linalg.solve(jacobian.T @ jacobian + damping * np.eye(2), -jacobian.T @ r)
        new_x = np.clip(x + step, np.log(0.01), np.log(8))
        new_r = errors(new_x)
        if new_r @ new_r < r @ r:
            x, r, damping = new_x, new_r, damping / 10
        else:
            damping *= 10
        if np.abs(step).max() < 1e-5:
            break
    home, away = np.exp(x)
    return float(home), float(away)


def fetch_text(url: str) -> str:
    request = urllib.request.Request(url, headers={"User-Agent": "are-we-going-down/1.0"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode("utf-8-sig")


def fetch_current() -> tuple[list[Match], list[Absence]]:
    """This season, fetched fresh every time."""
    matches, absences = parse_fpl(json.loads(fetch_text(FPL_URL + "bootstrap-static/")),
                                  json.loads(fetch_text(FPL_URL + "fixtures/")))
    today = datetime.now(UK).date()
    start = today.year if today.month >= 7 else today.year - 1
    code = f"{start % 100:02d}{(start + 1) % 100:02d}"
    return merge(matches, parse_fd_csv(fetch_text(FD_URL.format(code=code)))), absences


def load_season(code: str) -> list[Match]:
    """A finished season, e.g. "2425". The CSV is downloaded once into cache/."""
    path = CACHE / f"E0-{code}.csv"
    if path.exists():
        return parse_fd_csv(path.read_text(encoding="utf-8"))
    text = fetch_text(FD_URL.format(code=code))
    matches = parse_fd_csv(text)  # raises on a bad response, before it is cached
    CACHE.mkdir(exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_text(text, encoding="utf-8")
    os.replace(partial, path)  # never leaves a half-written cache file
    return matches
