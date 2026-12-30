"""Say what is moving the number, by rerunning the season with one thing changed."""

import math
from dataclasses import replace
from itertools import takewhile

from doom.model import fit
from doom.simulate import RIVAL_POINTS, simulate, table

CLUB = "Everton"
NUMBERS = ("no one two three four five six seven eight nine ten eleven twelve thirteen "
           "fourteen fifteen sixteen seventeen eighteen nineteen").split()
SHORT_NAMES = {"Coventry City": "Coventry", "Hull City": "Hull", "Ipswich Town": "Ipswich",
               "Nott'm Forest": "Forest"}

# How the last league games went -> what the delta says about our rating: the odds are
# higher for counting recent games more, much the same, or lower
FORM_CLAUSES = {
    "bad": ("and it's dragging our rating down",
            "but it's barely changed how we're rated",
            "but we're still rated better than earlier in the season"),
    "good": ("but we're still rated worse than earlier in the season",
             "but it's barely changed how we're rated",
             "and it's pushing our rating up"),
    "won": ("but we're rated worse than earlier in the season",
            "and we're rated much the same as earlier in the season",
            "and we're rated better than earlier in the season"),
    "drew": ("and we're rated worse than earlier in the season",
             "and we're rated much the same as earlier in the season",
             "and we're rated better than earlier in the season"),
    "lost": ("and we're rated worse than earlier in the season",
             "and we're rated much the same as earlier in the season",
             "but we're rated better than earlier in the season"),
}
# Who we are missing -> what the delta says, which covers every club's injuries: they
# hurt our chances, about cancel out, or help
INJURY_CLAUSES = {
    "some": ("and it hurts us more than most",
             "but it about evens out across the league",
             "but other clubs are missing more"),
    "nobody": ("but injuries elsewhere are hurting our chances",
               "and injuries elsewhere about even out",
               "while other clubs are missing players"),
}


def reasons(matches, s, absences, deductions, base, as_of) -> list[dict]:
    """`base` must come from `simulate` with its default n and seed and the same `as_of`.

    delta: points of percentage added to the odds by the real thing, compared with
    a season where every game counts equally, our opponents are average, nobody is
    injured at any club, or the clubs around us are rated average.
    """
    ratings = fit(matches, s, as_of)
    all_season = fit(matches, replace(s, half_life_days=math.inf), as_of)

    def delta(r=ratings, missing=absences, **switch):
        rerun = simulate(matches, r, s, missing, deductions, as_of=as_of, **switch)
        return round(base.pct - rerun.pct, 1) + 0.0  # no -0.0

    form, injuries = delta(r=all_season), delta(missing=())
    found = [
        ("form", form, form_text(matches, form)),
        ("fixtures", delta(neutral_opponents=True), fixtures_text(matches, as_of)),
        ("injuries", injuries, injuries_text(absences, as_of, injuries)),
        ("rivals", delta(average_rivals=True), rivals_text(matches, ratings, deductions)),
    ]
    return [{"id": name, "delta": change, "text": text} for name, change, text in found]


def _number(n: int) -> str:
    return NUMBERS[n] if n < len(NUMBERS) else str(n)


def _listed(names: list[str]) -> str:
    return " and ".join(filter(None, [", ".join(names[:-1]), names[-1]]))


def _sentence(text: str) -> str:
    return text[0].upper() + text[1:]


def _clause(clauses: tuple[str, str, str], delta: float) -> str:
    return clauses[0 if delta >= 0.5 else 2 if delta <= -0.5 else 1]


def _ours(matches) -> list:
    return [m for m in matches if CLUB in (m.home, m.away)]


def coming_up(matches, as_of) -> list:
    """Our dated games, soonest first. One already under way is undecided, but not "next"."""
    return sorted((m for m in _ours(matches) if m.hg is None and m.kickoff and m.kickoff > as_of),
                  key=lambda m: m.kickoff)


def form_text(matches, delta: float) -> str:
    played = [m for m in _ours(matches) if m.hg is not None and m.kickoff]
    margins = [(m.hg - m.ag) * (1 if m.home == CLUB else -1)
               for m in sorted(played, key=lambda m: m.kickoff, reverse=True)]

    def run(test):
        return len(list(takewhile(test, margins)))

    wins, unbeaten = run(lambda x: x > 0), run(lambda x: x >= 0)
    defeats, winless = run(lambda x: x < 0), run(lambda x: x <= 0)
    if not margins:
        return "No league games played yet."
    if wins >= 3:
        kind, text = "good", f"{_number(wins)} league wins in a row"
    elif defeats >= 2 and defeats == winless:
        kind, text = "bad", f"{_number(defeats)} league defeats in a row"
    elif winless >= 3 and winless >= unbeaten:
        kind, text = "bad", f"{_number(winless)} league games without a win"
    elif unbeaten >= 3:
        kind, text = "good", f"unbeaten in {_number(unbeaten)} league games"
    elif wins == 2:
        kind, text = "good", "two league wins in a row"
    else:
        kind = "won" if wins else "lost" if defeats else "drew"
        text = f"{kind} the last league game"
    return f"{_sentence(text)}, {_clause(FORM_CLAUSES[kind], delta)}."


def fixtures_text(matches, as_of) -> str:
    left = [m for m in _ours(matches) if m.hg is None]
    dated = coming_up(matches, as_of)

    def opponent(m):
        club, where = (m.away, "at home") if m.home == CLUB else (m.home, "away")
        return f"{SHORT_NAMES.get(club, club)} {where}"

    if not left:
        return "No league games left."
    if len(left) == 1:
        return f"One league game left: {opponent(left[0])}."
    if not dated:
        return _sentence(f"{_number(len(left))} league games left, dates to be confirmed.")
    first = f"{opponent(dated[0])} next in the league"
    if len(dated) == 1:
        return f"{first}, with {_number(len(left) - 1)} more to play."
    return f"{first}, then {opponent(dated[1])}."


def injuries_text(absences, as_of, delta: float) -> str:
    ours = sorted((a for a in absences if a.club == CLUB and a.share > 0
                   and (a.until is None or a.until > as_of.date())), key=lambda a: -a.share)
    if not ours:
        clause = _clause(INJURY_CLAUSES["nobody"], delta)
        return f"Nobody listed as missing for us, {clause} (estimate)"
    names = [a.player for a in ours[:3]]
    if len(ours) > 3:
        names.append(f"{_number(len(ours) - 3)} more")
    clause = _clause(INJURY_CLAUSES["some"], delta)
    return f"Out or doubtful: {_listed(names)}, {clause} (estimate)"


def rivals_text(matches, ratings, deductions) -> str:
    points = {row[0]: row[1] for row in table(matches, deductions)}
    near = [c for c in points if c != CLUB and abs(points[c] - points[CLUB]) <= RIVAL_POINTS]
    if not near:
        return f"No other club is within {_number(RIVAL_POINTS)} points of us."
    strength = {c: ratings.attack[c] / ratings.defence[c] for c in near}
    weakest = sorted((c for c in near if strength[c] < 1), key=strength.get)[:3]
    if not weakest:
        return f"Nobody within {_number(RIVAL_POINTS)} points of us is rated below average."
    return f"The lowest rated near us: {_listed([SHORT_NAMES.get(c, c) for c in weakest])}."
