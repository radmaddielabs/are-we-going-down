"""Say what is moving the number, by rerunning the season with one thing changed."""

import math
from dataclasses import replace
from itertools import takewhile

from doom.model import fit
from doom.simulate import RIVAL_POINTS, simulate, table

CLUB = "Everton"
NUMBERS = ("no one two three four five six seven eight nine ten eleven twelve thirteen "
           "fourteen fifteen sixteen seventeen eighteen nineteen").split()


def reasons(matches, s, absences, deductions, base, as_of) -> list[dict]:
    """`base` must come from `simulate` with its default n and seed and the same `as_of`.

    delta: points of percentage added to the odds by the real thing, compared with
    a season where every game counts equally, our opponents are average, nobody is
    injured at any club, or the clubs around us are rated average.
    """
    ratings = fit(matches, s, as_of)
    all_season = fit(matches, replace(s, half_life_days=math.inf), as_of)

    def reason(name, text, r=ratings, missing=absences, **switch):
        rerun = simulate(matches, r, s, missing, deductions, as_of=as_of, **switch)
        return {"id": name, "delta": round(base.pct - rerun.pct, 1) + 0.0,  # no -0.0
                "text": text}

    return [
        reason("form", form_text(matches), r=all_season),
        reason("fixtures", fixtures_text(matches, as_of), neutral_opponents=True),
        reason("injuries", injuries_text(absences, as_of), missing=()),
        reason("rivals", rivals_text(matches, ratings, deductions), average_rivals=True),
    ]


def _number(n: int) -> str:
    return NUMBERS[n] if n < len(NUMBERS) else str(n)


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:]


def _ours(matches) -> list:
    return [m for m in matches if CLUB in (m.home, m.away)]


def form_text(matches) -> str:
    played = [m for m in _ours(matches) if m.hg is not None and m.kickoff]
    margins = [(m.hg - m.ag) * (1 if m.home == CLUB else -1)
               for m in sorted(played, key=lambda m: m.kickoff, reverse=True)]

    def run(test):
        return len(list(takewhile(test, margins)))

    wins, unbeaten = run(lambda x: x > 0), run(lambda x: x >= 0)
    defeats, winless = run(lambda x: x < 0), run(lambda x: x <= 0)
    if not margins:
        return "No games played yet."
    if wins >= 3:
        return _sentence(f"{_number(wins)} wins in a row.")
    if defeats >= 2 and defeats == winless:
        return _sentence(f"{_number(defeats)} defeats in a row.")
    if winless >= 3 and winless >= unbeaten:
        return _sentence(f"{_number(winless)} without a win.")
    if unbeaten >= 3:
        return f"Unbeaten in {_number(unbeaten)}."
    if wins == 2:
        return "Two wins in a row."
    return f"{'Won' if wins else 'Lost' if defeats else 'Drew'} the last one."


def fixtures_text(matches, as_of) -> str:
    left = [m for m in _ours(matches) if m.hg is None]
    # A game already under way is still to be decided, but it is not "next"
    dated = sorted((m for m in left if m.kickoff and m.kickoff > as_of), key=lambda m: m.kickoff)

    def opponent(m):
        return (m.away, "at home") if m.home == CLUB else (m.home, "away")

    if not left:
        return "No games left."
    if len(left) == 1:
        return "One game left: {} {}.".format(*opponent(left[0]))
    if not dated:
        return _sentence(f"{_number(len(left))} games left, dates to be confirmed.")
    first = "{} {} next".format(*opponent(dated[0]))
    if len(dated) == 1:
        return f"{first}, with {_number(len(left) - 1)} more to play."
    return "{}, then {} {}.".format(first, *opponent(dated[1]))


def injuries_text(absences, as_of) -> str:
    """Only who is missing, because the delta covers every club and can go either way."""
    ours = sorted((a for a in absences if a.club == CLUB and a.share > 0
                   and (a.until is None or a.until > as_of.date())), key=lambda a: -a.share)
    if not ours:
        return "No regulars missing (estimate)"
    names = [a.player for a in ours[:3]]
    if len(ours) > 3:
        names.append(f"{_number(len(ours) - 3)} more")
    listed = " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))
    return f"Out or doubtful: {listed} (estimate)"


def rivals_text(matches, ratings, deductions) -> str:
    points = {row[0]: row[1] for row in table(matches, deductions)}
    near = [c for c in points if c != CLUB and abs(points[c] - points[CLUB]) <= RIVAL_POINTS]
    weak = sum(ratings.attack[c] < ratings.defence[c] for c in near)
    within = f"within {_number(RIVAL_POINTS)} points of us"
    if not near:
        return f"No other club {within}."
    if len(near) == 1:
        return f"One club {within}, rated {'below average' if weak else 'average or better'}."
    share = "none" if not weak else "all" if weak == len(near) else _number(weak)
    return _sentence(f"{_number(len(near))} clubs {within}, {share} of them rated below average.")
