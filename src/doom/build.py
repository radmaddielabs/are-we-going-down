"""Update the site's data: `python -m doom.build number` or `python -m doom.build mood`.

The two parts are separate commands so that only the mood one needs the Claude key.
"""

import argparse
import json
import os
import sys
import traceback
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from doom import data, mood
from doom.data import UK
from doom.model import fit, load_settings
from doom.reasons import reasons
from doom.simulate import RELEGATED, simulate, table

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "site/data"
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


def _season(matches) -> str:
    first = min(m.kickoff for m in matches if m.kickoff)
    start = first.year if first.month >= 7 else first.year - 1
    return f"{start}-{(start + 1) % 100:02d}"


def _number(matches, absences, now: datetime) -> dict:
    data.require_odds(matches, now)
    s = load_settings(ROOT / "config/settings.json")
    deductions = json.loads((ROOT / "config/deductions.json").read_text(encoding="utf-8"))
    base = simulate(matches, fit(matches, s, now), s, absences, deductions, as_of=now)
    why = reasons(matches, s, absences, deductions, base, now)
    clubs = len(table(matches, deductions))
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
    }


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
