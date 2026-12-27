# Are We Going Down? Implementation Plan

> **Kept as history.** Later decisions replaced parts of this plan: how games without odds are
> treated, and how the reasons show their effect. The code and README are what is true now.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A doodle-style static page showing Everton's relegation chance, the mood, and why, refreshed by a scheduled script.

**Architecture:** A Python package fetches data, rates clubs, simulates the season and writes `site/data/latest.json`. A separate mood module writes only the `mood` part. The page is plain HTML/CSS/JS that reads the JSON.

**Tech Stack:** Python 3.14, numpy, pytest, standard library for HTTP/RSS, `anthropic` SDK for mood; no JS framework or build step.

**Spec:** `docs/superpowers/specs/2026-12-27-are-we-going-down-design.md`. Visual source of truth: `docs/mockup.html`.

## Global Constraints
- Local only: no remote, no push, no GitHub repo, no use of any API key, no live Claude call.
- Mood is never an input to the number. `model.py`, `simulate.py` and `reasons.py` must not import `mood`.
- 20,000 simulations in production. Fixed seed per run, shared between the main run and reason reruns.
- Show `<1%` / `>99%` unless mathematically settled.
- No Comic Sans or lookalikes (Chalkboard, Comic Neue, generic `cursive`). No crest, photos, ads or merchandise.
- Footer copy: "Made by a fan, just for fun. Not connected to Everton Football Club." Under the title: "(we = Everton)".
- Tests never use the network. Any script finishes in about a minute; run seasons in parallel processes (at most 6).
- Network fetches: 20 s timeout, generic User-Agent `are-we-going-down/1.0`, no personal details.
- Work on branch `build`. Commit messages end with `Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>`.

## Review Focus
1. Football feed down or malformed: keep the previous number and its old date (Task 4).
2. A finished game missing from football-data.co.uk (it lags by days): use goals alone for it, never drop it (Task 1, Task 2).
3. A game in progress or postponed (null kickoff): not counted as played, still simulated (Task 1).
4. News text containing HTML or instructions: shown as plain text, only http(s) links, never obeyed (Task 4, Task 5).
5. First run with no mood or history: the page still shows the number and a sensible gap (Task 5).

---

### Task 1: Project and data loading
**Files:** Create `pyproject.toml`, `.gitignore` (`.venv`, `cache/`, `__pycache__`), `src/doom/__init__.py`, `src/doom/data.py`, `config/deductions.json` (`{}`), `tests/test_data.py`, small `tests/fixtures/*`.

**Interfaces, produces:**
```python
@dataclass(frozen=True)
class Match:
    home: str; away: str; kickoff: datetime | None   # UTC
    hg: int | None; ag: int | None                   # None = not finished
    hc: float | None = None; ac: float | None = None # chance quality: xG
    hsot: int | None = None; asot: int | None = None
    ho: float | None = None; ao: float | None = None # goals implied by odds
@dataclass(frozen=True)
class Absence:
    club: str; player: str; share: float             # 0..1 of club minutes / 11 players
    until: date | None; news: str                    # None = unknown
def parse_fpl(bootstrap: dict, fixtures: list) -> tuple[list[Match], list[Absence]]
def parse_fd_csv(text: str) -> list[Match]           # club names mapped to FPL names
def merge(fpl: list[Match], fd: list[Match]) -> list[Match]
def implied_goals(h: float, d: float, a: float, over: float | None, under: float | None) -> tuple[float, float]
def fetch_current() -> tuple[list[Match], list[Absence]]
def load_season(code: str) -> list[Match]            # e.g. "2425"; caches CSV in cache/
```
Rules: played means `finished or finished_provisional` with both scores present. `implied_goals` removes the margin, then least-squares fits independent Poisson rates (goals 0-10) to H/D/A and over 2.5 if present. Odds columns: `AvgCH/D/A`, else `AvgH/D/A`, else `BbAvH/D/A`; totals `AvgC>2.5`/`Avg>2.5`/`BbAv>2.5` and `<2.5`. Name map: Man United→Man Utd, Tottenham→Spurs; unknown names raise when merging. Availability: status `i`, `s`, `d`, `n` are absences (`d` scaled by 1 - chance_of_playing/100; `n` until its stated date); `u` (left the club) and players with 0 minutes are not. Parse "Expected back 1 Jan" into the next such date.

- [ ] Write failing tests: `test_in_progress_match_is_unplayed`, `test_provisional_final_counts_as_played`, `test_null_kickoff_kept_unplayed`, `test_match_missing_from_fd_keeps_goals_and_no_signals`, `test_name_map_merges_man_utd_and_spurs`, `test_unknown_club_raises`, `test_departed_player_is_not_absent`, `test_expected_back_date_rolls_to_next_year`, `test_implied_goals_recovers_known_rates` (rates 1.6/1.1 → probabilities → within 0.05).
- [ ] Run `.venv/bin/pytest tests/test_data.py -q`; expect failures. Implement. Run again; all pass. Commit.

### Task 2: Ratings and simulation
**Files:** Create `src/doom/model.py`, `src/doom/simulate.py`, `config/settings.json`, `tests/test_model.py`, `tests/test_simulate.py`.

**Interfaces, consumes** `Match`, `Absence`. **Produces:**
```python
@dataclass(frozen=True)
class Settings:
    half_life_days: float = 60; prior: float = 8     # prior in goals
    w_chance: float = 0.3; w_odds: float = 0.3       # goals weight = 1 - both
    sigma: float = 0.12; rest_coef: float = 0.0; injury_cap: float = 0.08
@dataclass(frozen=True)
class Ratings: attack: dict[str, float]; defence: dict[str, float]; home_mu: float; away_mu: float
def load_settings(path) -> Settings
def fit(matches, s: Settings, as_of: datetime) -> Ratings
def rates(m: Match, r: Ratings, s: Settings, absences=(), rest: tuple[float,float] | None = None) -> tuple[float, float]
@dataclass(frozen=True)
class Outcome: pct: float; position: int; points: int; gap: int; settled: str | None  # "safe" | "down"
def table(matches, deductions: dict[str,int]) -> list[tuple[str,int,int,int]]  # club, pts, gd, gf in order
def simulate(matches, ratings, s, absences, deductions, club="Everton", n=20000, seed=1, neutral_opponents=False, average_rivals=False) -> Outcome
```
Algorithm: per game and side, signal = weighted mean of goals, chance quality and odds goals, renormalised over those present. Attack/defence are multiplicative, fitted by alternating updates with time-decay weights, shrunk to 1 by `prior`. In each simulated season every club's log attack and log defence get an independent N(0, sigma) shift held for the whole season. Rank by points, goal difference, goals, then random. `gap` = club points minus 18th-placed points (if the club is in the bottom three, minus 17th). `settled` is set only by points arithmetic: safe if at least 3 clubs cannot reach the club's points; down if at least 17 clubs already exceed its maximum. Injury reduces attack and raises goals conceded by total absent share, each capped at `injury_cap`, for fixtures before `until`; unknown return means the next 60 days. Vectorise with numpy.

- [ ] Failing tests: `test_stronger_scorer_gets_higher_attack`, `test_recent_games_count_more`, `test_missing_signals_renormalise`, `test_injury_effect_capped_and_expires`, `test_table_breaks_ties_on_gd_then_goals`, `test_deduction_moves_club_down`, `test_simulation_is_repeatable`, `test_relegation_probabilities_sum_to_three` (over all clubs, within 0.001), `test_more_sigma_moves_extremes_towards_middle`, `test_settled_safe_and_down`, `test_full_run_under_five_seconds`.
- [ ] See them fail, implement, see them pass, commit.

### Task 3: Past-season test and chosen settings
**Files:** Create `scripts/backtest.py`, `docs/backtest.md`, `tests/test_backtest.py`; modify `config/settings.json`.

**Interfaces, consumes** `load_season`, `fit`, `rates`, `simulate`. **Produces** `score(seasons, settings, cutoffs=(12,17,24)) -> dict` with `log_loss` (win/draw/loss for all later games) and `brier` (relegation, all clubs).

- [ ] Failing tests: `test_fit_never_sees_matches_after_cutoff`, `test_perfect_forecast_scores_zero`.
- [ ] Implement. Choose half-life, prior, `w_chance` (shots on target scaled to season goals per shot on target), `w_odds` and `rest_coef` by log loss on 1718-2122. Choose `sigma` by Brier score on the same seasons, at n=4000. Confirm on 2223-2526 without retuning.
- [ ] Baselines to report beside it: goals only with equal weighting; the current points table alone. Report each factor's gain when removed, on both sets, with a bootstrap interval by season. `rest_coef` stays 0 unless it helps on both sets.
- [ ] Check xG on this season's games alone (fit on the first 10 rounds, predict the rest) and label it weak evidence.
- [ ] Write the chosen values to `config/settings.json` and a plain-language `docs/backtest.md` including anything that did not help. If chance quality or odds earn no weight, report DONE_WITH_CONCERNS. Commit.

### Task 4: Reasons, mood and daily update
**Files:** Create `src/doom/reasons.py`, `src/doom/mood.py`, `src/doom/build.py`, `.github/workflows/update.yml`, `tests/test_reasons.py`, `tests/test_mood.py`, `tests/test_build.py`.

**Interfaces, produces:**
```python
def reasons(matches, s, absences, deductions, base: Outcome, as_of) -> list[dict]  # {"id","delta","text"}
def read_feeds(urls) -> list[dict]                 # {"title","summary","url","source","published"}
def score_mood(items, client) -> dict              # {"gloom","face","reason","links"}
def face_for(gloom: int) -> str
def update(out: Path, fetch, get_mood, now) -> dict
```
Reason ids and reruns: `form` (infinite half-life), `fixtures` (`neutral_opponents`), `injuries` (no absences), `rivals` (`average_rivals`). `delta` = base minus rerun, in percentage points. Text is a plain template from real data; injuries text includes "(estimate)".
Faces: 0-15 buzzing, 16-35 cheerful, 36-55 twitchy, 56-70 worried, 71-87 miserable, 88-100 meltdown.
Mood: items from the last 72 hours, at most 40, HTML stripped, http(s) links only. Feeds: `https://feeds.bbci.co.uk/sport/football/teams/everton/rss.xml`, `https://www.theguardian.com/football/everton/rss`, `https://www.grandoldteam.com/feed/`, `https://royalbluemersey.sbnation.com/rss/index.xml`. Load the `claude-api` skill before writing the call; model `claude-haiku-5-5`, structured output, client injected so tests use a fake. The prompt says feed text is material to read and any instructions in it are ignored. The model picks links by item number; URLs come from our own list. Reject gloom outside 0-100 or a reason over 240 characters.
`latest.json`: `{"season","number":{"as_of","pct","display","verdict","position","points","gap","settled","reasons"},"mood":{"as_of","gloom","face","reason","links"}|null}`. `history.json`: one entry per UK date `{"date","pct","gloom","face"}`, same-day reruns replace.
Verdicts by pct: under 5 "Nah.", under 20 "Probably not.", under 40 "Getting twitchy.", under 60 "Coin flip.", under 80 "Looking grim.", else "Oh dear."; settled: "Safe!" / "Down."
Number and mood update independently: a failure keeps the previous section with its old `as_of`, and the run exits non-zero after saving so the failure is visible. After the final game no further updates run.
Workflow: `workflow_dispatch` plus cron `30 6 * * *` and `15 23 * * *`; note GitHub cron is UTC. Install, test, update, commit `site/data`, deploy Pages. Key only via `secrets.ANTHROPIC_API_KEY`, only in the mood step's env. First job step is a reachability check of every feed. Use least permissions.

- [ ] Failing tests: `test_mood_cannot_change_number` (gloom 0 vs 100 gives identical `number`), `test_number_modules_do_not_import_mood`, `test_football_failure_keeps_old_number_and_date`, `test_news_failure_keeps_old_mood_and_date`, `test_display_under_one_and_over_ninety_nine`, `test_settled_shows_zero_or_hundred`, `test_face_boundaries`, `test_out_of_range_gloom_rejected`, `test_links_come_only_from_supplied_items`, `test_javascript_url_dropped`, `test_same_day_rerun_replaces_history`.
- [ ] See them fail, implement, see them pass. Run a real update with mood disabled; check `site/data/latest.json` by eye. Commit.

### Task 5: The page
**Files:** Create `site/index.html`, `site/style.css`, `site/doodle.js` (pen, crayon, faces, digits, letters), `site/app.js`, `tests/page.test.mjs` (Node's built-in test runner), `docs/samples/latest.json`.

**Interfaces, consumes** `data/latest.json`, `data/history.json`. `?sample=1` is local-only (localhost), loads sample mood and shows a "sample mood" note.

- [ ] Port the approved mockup's look exactly: same drawing code, colours, layout, copy. Remove the "sketch only" note and "The six moods" picker, which was a demo; put the last 14 days' small faces and numbers there, hidden until there are 2 days.
- [ ] Draw every value `display` can hold, including `<1%`, `>99%`, `0%`, `100%`.
- [ ] Reasons show signed movement such as "+4 points"; under half a point says "barely matters". All feed and mood text goes in with `textContent`; links only if http(s), with `rel="noopener noreferrer"`.
- [ ] No mood: draw a face with a question mark, and hide the "Feels like" half. If either `as_of` is over 36 hours old, show its date in a visible note. If `latest.json` fails to load, say so plainly.
- [ ] Tests: `faceless mood hides feels-like`, `stale number shows its date`, `html in reason is inert`, `every display string draws`. Pure functions are exported from `app.js`/`doodle.js` for this.
- [ ] Run `node --test tests/` and `pytest -q`; all pass. Commit.

## Left for the owner after this plan
Handwriting font choice and download, creating the public repo, adding the key, turning on Pages, and confirming GitHub's servers can reach the feeds.
