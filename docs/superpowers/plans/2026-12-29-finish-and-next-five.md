# Finish Chart and Next Five Games Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Show where Everton are likely to finish and the win/draw/lose chances of their next five league games.

**Architecture:** The main simulation already plays out every score and final table; it will also return finishing places and results. `build.py` writes them to `latest.json` as two new optional fields. The page draws them, and hides them when they are missing.

**Tech Stack:** Python 3.12+, numpy, pytest; plain HTML/CSS/JS, Node 22+ test runner. No new packages.

**Spec:** `docs/superpowers/specs/2026-12-29-finish-and-next-five-design.md`

## Global Constraints
- Today's number must not change: same inputs and seed give the same `pct`, reasons, `next` and `drop`.
- Mood is never an input to any new value.
- No predicted scores, predicted winners, xG, predicted table or cup games on the page.
- Do not change `config/settings.json`, and do not tune anything to pass the past-season check.
- Data goes on the page as text only, never as HTML. No inline styles or scripts (the page's security policy blocks them).
- Tests never use the network. No paid Claude calls: never run `doom.build mood`.
- Work on branch `finish-and-next-five`, cut from `origin/main`, in its own worktree. Do not push, merge or run the GitHub workflow without the owner's go-ahead. Do not commit changes to `site/data`.
- Commit messages end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`. Keep the repo's own git identity.

## Review Focus
1. Our next game has kicked off but the data is not refreshed yet: the other four games still show, headed "The next four", with no points line (Task 4).
2. Saved data from before this change, or a malformed new field: only that part hides (Tasks 4 and 5).
3. A postponed game with no date: not listed, and the next dated game takes its place (Task 3).
4. A tiny but real chance of a place: a visible nub, not an empty gap (Task 5).
5. Safe with games left: the finish chart stays, but its red-bits line and the games list go (Tasks 3 and 5).

---

### Task 1: Keep finishes and results from the simulation

**Files:** Modify `src/doom/simulate.py`. Test `tests/test_simulate.py`. Commit the design and this plan first.

**Interfaces, produces:**
```python
@dataclass(frozen=True)
class Seasons:
    odds: dict[str, float]                   # as relegation_odds returns now
    finishes: dict[str, tuple[float, ...]]   # club -> share of seasons in each place, 1st first
    results: dict[Match, tuple[float, float, float]]  # watched game -> home win, draw, away win

def play_out(matches, ratings, s, absences, deductions, n, seed, as_of=None,
             neutral_opponents=False, average_rivals=False, club="Everton",
             what_if=None, watch=()) -> Seasons
def relegation_odds(...) -> dict[str, float]  # signature unchanged; returns play_out(...).odds
def simulate(..., *, as_of=None, watch=()) -> Outcome
def finish_range(shares) -> tuple[int, int, int]  # (middle, low, high), as places from 1
```
`Outcome` gains `finish: tuple[float, ...] = ()` (the club's own) and `results: dict = field(default_factory=dict)`, both after `odds`.

- [ ] **Step 1: Write the failing tests**

```python
def test_finishes_agree_with_the_relegation_odds():
    ms, r = season(190), spread()
    seen = play_out(ms, r, S, (), {}, 4000, 1)
    assert seen.odds == odds(ms, r)
    for club, shares in seen.finishes.items():
        assert len(shares) == 20 and sum(shares) == pytest.approx(1)
        assert sum(shares[-3:]) == pytest.approx(seen.odds[club])
    for place in zip(*seen.finishes.values()):
        assert sum(place) == pytest.approx(1)  # one club in each place


def test_watching_games_changes_nothing_else():
    ms, r = season(190), spread()
    game = next(m for m in ms if m.hg is None and m.home == "Club01" and m.away == "Club19")
    plain = simulate(ms, r, S, (), {}, n=2000, seed=5)
    watched = simulate(ms, r, S, (), {}, n=2000, seed=5, watch=[game])
    assert (watched.pct, watched.odds, watched.finish) == (plain.pct, plain.odds, plain.finish)
    assert plain.results == {} and list(watched.results) == [game]
    win, draw, lose = watched.results[game]
    assert win > lose and win + draw + lose == pytest.approx(1)


def test_finish_range():
    assert finish_range([0.05, 0.05, 0.3, 0.2, 0.3, 0.1]) == (4, 2, 5)
    assert finish_range([0, 1, 0]) == (2, 2, 2)
```

- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_simulate.py -q`. Expected: import error for `play_out`.
- [ ] **Step 3: Implement.** Move the body of `relegation_odds` into `play_out`. Rank with one sort of the existing `score`; draw random numbers in exactly the same order. Count relegations as whole seasons before dividing, so `odds` stays bit-for-bit the same. In `finish_range`, each value is the first place where the running total reaches 0.5, 0.1 and 0.9, allowing 1e-9 for rounding.
- [ ] **Step 4:** Run `.venv/bin/pytest -q`. Expected: all pass, including the under-five-seconds test.
- [ ] **Step 5:** Commit: `feat: keep finishing places and results from the simulation`.

### Task 2: Check finishing places on past seasons

**Files:** Modify `scripts/backtest.py`, `docs/backtest.md`. Test `tests/test_backtest.py`.

**Interfaces:** Consumes `play_out`, `finish_range`. Produces:
```python
def finish_scores(code: str, s: Settings, cutoffs=CUTOFFS) -> np.ndarray
    # a row per club per cutoff: promised share in range, finished in range (0/1),
    # places the middle was out, places "stay where you are" was out
def check_finishes(s: Settings) -> bool     # prints both sets of seasons; True if CONFIRM passes
```
Running `scripts/backtest.py finishes` does only this check, with the settings in `config/settings.json`. The full run also includes it.

- [ ] **Step 1: Write the failing test.** With `load_season` patched to `season()` and `play_out` patched so every club has shares `[0, 0.5, 0.5, 0, 0, 0]` (range 2nd to 3rd, middle 2nd), assert `finish_scores("x", S, cutoffs=(CUTOFF,))` has six rows, column 0 is all 1.0, column 1 sums to 2, and column 2 sums to 11 (real places 1 to 6 against 2). Assert column 3 is the distance between `table(as_seen(...), {})` and `table(season(), {})`.
- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_backtest.py -q`. Expected: fails, no `finish_scores`.
- [ ] **Step 3: Implement.** Use final tables without deductions. Pass means, in the CONFIRM seasons: average of column 1 within 0.10 of column 0, and average of column 2 below column 3.
- [ ] **Step 4:** Run the tests, then `PYTHONPATH=src .venv/bin/python scripts/backtest.py finishes`. A rough run while planning gave the figures below; expect to land very close.

| | Promised in range | Really in range | Middle out by | Staying put out by |
|---|---|---|---|---|
| First five seasons | 89% | 92% | 1.5 places | 2.0 places |
| Last four seasons | 89% | 86% | 1.9 places | 2.0 places |

**If it fails, stop and tell the owner. Do not start Task 5.**

- [ ] **Step 5:** Add a "Finishing places" section to `docs/backtest.md` with the real figures, saying plainly that in the last four seasons the middle guess only just beat staying put. Commit: `test: check finishing places on past seasons`.

### Task 3: Save the new values

**Files:** Modify `src/doom/build.py`, `README.md` (extend the paragraph on what the number update works out). Test `tests/test_build.py`.

**Interfaces:** Consumes `simulate(..., watch=)`, `Outcome.finish`, `Outcome.results`, `finish_range`, `coming_up`. Produces two new keys in `number`:
```python
"finish": {"places": [20 shares, 4 decimals], "middle": 14, "low": 10, "high": 17}  # None when final
"upcoming": {"games": [{"club": "Leeds", "home": False, "kickoff": "...",
                        "win": 27, "draw": 26, "lose": 47}], "points": 6.3}         # None when settled or no games
def whole_percents(shares) -> list[int]
```
Games are our next five dated ones, soonest first, with short club names and results from our side. `points` is the unrounded sum of 3 × win + draw, saved to 2 decimals.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("shares, whole", [
    ((0.274, 0.263, 0.463), [28, 26, 46]), ((1 / 3, 1 / 3, 1 / 3), [34, 33, 33]),
    ((1.0, 0.0, 0.0), [100, 0, 0])])
def test_whole_percents_add_up(shares, whole):
    assert build.whole_percents(shares) == whole
```
  Also, using the file's existing helpers:
  - `test_upcoming_lists_our_next_games`: with `season(played=0)`, `NOW` moved to `START - 1 day`, there are five games in kickoff order; the first matches `next` on club, home and kickoff; each row totals 100; `points` is within 0.2 of the sum rebuilt from the rounded rows. Give Everton much higher odds than everyone else: win beats lose both home and away.
  - `test_upcoming_skips_a_postponed_game`: blanking the first game's kickoff removes it and lists the one after.
  - `test_finish_matches_the_number`: the last three places total `pct / 100` within 0.001, and `low <= middle <= high`.
  - `test_settled_and_final_hide_what_is_over`: settled safe with games left gives `upcoming` None and `finish` present; a finished season gives both None.
  - Add both keys to the set in `test_saves_both_sections`, and extend `test_mood_cannot_change_number`'s season so both are non-null there.
- [ ] **Step 2:** Run `.venv/bin/pytest tests/test_build.py -q`. Expected: the new tests fail.
- [ ] **Step 3: Implement** as `_finish(base, final)` and `_upcoming(games, base)`. Pass `watch=coming_up(matches, now)[:5]` to the one main `simulate` call; add no extra simulation. `whole_percents` rounds down, then gives the spare points to the largest remainders, earliest first on a tie.
- [ ] **Step 4:** Run `.venv/bin/pytest -q`. Expected: all pass.
- [ ] **Step 5: Prove the number is unchanged on real data.** In a scratch script, fetch once with `data.fetch_current()`, then call `_number` with the same matches, absences and time using this branch and `origin/main`. Every key except the two new ones must be equal. Commit: `feat: save finishing places and the next five games`.

### Task 4: The next five games on the page

**Files:** Modify `site/index.html`, `site/app.js`, `site/style.css`. Test `tests/page.test.mjs`.

**Interfaces:** Consumes `number.upcoming`. Produces, exported from `app.js`:
```js
readUpcoming(saved)            // the object if every game and `points` is valid, otherwise null
gamesLeft(upcoming, now)       // games for which isComing(game, now)
pointsLine(upcoming, now)      // small print under the list
```
Markup, inside `#next`: wrap the current game in `<div id="next-one">`, with `<p class="small">Our chance of going down if we:</p>` **above** `#results` and the old line below it removed. Then `<div id="upcoming" hidden>` holding `<h3 id="upcoming-title">`, `<table id="games" aria-labelledby="upcoming-title">` and `<p class="small" id="points">`.

- [ ] **Step 1: Write the failing tests.** With Leeds (A) 1 Jan 27/26/47 and Villa (H) 5 Jan 41/25/34 as the first of five games and `points: 6.32`, assert:
  - title "The next five"; header row "Win", "Draw", "Lose" after an empty first cell; first row reads "Leeds (A)", "1 Jan", "27%", "26%", "47%";
  - small print "About 6 points from these, on average. League games only."; "About 1 point from these" when it rounds to 1;
  - four hours after the first kickoff: `#next-one` hidden, `#next` still shown, title "The next four", small print only "League games only.";
  - one game left: `#upcoming` hidden, `#next-one` still shown;
  - `undefined`, `null`, `{games: "x"}`, a bad kickoff, a non-numeric percentage and non-numeric `points` each hide `#upcoming` and nothing else;
  - HTML in a club name stays text;
  - in the page source, "Our chance of going down if we:" comes before `id="results"`.
- [ ] **Step 2:** Run `node --test tests/*.test.mjs`. Expected: the new tests fail.
- [ ] **Step 3: Implement.** Hide `#next` only when both parts are hidden. Reuse the `#drop` table styles, `heading()`, `WORDS`, `ukDate` and `isComing`. Dates are UK time and may wrap under the club name on phones; the three percentages never wrap.
- [ ] **Step 4:** Run both test suites. Expected: all pass. Commit: `feat: show the next five games`.

### Task 5: The finish chart

**Files:** Modify `site/doodle.js`, `site/index.html`, `site/app.js`, `site/style.css`. Test `tests/page.test.mjs`.

**Interfaces:** Consumes `number.finish`. Produces `bars(places)` from `doodle.js` (shapes for a 640 by 200 picture) and, from `app.js`:
```js
readFinish(saved)              // the object if valid, otherwise null
finishLine({middle, low, high})
redLine({display, settled})    // "" when display is "0%" or "100%"
```
Markup, straight after `#next`: `<section class="box" id="finish" hidden>` with `<h2>Where will we finish?</h2>`, `<div id="bars">`, a decorative `aria-hidden` row of labels "1st", "10th", "20th", `<p id="finish-line">`, `<p class="small" id="finish-red">`.

- [ ] **Step 1: Write the failing tests**
  - `finishLine({middle: 14, low: 10, high: 17})` is "About 14th. Most likely somewhere from 10th to 17th."; with all three 14 it is "About 14th."
  - `redLine({display: "7%", settled: null})` is "The red bits are the 7%."; for "0%" and "100%" it is "".
  - `bars()`: 18th to 20th use the red `#d6392c` and the rest the biro blue `#1d3a94`; a place with share 0 draws no bar; a share of 0.0001 draws one at least 4 units tall; the most likely place is tallest; no `NaN`; two calls give identical shapes.
  - The picture's `aria-label` equals the finish line.
  - `#finish` hides for `undefined`, `null`, 19 places, a negative or non-numeric share, and a middle of 0 or 21, while the hero still shows.
  - `showFailure()` hides `#finish`.
- [ ] **Step 2:** Run `node --test tests/*.test.mjs`. Expected: the new tests fail.
- [ ] **Step 3: Implement.** Draw each bar as a crayon zigzag inside a rectangle with a loose pen outline, on one wobbly baseline. Seed each bar by its place so the wobble never changes. Scale heights to the most likely place. Put labels on a 20-column grid so they sit under bars 1, 10 and 20.
- [ ] **Step 4:** Run both test suites. Expected: all pass.
- [ ] **Step 5: Look at it.** Run `.venv/bin/python -m doom.build number` (free, no key), serve with `python3 -m http.server -d site`, and check at 375 and 1280 wide: nothing overflows, the labels line up, the red shows, and the two sets of percentages in "What's next?" do not read as the same thing. Repeat with "Crystal Palace" and "Bournemouth" in the list. Then restore `site/data` with `git restore site/data`.
- [ ] **Step 6:** Commit: `feat: show where we might finish`.

## After the tasks
Review the whole branch, then show the owner phone and desktop screenshots. Merging and publishing are the owner's decision. Page edits go live at the next scheduled run, or when the workflow is run by hand.
