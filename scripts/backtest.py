"""Test the forecast on past seasons and choose its settings.

Run: PYTHONPATH=src .venv/bin/python scripts/backtest.py
Add `finishes` to run only the check on finishing places, with config/settings.json.

Settings are chosen on the SEARCH seasons only. The CONFIRM seasons are scored
with those settings; they can veto rest_coef but choose nothing. Results are explained in docs/backtest.md.
"""

import math
import sys
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from functools import lru_cache
from itertools import product
from pathlib import Path

import numpy as np

from doom import data
from doom.data import SIGNALS, fetch_current
from doom.model import Settings, fit, load_settings, rates, rest_days
from doom.simulate import RELEGATED, finish_range, play_out, relegation_odds, table

SEARCH = ("1718", "1819", "1920", "2021", "2122")
CONFIRM = ("2223", "2324", "2425", "2526")
CUTOFFS = (12, 17, 24)  # rounds of 10 games already played
SIMULATIONS = 4000
WORKERS = 6

# Points taken off during the season. Needed to know who really went down;
# forecasts ignore them, because results alone could not have predicted them.
DEDUCTIONS = {"2324": {"Everton": 8, "Nott'm Forest": 4}}

HALF_LIVES = (30, 45, 60, 90, 120, 180, 365, math.inf)
PRIORS = (0.5, 1, 2, 4, 8)
WEIGHTS = tuple((c / 10, o / 10) for c in range(11) for o in range(11 - c))
RESTS = (-0.02, -0.01, 0.0, 0.01, 0.02, 0.03, 0.04)
SIGMAS = (0.0, 0.06, 0.12, 0.18, 0.24, 0.30)
STARTING = Settings(half_life_days=60, prior=8, w_chance=0.3, w_odds=0.3, sigma=0.12,
                    rest_coef=0.0, injury_cap=0.08)  # before any testing; settles ties
TIE = 0.0005  # log loss differences smaller than this are treated as a tie
NO_SIGNALS = dict.fromkeys(SIGNALS)
FACTORS = ("chance quality", "odds", "recency", "rest")


load_season = lru_cache(maxsize=None)(data.load_season)  # parsing one takes half a second


# --- one season, seen from part-way through ---

def as_seen(matches, cutoff: int, late: int = 0, old_rule: bool = False):
    """The season as it looked after `cutoff` * 10 games, later ones blanked.

    Old seasons have no xG, so chance quality is shots on target times the goals
    per shot on target seen so far.

    `late` hides the shots and odds, but not the score, of the last games seen, as
    if they had not arrived. `old_rule` rates those games on the score alone, at
    full weight, by using it in place of each missing signal.
    """
    ordered = sorted(matches, key=lambda m: m.kickoff)
    seen, later = ordered[:cutoff * 10], ordered[cutoff * 10:]
    arrived, waiting = seen[:len(seen) - late], seen[len(seen) - late:]
    per_shot = (sum(m.hg + m.ag for m in arrived) / sum(m.hsot + m.asot for m in arrived))
    fill = ((lambda m: dict(hc=m.hg, ac=m.ag, ho=m.hg, ao=m.ag)) if old_rule else (lambda m: {}))
    return ([replace(m, hc=m.hsot * per_shot, ac=m.asot * per_shot) for m in arrived]
            + [replace(m, **NO_SIGNALS | fill(m)) for m in waiting]
            + [_blank(m) for m in later])


def _blank(m):
    return replace(m, hg=None, ag=None, **NO_SIGNALS)


def _fitted(seen, s: Settings):
    as_of = max(m.kickoff for m in seen if m.hg is not None)
    return fit(seen, s, as_of), as_of


def _result_forecast(seen, s: Settings, rest):
    """Win/draw/loss chances for every later game, in kickoff order."""
    ratings, _ = _fitted(seen, s)
    pairs = [rates(m, ratings, s, rest=r) for m, r in zip(seen, rest) if m.hg is None]
    return result_probabilities(*np.array(pairs).T)


def _relegation_forecast(seen, s: Settings, n: int):
    ratings, as_of = _fitted(seen, s)
    return relegation_odds(seen, ratings, s, (), {}, n, seed=1, as_of=as_of, club=seen[0].home)


def forecast(matches, cutoff: int, s: Settings, n: int = SIMULATIONS):
    """(win/draw/loss chances for later games, each club's relegation chance)."""
    seen = as_seen(matches, cutoff)
    return (_result_forecast(seen, s, rest_days(seen)).tolist(),
            _relegation_forecast(seen, s, n))


def result_probabilities(home, away):
    """Rows of (home win, draw, away win) for independent Poisson goals."""
    goals = np.arange(1, 100)

    def poisson(rate):
        steps = np.column_stack([np.ones(len(rate)), rate[:, None] / goals])
        return np.exp(-rate)[:, None] * np.cumprod(steps, axis=1)

    h, a = poisson(home), poisson(away)
    fewer_h, fewer_a = np.cumsum(h, axis=1) - h, np.cumsum(a, axis=1) - a
    return np.column_stack([(h * fewer_a).sum(1), (h * a).sum(1), (a * fewer_h).sum(1)])


# --- scoring ---

def _losses(probabilities, played):
    """Log loss of each game: 0 is perfect, ln 3 = 1.099 is a blind guess."""
    result = [0 if m.hg > m.ag else 1 if m.hg == m.ag else 2 for m in played]
    return -np.log(probabilities[np.arange(len(played)), result])


def _brier(odds: dict, down: set) -> float:
    """Mean squared error over all clubs: 0 is perfect, 0.1275 is 15% for everyone."""
    return float(np.mean([(p - (club in down)) ** 2 for club, p in odds.items()]))


def relegated(code: str, matches) -> set:
    return {row[0] for row in table(matches, DEDUCTIONS.get(code, {}))[-RELEGATED:]}


def _season_log_losses(job):
    """One season's log loss for each of many settings."""
    code, settings, cutoffs, view = job
    ordered = sorted(load_season(code), key=lambda m: m.kickoff)
    views = [(seen := as_seen(ordered, c, **view), rest_days(seen), ordered[c * 10:]) for c in cutoffs]
    return [float(np.concatenate([_losses(_result_forecast(seen, s, rest), later)
                                  for seen, rest, later in views]).mean()) for s in settings]


def _season_odds(job):
    """One season's relegation chances: [settings][cutoff] -> {club: chance}."""
    code, settings, cutoffs, view = job
    views = [as_seen(load_season(code), c, **view) for c in cutoffs]
    return [[_relegation_forecast(seen, s, SIMULATIONS) for seen in views] for s in settings]


def _season_briers(code, odds):
    down = relegated(code, load_season(code))
    return [float(np.mean([_brier(o, down) for o in by_cutoff])) for by_cutoff in odds]


def score(seasons, settings: Settings, cutoffs=CUTOFFS) -> dict:
    """Every season has the same number of games, so seasons are averaged equally."""
    jobs = [(code, [settings], cutoffs, {}) for code in seasons]
    return {"log_loss": float(np.mean([_season_log_losses(job) for job in jobs])),
            "brier": float(np.mean([_season_briers(job[0], _season_odds(job)) for job in jobs]))}


# --- choosing settings ---

def without(factor: str, s: Settings) -> Settings:
    """`s` with one factor switched off and its weight shared among the rest."""
    if factor == "recency":
        return replace(s, half_life_days=math.inf)
    if factor == "rest":
        return replace(s, rest_coef=0.0)
    removed, kept = (("w_chance", "w_odds") if factor == "chance quality"
                     else ("w_odds", "w_chance"))
    left = 1 - getattr(s, removed)
    share = min(1.0, getattr(s, kept) / left) if left > 1e-9 else 0.0
    return replace(s, **{removed: 0.0, kept: share})


def _steps_from_start(s: Settings) -> float:
    d = STARTING
    return (abs(HALF_LIVES.index(s.half_life_days) - HALF_LIVES.index(d.half_life_days))
            + abs(PRIORS.index(s.prior) - PRIORS.index(d.prior))
            + 10 * abs(s.w_chance - d.w_chance) + 10 * abs(s.w_odds - d.w_odds))


def pick(grid, losses) -> Settings:
    """The setting nearest the starting values among those tied for the lowest loss."""
    tied = [(round(_steps_from_start(s), 6), loss, i)
            for i, (s, loss) in enumerate(zip(grid, losses)) if loss <= min(losses) + TIE]
    return grid[min(tied)[2]]


def pick_sigma(briers) -> float:
    """The sigma nearest the starting value that is not clearly worse than the best one.

    `briers` is [season][SIGMAS]; clearly worse means the interval excludes 0.
    """
    best = briers.mean(axis=0).argmin()
    fine = [x for i, x in enumerate(SIGMAS)
            if i == best or interval(briers[:, i] - briers[:, best])[0] <= 0]
    return min(fine, key=lambda x: abs(x - STARTING.sigma))


def pick_rest(search_losses, confirm_losses) -> float:
    """0 unless another value beats it on both sets; then the best of those on SEARCH."""
    off = RESTS.index(0.0)
    helps = [i for i in range(len(RESTS)) if search_losses[i] < search_losses[off]
             and confirm_losses[i] < confirm_losses[off]]
    return RESTS[min(helps, key=lambda i: search_losses[i])] if helps else 0.0


def interval(by_season) -> tuple[float, float]:
    """95% bootstrap interval for the mean, resampling whole seasons."""
    by_season = np.asarray(by_season)
    draws = np.random.default_rng(1).integers(len(by_season), size=(20000, len(by_season)))
    return tuple(np.percentile(by_season[draws].mean(axis=1), [2.5, 97.5]))


# --- the report ---

def log_losses(pool, seasons, settings, **view):
    """Array of [season][setting]."""
    return np.array(list(pool.map(_season_log_losses,
                                  [(code, settings, CUTOFFS, view) for code in seasons])))


def relegation(pool, seasons, settings, **view):
    """([season][setting] Brier scores, the forecasts behind them)."""
    odds = list(pool.map(_season_odds, [(code, settings, CUTOFFS, view) for code in seasons]))
    return np.array([_season_briers(c, o) for c, o in zip(seasons, odds)]), odds


def describe(s: Settings) -> str:
    return (f"half-life {s.half_life_days}, prior {s.prior}, chance {s.w_chance:.2f}, "
            f"odds {s.w_odds:.2f}, goals {1 - s.w_chance - s.w_odds:.2f}, rest {s.rest_coef}, "
            f"sigma {s.sigma}")


def show_gain(label, by_season):
    low, high = interval(by_season)
    print(f"  {label:36s} {np.mean(by_season):+.4f}  [{low:+.4f}, {high:+.4f}]  "
          f"by season {' '.join(f'{x:+.4f}' for x in by_season)}")


def search(pool):
    """Uses the SEARCH seasons only. Returns the chosen settings and two simpler
    models, each at its own best: no odds, and goals only with equal weighting."""
    grid = [replace(STARTING, half_life_days=h, prior=p, w_chance=c, w_odds=o)
            for h, p, (c, o) in product(HALF_LIVES, PRIORS, WEIGHTS)]
    losses = log_losses(pool, SEARCH, grid).mean(axis=0)
    print(f"{len(grid)} settings, {int((losses <= losses.min() + TIE).sum())} "
          f"within {TIE} of the best. Log loss of the best five:")
    for i in np.argsort(losses)[:5]:
        print(f"  {losses[i]:.4f}  {describe(grid[i])}")
    tenths = [w / 10 for w in range(11)]
    for name, values in (("half_life_days", HALF_LIVES), ("prior", PRIORS),
                         ("w_chance", tenths), ("w_odds", tenths)):
        best = [min(l for s, l in zip(grid, losses) if getattr(s, name) == v) for v in values]
        print(f"  best by {name}: " + "  ".join(f"{v}:{b:.4f}" for v, b in zip(values, best)))

    def best_where(allowed):
        return min((l, i) for i, (s, l) in enumerate(zip(grid, losses)) if allowed(s))[1]

    chosen = pick(grid, losses)
    no_odds = grid[best_where(lambda s: s.w_odds == 0)]
    goals_only = grid[best_where(
        lambda s: s.w_odds == s.w_chance == 0 and s.half_life_days == math.inf)]

    briers, _ = relegation(pool, SEARCH, [replace(chosen, sigma=x) for x in SIGMAS])
    print("  Brier by sigma: "
          + "  ".join(f"{x}:{b:.5f}" for x, b in zip(SIGMAS, briers.mean(axis=0))))
    default = SIGMAS.index(STARTING.sigma)
    for i, x in enumerate(SIGMAS):
        if i != default:
            show_gain(f"Brier gain, {x} over {SIGMAS[default]}", briers[:, default] - briers[:, i])
    chosen = replace(chosen, sigma=pick_sigma(briers))
    print(f"CHOSEN     {describe(chosen)}")
    print(f"NO ODDS    {describe(no_odds)}")
    print(f"GOALS ONLY {describe(goals_only)}")
    return chosen, no_odds, goals_only


def choose_rest(pool, chosen) -> float:
    """The one choice that looks at both sets: CONFIRM can only veto it."""
    options = [replace(chosen, rest_coef=c) for c in RESTS]
    curves = [log_losses(pool, seasons, options).mean(axis=0) for seasons in (SEARCH, CONFIRM)]
    for name, curve in zip(("first five", "last four "), curves):
        print(f"  {name}  " + "  ".join(f"{c}:{l:.5f}" for c, l in zip(RESTS, curve)))
    return pick_rest(*curves)


def check_late_signals(pool, seasons, chosen):
    """What to do with recent games whose shots and odds have not arrived."""
    trials = [("all signals present", {})]
    for late in (7, 10):
        trials += [(f"last {late} missing, old rule", dict(late=late, old_rule=True)),
                   (f"last {late} missing, new rule", dict(late=late))]
    scores = [(log_losses(pool, seasons, [chosen], **view)[:, 0],
               relegation(pool, seasons, [chosen], **view)[0][:, 0]) for _, view in trials]
    for (label, _), (loss, brier) in zip(trials, scores):
        print(f"  {label:28s} log loss {loss.mean():.4f}  Brier {brier.mean():.4f}")
    print("  new rule minus old rule, minus = new rule better")
    for late, old, new in ((7, 1, 2), (10, 3, 4)):
        for k, name in enumerate(("log loss", "Brier")):
            show_gain(f"last {late}, {name}", scores[new][k] - scores[old][k])


def result_rate_losses(code: str) -> float:
    """Baseline: every later game gets the home/draw/away shares seen so far."""
    ordered = sorted(load_season(code), key=lambda m: m.kickoff)
    losses = []
    for cutoff in CUTOFFS:
        seen, later = ordered[:cutoff * 10], ordered[cutoff * 10:]
        shares = np.array([sum(m.hg > m.ag for m in seen), sum(m.hg == m.ag for m in seen),
                           sum(m.hg < m.ag for m in seen)]) / len(seen)
        losses.append(_losses(np.tile(shares, (len(later), 1)), later))
    return float(np.concatenate(losses).mean())


def bottom_three_odds(code: str, cutoff: int, stay_down: float) -> dict:
    """Baseline: the current bottom three share one chance, everyone else the rest."""
    clubs = [row[0] for row in table(as_seen(load_season(code), cutoff), {})]
    others = RELEGATED * (1 - stay_down) / (len(clubs) - RELEGATED)
    return {club: stay_down if i >= len(clubs) - RELEGATED else others
            for i, club in enumerate(clubs)}


def bottom_three_briers(seasons, stay_down) -> list[float]:
    return [_season_briers(code, [[bottom_three_odds(code, cutoff, p)
                                   for cutoff, p in zip(CUTOFFS, stay_down)]])[0]
            for code in seasons]


def stay_down_rates() -> list[float]:
    """How often the bottom three at each cutoff went down, in the SEARCH seasons."""
    return [float(np.mean([club in relegated(code, load_season(code))
                           for code in SEARCH
                           for club, p in bottom_three_odds(code, cutoff, 1).items() if p]))
            for cutoff in CUTOFFS]


def compare(pool, seasons, chosen, no_odds, goals_only, stay_down):
    """Scores beside the baselines, then what each factor adds. Returns the forecasts."""
    trials = [chosen, no_odds, goals_only, *(without(f, chosen) for f in FACTORS),
              *(replace(chosen, rest_coef=c) for c in (-0.01, 0.01))]
    losses = log_losses(pool, seasons, trials)
    briers, odds = relegation(pool, seasons, [chosen, no_odds, goals_only])
    rate_losses = np.array([result_rate_losses(code) for code in seasons])
    print("  match log loss, lower is better")
    for label, values in (("chosen", losses[:, 0]), ("best without odds", losses[:, 1]),
                          ("goals only, equal weighting", losses[:, 2]),
                          ("home/draw/away rates so far", rate_losses)):
        print(f"    {label:32s} {values.mean():.4f}")
    print("  relegation Brier, lower is better")
    hard = np.array(bottom_three_briers(seasons, [1, 1, 1]))
    soft = np.array(bottom_three_briers(seasons, stay_down))
    for label, values in (("chosen", briers[:, 0]), ("best without odds", briers[:, 1]),
                          ("goals only, equal weighting", briers[:, 2]),
                          ("bottom three go down", hard), ("bottom three, usual rate", soft)):
        print(f"    {label:32s} {values.mean():.4f}  by season "
              + " ".join(f"{x:.4f}" for x in values))
    print("  gain of the chosen settings, plus = better, [95% interval by season]")
    show_gain("log loss over goals only", losses[:, 2] - losses[:, 0])
    show_gain("log loss over rates so far", rate_losses - losses[:, 0])
    show_gain("Brier over goals only", briers[:, 2] - briers[:, 0])
    show_gain("Brier over bottom three", hard - briers[:, 0])
    show_gain("Brier over bottom three, usual rate", soft - briers[:, 0])
    print("  log loss gain from each factor (what is lost when it is removed)")
    for i, factor in enumerate(FACTORS, start=3):
        show_gain(factor, losses[:, i] - losses[:, 0])
    show_gain("odds, against the best without them", losses[:, 1] - losses[:, 0])
    show_gain("no odds: chance quality over goals", losses[:, 2] - losses[:, 1])
    show_gain("adding rest at -0.01", losses[:, 0] - losses[:, -2])
    show_gain("adding rest at +0.01", losses[:, 0] - losses[:, -1])
    return {code: by_setting[0] for code, by_setting in zip(seasons, odds)}


def calibration(forecasts):
    pairs = np.array([(p, club in relegated(code, load_season(code)))
                      for code, by_cutoff in forecasts.items()
                      for odds in by_cutoff for club, p in odds.items()])
    for low, high in ((0, .05), (.05, .2), (.2, .5), (.5, .8), (.8, 1.01)):
        group = pairs[(pairs[:, 0] >= low) & (pairs[:, 0] < high)]
        print(f"  {low:4.0%} to {min(high, 1):4.0%}: {len(group):3d} forecasts, "
              f"average {group[:, 0].mean():6.1%}, went down {group[:, 1].mean():6.1%}")


def check_xg(matches, chosen):
    """This season only: fit on 100 games, predict the other played ones."""
    played = sorted((m for m in matches if m.hg is not None), key=lambda m: m.kickoff)
    seen, later = played[:100], played[100:]
    view = seen + [_blank(m) for m in later]
    rest = rest_days(view)
    print(f"  fit on {len(seen)} games ({sum(m.hc is not None for m in seen)} with xG), "
          f"scored on {len(later)}")

    def compare_pair(label, with_xg, without_xg):
        a, b = (_losses(_result_forecast(view, s, rest), later) for s in (with_xg, without_xg))
        error = (b - a).std(ddof=1) / math.sqrt(len(later))
        print(f"  {label:36s} with {a.mean():.4f}, without {b.mean():.4f}, "
              f"gain {(b - a).mean():+.4f} +/- {1.96 * error:.4f}")

    compare_pair("xG at the chosen weight", chosen, without("chance quality", chosen))
    compare_pair("no odds: all xG against all goals", replace(chosen, w_chance=1, w_odds=0),
                 replace(chosen, w_chance=0, w_odds=0))


# --- finishing places ---

def finish_scores(code: str, s: Settings, cutoffs=CUTOFFS) -> np.ndarray:
    """A row per club per cutoff: the share of simulated seasons inside its range,
    whether it really finished there (0/1), places its middle guess was out, and
    places "stay where you are" was out. Points deductions are left out."""
    matches = load_season(code)
    real = [row[0] for row in table(matches, {})]
    rows = []
    for cutoff in cutoffs:
        seen = as_seen(matches, cutoff)
        ratings, as_of = _fitted(seen, s)
        finishes = play_out(seen, ratings, s, (), {}, SIMULATIONS, seed=1, as_of=as_of,
                            club=seen[0].home).finishes
        for now, (club, *_) in enumerate(table(seen, {}), start=1):
            middle, low, high = finish_range(finishes[club])
            end = real.index(club) + 1
            rows.append((sum(finishes[club][low - 1:high]), low <= end <= high,
                         abs(middle - end), abs(now - end)))
    return np.array(rows, dtype=float)


def check_finishes(s: Settings) -> bool:
    """Passes if, in the CONFIRM seasons, clubs finish in range about as often as
    promised and the middle guess beats staying put."""
    for seasons in (SEARCH, CONFIRM):
        promised, inside, middle, put = np.concatenate(
            [finish_scores(code, s) for code in seasons]).mean(axis=0)
        print(f"  {', '.join(seasons)}: in range, promised {promised:.1%}, really {inside:.1%}; "
              f"places out, middle {middle:.2f}, staying put {put:.2f}")
    passed = bool(abs(inside - promised) <= 0.10 and middle < put)  # the CONFIRM figures
    print("  PASS" if passed else "  FAIL")
    return passed


def main():
    if sys.argv[1:] == ["finishes"]:
        check_finishes(load_settings(Path(__file__).parents[1] / "config/settings.json"))
        return
    current, _ = fetch_current()
    print("== Who went down (none may appear in the next season) ==")
    seasons = SEARCH + CONFIRM
    for code, following in zip(seasons, [*map(load_season, seasons[1:]), current]):
        down = relegated(code, load_season(code))
        still_there = down & {m.home for m in following}
        print(f"  {code}: {', '.join(sorted(down))}")
        if still_there:
            raise ValueError(f"{code}: {still_there} played the next season")

    with ProcessPoolExecutor(WORKERS) as pool:
        print(f"\n== Choosing settings on {', '.join(SEARCH)} ==")
        chosen, no_odds, goals_only = search(pool)
        print("\n== Rest between games: log loss by rest_coef ==")
        chosen = replace(chosen, rest_coef=choose_rest(pool, chosen))
        print(f"  using {chosen.rest_coef}")
        models = chosen, no_odds, goals_only
        stay_down = stay_down_rates()
        print(f"  bottom three who went down, after {CUTOFFS} rounds: "
              + ", ".join(f"{p:.0%}" for p in stay_down))
        print(f"\n== Same seasons ({', '.join(SEARCH)}), so flattering ==")
        forecasts = compare(pool, SEARCH, *models, stay_down)
        print(f"\n== Confirmation ({', '.join(CONFIRM)}), nothing retuned ==")
        confirmed = compare(pool, CONFIRM, *models, stay_down)
        for seasons in (SEARCH, CONFIRM):
            print(f"\n== Late odds and shots ({', '.join(seasons)}) ==")
            check_late_signals(pool, seasons, chosen)
    print("\n== Finishing places ==")
    check_finishes(chosen)
    print("\n== Do the percentages mean what they say? Confirmation seasons ==")
    calibration(confirmed)
    print("   All nine seasons")
    calibration(forecasts | confirmed)
    print("\n== xG this season (weak evidence) ==")
    check_xg(current, chosen)


if __name__ == "__main__":
    main()
