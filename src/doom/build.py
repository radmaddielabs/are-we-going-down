"""Update the site's data: `python -m doom.build number` or `python -m doom.build mood`.

The two parts are separate commands so that only the mood one needs the Claude key.
"""

import argparse
import json
import math
import os
import sys
import traceback
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from doom import data, mood
from doom.data import UK
from doom.model import fit, load_settings
from doom.reasons import CLUB, SHORT_NAMES, coming_up, reasons
from doom.simulate import (RELEGATED, finish_range, relegation_odds, settled_for, simulate,
                           table)

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site/data"
SEASONS, SEED = 20000, 1  # as in simulate()
OTHERS_SHOWN = 5
VERDICTS = [(5, "Nah."), (20, "Probably not."), (40, "Getting twitchy."), (60, "Coin flip."),
            (80, "Looking grim.")]


def display(pct: float, settled: str | None) -> str:
    if settled:
        return "0%" if settled == "safe" else "100%"
    if pct < 1:
        return "<1%"
    if pct > 99:
        return ">99%"
    return f"{round(pct)}%"


def without(pct: float, delta: float) -> str:
    """What the number would be without a reason that adds `delta` to it."""
    return display(min(max(pct - delta, 0), 100), None)


def verdict(pct: float, settled: str | None) -> str:
    if settled:
        return "Safe!" if settled == "safe" else "Down."
    return next((text for limit, text in VERDICTS if pct < limit), "Oh dear.")


def whole_percents(shares) -> list[int]:
    """Shares that sum to 1 as whole percentages that sum to 100, by largest remainder."""
    exact = [round(100 * share, 9) for share in shares]  # so that float noise breaks no ties
    whole = [math.floor(x) for x in exact]
    by_remainder = sorted(range(len(exact)), key=lambda i: round(whole[i] - exact[i], 9))
    for i in by_remainder[:100 - sum(whole)]:
        whole[i] += 1
    return whole


def _season(matches) -> str:
    first = min(m.kickoff for m in matches if m.kickoff)
    start = first.year if first.month >= 7 else first.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _number(matches, absences, now: datetime) -> dict:
    data.require_odds(matches, now)
    s = load_settings(ROOT / "config/settings.json")
    deductions = json.loads((ROOT / "config/deductions.json").read_text(encoding="utf-8"))
    what_if = json.loads((ROOT / "config/what_if.json").read_text(encoding="utf-8"))
    ratings = fit(matches, s, now)
    games = coming_up(matches, now)[:5]
    base = simulate(matches, ratings, s, absences, deductions, n=SEASONS, seed=SEED, as_of=now,
                    watch=games)
    why = reasons(matches, s, absences, deductions, base, now)
    standings = table(matches, deductions)
    clubs = len(standings)
    final = len(matches) == clubs * (clubs - 1) and all(m.hg is not None for m in matches)
    if final:  # clubs level on points are now separated by the table itself
        down = base.position > clubs - RELEGATED
        base = replace(base, pct=100.0 * down, settled="down" if down else "safe")
    pct = round(base.pct, 3)
    return {
        "as_of": _stamp(now), "pct": pct,
        "display": display(base.pct, base.settled), "verdict": verdict(base.pct, base.settled),
        "position": base.position, "points": base.points, "gap": base.gap,
        "settled": base.settled, "final": final,
        "reasons": [reason | {"without": without(pct, reason["delta"])} for reason in why],
        "next": None if base.settled else _next(matches, ratings, s, absences, deductions, now),
        "drop": _drop(matches, standings, base.odds, final),
        "finish": _finish(base, final),
        "upcoming": _upcoming(games, base),
        "penalty": None if base.settled else _penalty(
            matches, ratings, s, absences, deductions, what_if, now),
    }


def _opponent(game) -> tuple[str, bool]:
    """(who we play, short name; whether we are at home)"""
    home = game.home == CLUB
    club = game.away if home else game.home
    return SHORT_NAMES.get(club, club), home


def _finish(base, final: bool) -> dict | None:
    """Our share of seasons in each place, 1st first, and the middle and likely range."""
    if final:
        return None
    middle, low, high = finish_range(base.finish)
    return {"places": [round(share, 4) for share in base.finish],
            "middle": middle, "low": low, "high": high}


def _upcoming(games, base) -> dict | None:
    """Our chances in each of `games`, and the points we can expect from them."""
    if base.settled or not games:
        return None
    rows, points = [], 0.0
    for game in games:
        club, home = _opponent(game)
        win, draw, lose = base.results[game] if home else base.results[game][::-1]
        points += 3 * win + draw
        percents = whole_percents((win, draw, lose))
        rows.append({"club": club, "home": home, "kickoff": _stamp(game.kickoff)}
                    | dict(zip(("win", "draw", "lose"), percents)))
    return {"games": rows, "points": round(points, 2)}


def _next(matches, ratings, s, absences, deductions, now: datetime) -> dict | None:
    """Our next game, and our chance of going down after each result (by one goal, or 1-1)."""
    games = coming_up(matches, now)
    if not games:
        return None
    game = games[0]
    home = game.home == CLUB

    def after(ours: int, theirs: int) -> str:
        score = (ours, theirs) if home else (theirs, ours)
        odds = relegation_odds(matches, ratings, s, absences, deductions, SEASONS, SEED, now,
                               what_if={game: score})
        played = [replace(m, hg=score[0], ag=score[1]) if m == game else m for m in matches]
        return display(100 * odds[CLUB], settled_for(played, table(played, deductions), CLUB))

    return {"club": _opponent(game)[0], "home": home,
            "kickoff": _stamp(game.kickoff),
            "win": after(1, 0), "draw": after(1, 1), "lose": after(0, 1)}


def _penalty(matches, ratings, s, absences, deductions, what_if, now: datetime) -> dict | None:
    """Our chance of going down if a club were docked points. It never changes our number.

    None if there is no such club, or if it has been docked for real.
    """
    club = what_if.get("club")
    if club in deductions or club not in {m.home for m in matches}:
        return None
    docked = deductions | {club: what_if["points"]}
    odds = relegation_odds(matches, ratings, s, absences, docked, SEASONS, SEED, now)
    settled = settled_for(matches, table(matches, docked), CLUB)
    return {"club": SHORT_NAMES.get(club, club), "points": what_if["points"],
            "display": display(100 * odds[CLUB], settled)}


def _drop(matches, standings, odds: dict[str, float], final: bool) -> list[dict]:
    """The other clubs most likely to go down, and us, most doomed first."""
    rows = []
    for position, (club, points, *_) in enumerate(standings, 1):
        if final:
            settled = "down" if position > len(standings) - RELEGATED else "safe"
        else:
            settled = settled_for(matches, standings, club)
        chance = {"down": 1.0, "safe": 0.0}.get(settled, odds[club])
        rows.append((chance, position, {
            "club": SHORT_NAMES.get(club, club), "points": points,
            "display": display(100 * chance, settled), "us": club == CLUB}))
    rows.sort(key=lambda row: (-row[0], -row[1]))
    others = [row for *_, row in rows if not row["us"]][:OTHERS_SHOWN]
    return [row for *_, row in rows if row["us"] or row in others]


def _stamp(now: datetime) -> str:
    return now.isoformat(timespec="seconds")


def _uk_date(stamp: str) -> str:
    return datetime.fromisoformat(stamp).astimezone(UK).date().isoformat()


def _read(path: Path, valid, missing):
    """The saved file, or `missing` if there is none or it cannot be used."""
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if valid(saved):
            return saved
        problem = "unexpected contents"
    except FileNotFoundError:
        return missing
    except (OSError, ValueError) as error:
        problem = str(error)
    print(f"ignoring unreadable {path.name}: {problem}", file=sys.stderr)
    return missing


def _is_latest(saved) -> bool:
    try:
        for part in ("number", "mood"):
            if saved.get(part) is not None:
                _uk_date(saved[part]["as_of"])
    except (AttributeError, KeyError, TypeError, ValueError):
        return False
    return True


def _is_history(saved) -> bool:
    return isinstance(saved, list) and all(isinstance(d, dict) and "date" in d for d in saved)


def _write(path: Path, content) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_text(json.dumps(content, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(partial, path)


def _add_to_history(path: Path, latest: dict, today: str) -> None:
    """Record today, from today's values only: an old number is not today's news."""
    number, feeling = (part if part and _uk_date(part["as_of"]) == today else None
                       for part in (latest["number"], latest["mood"]))
    if not number:
        return
    days = [d for d in _read(path, _is_history, []) if d["date"] != today]
    days.append({"date": today, "pct": number["pct"], "display": number["display"],
                 "gloom": feeling and feeling["gloom"], "face": feeling and feeling["face"]})
    _write(path, sorted(days, key=lambda d: d["date"]))


def update(out: Path, fetch, get_mood, now: datetime) -> dict:
    """Refresh the number, the mood or both, and return what is now saved.

    `fetch` returns (matches, absences) and `get_mood` the mood; None skips a part.
    A part that fails is reported on stderr and keeps its old values and `as_of`.
    """
    return _update(out, fetch, get_mood, now)[0]


def _update(out: Path, fetch, get_mood, now: datetime) -> tuple[dict, bool]:
    """(what is now saved, whether every part asked for was updated)"""
    saved = _read(out / "latest.json", _is_latest, {})
    latest = {key: saved.get(key) for key in ("season", "number", "mood")}
    if latest["number"] and latest["number"].get("final"):
        print("The season is over. Nothing to update.")
        return latest, True

    done = []
    if fetch:
        try:
            matches, absences = fetch()
            latest |= {"season": _season(matches), "number": _number(matches, absences, now)}
            done.append("number")
        except Exception:
            print("number not updated:", traceback.format_exc(), file=sys.stderr)
    if get_mood:
        try:
            found = get_mood()
            if found:
                latest["mood"] = {"as_of": _stamp(now), **found}
                done.append("mood")
        except Exception:
            print("mood not updated:", traceback.format_exc(), file=sys.stderr)

    if done:
        # History first: once latest.json says "final", nothing is written again
        _add_to_history(out / "history.json", latest, _uk_date(_stamp(now)))
        _write(out / "latest.json", latest)
    return latest, len(done) == bool(fetch) + bool(get_mood)


def _ask_claude() -> dict | None:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        print("mood not updated: ANTHROPIC_API_KEY is not set", file=sys.stderr)
        return None
    import anthropic  # here, so the number never depends on it

    return mood.score_mood(mood.read_feeds(mood.FEEDS), anthropic.Anthropic(timeout=120))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Update the site's data.")
    parser.add_argument("part", choices=["number", "mood"])
    part = parser.parse_args(argv).part
    _, ok = _update(OUT, data.fetch_current if part == "number" else None,
                    _ask_claude if part == "mood" else None, datetime.now(timezone.utc))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
