"""Play out the rest of the season many times and count where clubs finish."""

from dataclasses import dataclass, field, replace
from datetime import datetime

import numpy as np

from doom.data import Match
from doom.model import Ratings, Settings, rates, rest_days

RELEGATED = 3
RIVAL_POINTS = 10
MAX_GOALS = 12


@dataclass(frozen=True)
class Outcome:
    pct: float  # 0 to 100
    position: int
    points: int
    gap: int  # points above 18th; if in the bottom three, above (so minus) 17th
    settled: str | None  # "safe" | "down"
    odds: dict[str, float] = field(default_factory=dict)  # every club's, as a fraction
    finish: tuple[float, ...] = ()  # the club's share of seasons in each place, 1st first
    results: dict = field(default_factory=dict)  # as Seasons.results


@dataclass(frozen=True)
class Seasons:
    odds: dict[str, float]  # as relegation_odds returns
    finishes: dict[str, tuple[float, ...]]  # club -> share of seasons in each place, 1st first
    # Watched game -> home win, draw, away win. Leaves out any already played or not in the season.
    results: dict[Match, tuple[float, float, float]]


def table(matches, deductions: dict[str, int]) -> list[tuple[str, int, int, int]]:
    """(club, points, goal difference, goals), best first."""
    rows = {club: [0, 0, 0] for m in matches for club in (m.home, m.away)}
    unknown = set(deductions) - set(rows)
    if unknown:
        raise ValueError(f"unknown clubs in deductions: {sorted(unknown)}")
    for m in matches:
        if m.hg is None:
            continue
        for club, scored, conceded in ((m.home, m.hg, m.ag), (m.away, m.ag, m.hg)):
            row = rows[club]
            row[0] += 3 if scored > conceded else scored == conceded
            row[1] += scored - conceded
            row[2] += scored
    for club, points in deductions.items():
        rows[club][0] -= points
    return sorted(((club, *row) for club, row in rows.items()),
                  key=lambda row: (-row[1], -row[2], -row[3], row[0]))


def _rated_average(r: Ratings, clubs) -> Ratings:
    ones = dict.fromkeys(clubs, 1.0)
    return replace(r, attack=r.attack | ones, defence=r.defence | ones)


def _poisson(rate: np.ndarray, u: np.ndarray) -> np.ndarray:
    """The goals at quantile `u`, so equal draws and rates give equal goals."""
    goals = np.zeros(len(u))
    p = np.exp(-rate)
    cumulative = p.copy()
    for k in range(1, MAX_GOALS + 1):
        goals += u > cumulative
        p *= rate / k
        cumulative += p
    return goals


def play_out(matches, ratings: Ratings, s: Settings, absences, deductions,
             n: int, seed: int, as_of: datetime | None = None,
             neutral_opponents: bool = False, average_rivals: bool = False,
             club: str = "Everton", what_if: dict | None = None, watch=()) -> Seasons:
    """Where each club finishes over `n` seasons, and how the `watch` games go.

    `neutral_opponents` rates `club`'s remaining opponents as average, in those
    games only. `average_rivals` rates every other club now within 10 points as
    average, only in games without `club`. `what_if` maps unplayed matches to the
    (home goals, away goals) to give them. None of these changes the random draws,
    so differences between runs with one seed come from the switches.

    `as_of` (default: the latest played kickoff) only decides which absences count.
    """
    if as_of is None:
        as_of = max((m.kickoff for m in matches if m.hg is not None and m.kickoff), default=None)
    standings = {name: row for name, *row in table(matches, deductions)}
    if club not in standings:
        raise ValueError(f"unknown club: {club!r}")
    clubs = sorted(standings)
    index = {name: i for i, name in enumerate(clubs)}

    own_games = other_games = ratings
    if neutral_opponents:
        own_games = _rated_average(ratings, set(clubs) - {club})
    if average_rivals:
        other_games = _rated_average(ratings, [
            name for name in clubs
            if name != club and abs(standings[name][0] - standings[club][0]) <= RIVAL_POINTS])

    shift_rng, goal_rng, tie_rng = np.random.default_rng(seed).spawn(3)
    attack, defence = s.sigma * shift_rng.standard_normal((2, len(clubs), n))
    points, difference, scored = (
        np.repeat(np.array([[standings[name][k]] for name in clubs], dtype=float), n, axis=1)
        for k in range(3))

    watch, results = set(watch), {}
    for m, rest in zip(matches, rest_days(matches)):
        if m.hg is not None:
            continue
        r = own_games if club in (m.home, m.away) else other_games
        home_rate, away_rate = rates(m, r, s, absences, rest, as_of=as_of)
        h, a = index[m.home], index[m.away]
        u_home, u_away = goal_rng.random((2, n))
        hg = _poisson(home_rate * np.exp(attack[h] + defence[a]), u_home)
        ag = _poisson(away_rate * np.exp(attack[a] + defence[h]), u_away)
        if what_if and m in what_if:
            hg[:], ag[:] = what_if[m]
        if m in watch:
            results[m] = tuple(float(np.count_nonzero(x)) / n for x in (hg > ag, hg == ag, hg < ag))
        points[h] += 3 * (hg > ag) + (hg == ag)
        points[a] += 3 * (ag > hg) + (hg == ag)
        difference[h] += hg - ag
        difference[a] += ag - hg
        scored[h] += hg
        scored[a] += ag

    # One sortable number: each part is too small to outweigh the one before it
    score = points * 1e6 + difference * 1e3 + scored + tie_rng.random(scored.shape)
    order = np.argsort(score, axis=0)[::-1]  # club in each place, 1st first
    places = len(clubs)
    counts = np.bincount((order * places + np.arange(places)[:, None]).ravel(),
                         minlength=places * places).reshape(places, places)
    down = counts[:, -RELEGATED:].sum(axis=1)  # whole seasons, divided once
    return Seasons({name: float(down[i]) / n for name, i in index.items()},
                   {name: tuple((counts[i] / n).tolist()) for name, i in index.items()},
                   results)


def relegation_odds(matches, ratings: Ratings, s: Settings, absences, deductions,
                    n: int, seed: int, as_of: datetime | None = None,
                    neutral_opponents: bool = False, average_rivals: bool = False,
                    club: str = "Everton",
                    what_if: dict | None = None) -> dict[str, float]:
    """Each club's chance of finishing in the bottom three, as a fraction. See `play_out`."""
    return play_out(matches, ratings, s, absences, deductions, n, seed, as_of,
                    neutral_opponents, average_rivals, club, what_if).odds


def finish_range(shares) -> tuple[int, int, int]:
    """(middle, low, high): the median place and the 10th and 90th percentiles."""
    total = np.cumsum(shares)
    return tuple(int(np.argmax(total >= q - 1e-9)) + 1 for q in (0.5, 0.1, 0.9))


def settled_for(matches, standings, club: str) -> str | None:
    """Decided by points alone, ignoring goal difference."""
    left = dict.fromkeys((row[0] for row in standings), 0)
    for m in matches:
        if m.hg is None:
            left[m.home] += 1
            left[m.away] += 1
    points = {row[0]: row[1] for row in standings}
    others = [name for name in points if name != club]
    if sum(points[o] + 3 * left[o] < points[club] for o in others) >= RELEGATED:
        return "safe"
    if sum(points[o] > points[club] + 3 * left[club] for o in others) >= len(points) - RELEGATED:
        return "down"
    return None


def simulate(matches, ratings: Ratings, s: Settings, absences, deductions,
             club: str = "Everton", n: int = 20000, seed: int = 1,
             neutral_opponents: bool = False, average_rivals: bool = False, *,
             as_of: datetime | None = None, watch=()) -> Outcome:
    """`club`'s place in the table now, its chance of going down and where it may finish."""
    seen = play_out(matches, ratings, s, absences, deductions, n, seed, as_of,
                    neutral_opponents, average_rivals, club, watch=watch)
    odds = seen.odds
    standings = table(matches, deductions)
    position = [row[0] for row in standings].index(club) + 1
    points = standings[position - 1][1]
    in_drop = position > len(standings) - RELEGATED
    line = standings[-RELEGATED - 1 if in_drop else -RELEGATED][1]
    return Outcome(100 * odds[club], position, points, points - line,
                   settled_for(matches, standings, club), odds,
                   seen.finishes[club], seen.results)
