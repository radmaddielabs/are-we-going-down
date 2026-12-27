"""Rate each club's attack and defence, and turn ratings into expected goals."""

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from doom.data import Match

MAX_REST = 7  # days; more than a week off is no extra help
UNKNOWN_RETURN = timedelta(days=60)


@dataclass(frozen=True)
class Settings:
    half_life_days: float = 60
    prior: float = 8  # pull towards average, in goals
    w_chance: float = 0.3
    w_odds: float = 0.3  # goals get the rest of the weight
    sigma: float = 0.12  # spread of each club's unknown true strength, log scale
    rest_coef: float = 0.0  # log scale, per day of rest difference
    injury_cap: float = 0.08


@dataclass(frozen=True)
class Ratings:
    """Multipliers around 1.0, the average club. A higher defence concedes more."""
    attack: dict[str, float]
    defence: dict[str, float]
    home_mu: float  # goals when both clubs are average
    away_mu: float


def load_settings(path) -> Settings:
    """Raises TypeError on a key that is not a setting."""
    return Settings(**json.loads(Path(path).read_text(encoding="utf-8")))


def _signal(goals: float, chance: float | None, odds: float | None, s: Settings) -> float:
    parts = [(1 - s.w_chance - s.w_odds, goals), (s.w_chance, chance), (s.w_odds, odds)]
    parts = [(weight, value) for weight, value in parts if value is not None]
    total = sum(weight for weight, _ in parts)
    if not total:  # goals carry no weight and nothing else is known
        return goals
    return sum(weight * value for weight, value in parts) / total


def fit(matches, s: Settings, as_of: datetime) -> Ratings:
    """Ratings from games played by `as_of`; a club without any is average."""
    clubs = sorted({club for m in matches for club in (m.home, m.away)})
    index = {club: i for i, club in enumerate(clubs)}
    played = [m for m in matches if m.hg is not None and m.kickoff and m.kickoff <= as_of]
    if not played:
        average = dict.fromkeys(clubs, 1.0)
        return Ratings(average, dict(average), 1.5, 1.2)  # typical league averages

    home = np.array([index[m.home] for m in played])
    away = np.array([index[m.away] for m in played])
    home_goals = np.array([_signal(m.hg, m.hc, m.ho, s) for m in played])
    away_goals = np.array([_signal(m.ag, m.ac, m.ao, s) for m in played])
    age = np.array([(as_of - m.kickoff) / timedelta(days=1) for m in played])
    w = 0.5 ** (age / s.half_life_days)

    def per_club(at_home, at_away):
        return (np.bincount(home, w * at_home, len(clubs))
                + np.bincount(away, w * at_away, len(clubs)))

    def shrunk(actual, expected):
        total = expected + s.prior  # 0 only for a club without games when prior is 0
        return np.divide(actual + s.prior, total, out=np.ones(len(clubs)), where=total > 0)

    scored, conceded = per_club(home_goals, away_goals), per_club(away_goals, home_goals)
    attack, defence = np.ones(len(clubs)), np.ones(len(clubs))
    # Refitting the averages along with the ratings keeps the mean rating at 1.
    for _ in range(500):
        before = np.concatenate([attack, defence])
        home_mu = (w @ home_goals) / (w @ (attack[home] * defence[away]))
        away_mu = (w @ away_goals) / (w @ (attack[away] * defence[home]))
        attack = shrunk(scored, per_club(home_mu * defence[away], away_mu * defence[home]))
        defence = shrunk(conceded, per_club(away_mu * attack[away], home_mu * attack[home]))
        if np.abs(np.concatenate([attack, defence]) - before).max() < 1e-10:
            break
    return Ratings(dict(zip(clubs, attack.tolist())), dict(zip(clubs, defence.tolist())),
                   float(home_mu), float(away_mu))


def rest_days(matches) -> list[tuple[int, int]]:
    """For each match, calendar days since the home and away clubs last played."""
    rest = [(MAX_REST, MAX_REST)] * len(matches)
    last: dict[str, date] = {}
    dated = [i for i, m in enumerate(matches) if m.kickoff]
    for i in sorted(dated, key=lambda i: matches[i].kickoff):
        m, day = matches[i], matches[i].kickoff.date()
        rest[i] = tuple(min((day - last[club]).days, MAX_REST) if club in last else MAX_REST
                        for club in (m.home, m.away))
        last[m.home] = last[m.away] = day
    return rest


def _missing(club: str, m: Match, s: Settings, absences, as_of: datetime | None) -> float:
    """Share of the club's minutes missing from this match, capped."""
    if m.kickoff is None:  # no date yet: assume everyone is back by then
        return 0.0
    total = 0.0
    for a in absences:
        if a.club != club:
            continue
        until = a.until
        if until is None:
            if as_of is None:
                raise ValueError("as_of is needed when a return date is unknown")
            until = (as_of + UNKNOWN_RETURN).date()
        already_back = as_of is not None and until <= as_of.date()
        if not already_back and m.kickoff.date() < until:
            total += a.share
    return min(total, s.injury_cap)


def rates(m: Match, r: Ratings, s: Settings, absences=(),
          rest: tuple[float, float] | None = None, *,
          as_of: datetime | None = None) -> tuple[float, float]:
    """Expected home and away goals. `rest` is days off for the home and away clubs."""
    home = r.home_mu * r.attack[m.home] * r.defence[m.away]
    away = r.away_mu * r.attack[m.away] * r.defence[m.home]
    home_missing = _missing(m.home, m, s, absences, as_of)
    away_missing = _missing(m.away, m, s, absences, as_of)
    home *= (1 - home_missing) * (1 + away_missing)
    away *= (1 - away_missing) * (1 + home_missing)
    if rest:
        edge = float(np.exp(s.rest_coef * (rest[0] - rest[1])))
        home, away = home * edge, away / edge
    return home, away
