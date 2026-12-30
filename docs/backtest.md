# Does the forecast work? A test on past seasons

Run on 27 December 2026 (finishing places added on 29 December). Repeat it with `PYTHONPATH=src .venv/bin/python scripts/backtest.py`.

**Short version.** On seasons it had not been tuned on, the forecast scored better on average than
every simpler method we tried. It clearly beat a model using goals only. Its lead over our best
version without betting odds could be luck. Odds were the largest single gain in the first five
seasons, but how much they help is uncertain in the last four. Chance quality adds nothing we can
measure once the odds are in. Rest between games is switched off.

## What we did

We took nine finished seasons, 2017-18 to 2025-26. In each we stopped the clock after 120, 170 and
240 games (12, 17 and 24 rounds' worth), hid everything later, and asked for a forecast. Then we
compared it with what happened.

- The first five seasons were used to choose the settings.
- The last four were used to check those settings. No setting was changed after seeing them.
  They did have a veto on rest, which had to help in both sets to be used.
- Later we also changed how games with missing odds are treated, and tested that on both sets
  (see "When odds are late").

There are two scores, and lower is better for both:

- **Match score** (log loss): how much chance we gave to the results that came up, over every
  later game. A blind guess at win, draw or loss scores 1.099.
- **Relegation score** (Brier): how far each club's relegation chance was from the truth. Giving
  all 20 clubs 15% scores 0.1275.

## Forecast against simpler methods

| Method | Match, first five | Match, last four | Relegation, first five | Relegation, last four |
|---|---|---|---|---|
| **Chosen settings** | **0.9515** | **0.9825** | **0.0481** | **0.0409** |
| Best version without odds | 0.9698 | 0.9899 | 0.0565 | 0.0475 |
| Goals only, all games equal | 0.9799 | 1.0009 | 0.0601 | 0.0553 |
| Home/draw/away rates so far | 1.0561 | 1.0763 | - | - |
| "The bottom three now go down" | - | - | 0.0667 | 0.0750 |
| Bottom three now, at their usual rate | - | - | 0.0557 | 0.0644 |

In the last four seasons the match score beat goals only by 0.0184 (range 0.0028 to 0.0340), but
the best version without odds by only 0.0075 (range -0.0026 to 0.0181), so that lead may be luck.

The last-four columns are the fair ones. The first five seasons were used for tuning, so those
numbers flatter us.

The last row is a tougher use of the table. In the first five seasons 73%, 67% and 93% of the
bottom three at each stopping point went down, so it gives them those chances instead of 100%.
Against it, our lead is clear in the last four seasons (0.024 better, range 0.009 to 0.035) but not
in the first five (0.008 better, range -0.004 to 0.029), where it beat us in three seasons.

## What each ingredient adds

Each number is how much worse the match score gets when that ingredient is taken out. Plus means
it helps. The brackets are a 95% range from resampling whole seasons. With only five and four
seasons those ranges are rough, and probably too narrow.

| Ingredient | First five seasons | Last four seasons | Verdict |
|---|---|---|---|
| Betting odds, against the best version without them | +0.0184 [+0.0116, +0.0275] | +0.0075 [-0.0026, +0.0181] | Helped in the first five, uncertain in the last four |
| Betting odds, simply removed | +0.0299 [+0.0224, +0.0384] | +0.0111 [+0.0012, +0.0252] | Helps, but an easier test |
| Chance quality | -0.0003 [-0.0007, +0.0001] | +0.0015 [-0.0003, +0.0028] | No measurable help |
| Recent games count more | +0.0003 [-0.0005, +0.0014] | +0.0038 [+0.0019, +0.0056] | Unproven: helped only in the later set |
| Rest between games | 0 (switched off) | 0 (switched off) | Did not help |

- **Odds.** Simply removing them leaves chance quality alone, which is a weak opponent. The fairer
  test is against the best version we could tune without odds, and that is the first row.
- **Chance quality.** It keeps a 10% weight only because of a rule set before the test: when
  settings score almost the same, take the one closest to where we started. Odds alone scored a
  hair better in the first five seasons. Without odds, adding chance quality to goals does help
  (+0.0100 [+0.0036, +0.0144], then +0.0110 [+0.0054, +0.0181]). The likely reason is that
  bookmakers already take it into account.
- **Goals** end up with no weight in the ratings. Scores still set the points table.
- **Rest.** Giving the better-rested club a small boost scored worse by 0.0003 [-0.0004, +0.0009]
  in the first five seasons, which is within noise, and by 0.0016 [+0.0007, +0.0026] in the last
  four. Oddly, a small boost to the *less* rested club scored better in the last four (by 0.0013
  [+0.0004, +0.0023]) but not in the first five (worse by 0.0001 [-0.0006, +0.0006]). We only use
  rest if it helps in both sets, so it stays off.

## When odds are late

Odds and xG arrive a few days after a game. At first we rated such games on the score alone, at
full weight, even though scores had earned no weight. That mattered: on 27 December seven games
were waiting, and that rule put Everton at 17.8% where the new one says 9.5%.

The new rule: a game counts only as much as the information we have for it. With odds only it
counts 90%, with xG only 10%, and with neither it does not touch the ratings. It always counts in
the table.

We tested both rules by hiding the odds and shots of the last 7 games, then the last 10, at every
stopping point:

| | Match, first five | Match, last four | Relegation, first five | Relegation, last four |
|---|---|---|---|---|
| Nothing missing | 0.9515 | 0.9825 | 0.0481 | 0.0409 |
| Last 7 missing, old rule | 0.9575 | 0.9866 | 0.0536 | 0.0434 |
| Last 7 missing, **new rule** | 0.9519 | 0.9839 | 0.0480 | 0.0415 |
| Last 10 missing, old rule | 0.9612 | 0.9886 | 0.0574 | 0.0429 |
| Last 10 missing, **new rule** | 0.9522 | 0.9845 | 0.0484 | 0.0422 |

New rule minus old rule, so minus means the new one is better:

| | First five seasons | Last four seasons |
|---|---|---|
| Match, last 7 | -0.0056 [-0.0080, -0.0027] | -0.0027 [-0.0123, +0.0040] |
| Match, last 10 | -0.0090 [-0.0142, -0.0035] | -0.0041 [-0.0116, +0.0015] |
| Relegation, last 7 | -0.0056 [-0.0119, -0.0003] | -0.0019 [-0.0091, +0.0032] |
| Relegation, last 10 | -0.0090 [-0.0138, -0.0039] | -0.0007 [-0.0062, +0.0049] |

The new rule was better on average in all eight comparisons. It was clearly better in the first
five seasons. In the last four the gain could be luck, and most of the match gain came from one
season, 2024-25.

## Chosen settings

| Setting | Was | Now | Why |
|---|---|---|---|
| Half-life of a game, days | 60 | 60 | 30 days to "never fades" all scored within 0.001 |
| Pull towards average, goals | 8 | 0.5 | Lower was better at every step; going below 0.5 gained less than 0.0005 in a separate check that is not in the script |
| Weight on chance quality | 0.3 | 0.1 | See above |
| Weight on odds | 0.3 | 0.9 | See above |
| Unknown strength of each club | 0.12 | 0.06 | See below |
| Rest | 0 | 0 | See above |
| Injury cap | 0.08 | 0.04 | A judgement. Past injuries are not in the data, so it is untested |

Nine of 2,640 combinations were within 0.0005 of the best, and we took the one nearest the
starting values. We first tried pulls of 4 and up; the best was at the edge, so we added lower
ones. That was done on the first five seasons only.

**Unknown strength** was chosen on the relegation score in the first five seasons. We wrote the
rule for choosing it after seeing this curve, but before scoring the last four seasons:

| Setting | 0 | 0.06 | 0.12 | 0.18 | 0.24 | 0.30 |
|---|---|---|---|---|---|---|
| Relegation score | 0.0479 | 0.0481 | 0.0494 | 0.0510 | 0.0532 | 0.0558 |

0.06 beat 0.12 in all five seasons (by 0.0013 on average, range 0.0007 to 0.0019). Zero was no
clearer a winner than 0.06, so we took the one nearer the starting value.

## Do the percentages mean what they say?

Last four seasons, every club at every stopping point:

| We said | Forecasts | Our average | Really went down |
|---|---|---|---|
| 0-5% | 166 | 0.5% | 0% |
| 5-20% | 23 | 10.6% | 17.4% |
| 20-50% | 16 | 30.1% | 18.8% |
| 50-80% | 16 | 65.1% | 62.5% |
| 80-100% | 19 | 92.3% | 100% |

That is about right for groups this small. The same club can appear up to three times a season, so
there is less evidence here than the counts suggest.

## Finishing places

We also checked where we say each club will finish. For every club we give a middle guess (at
least half the time it finishes there or higher) and a range that leaves out only the unlikeliest
places at either end, at most a tenth of outcomes each. Here "staying put" means guessing each club
ends where it is now. Points deductions are left out of the forecast and of the real final tables.

| | First five seasons | Last four seasons |
|---|---|---|
| Promised to finish in the range | 89.4% | 89.0% |
| Really finished in the range | 91.7% | 85.8% |
| Middle guess out by, places on average | 1.52 | 1.85 |
| Staying put out by, places on average | 1.96 | 2.04 |

The rule, on the last four seasons only: clubs must finish in the range within 10 points of how
often we promised, and the middle guess must beat staying put. It passed. But in those seasons the
middle guess only just beat staying put, by 0.19 of a place. The range is the more useful thing to
show. It is promised at about 89%, not 80%, because whole places are counted at both ends.

Repeat just this check, with the current settings, with
`PYTHONPATH=src .venv/bin/python scripts/backtest.py finishes`.

## This season's xG (weak evidence)

Old seasons have no xG, so the test above used shots on target instead. For real xG we have only
this season: fit on the first 100 games, scored on the next 67. At the chosen weight xG improved
the match score by 0.0026, give or take 0.0058. That could easily be luck. Without odds, using
only xG scored 0.0034 worse than using only goals, give or take 0.0951, which tells us nothing.

The forecast itself scored 1.0853 on those 67 games, barely better than a blind guess (1.099).
That is too few games to judge it by.

## Limits

- Nine seasons is 27 relegations. Small differences here are not to be trusted.
- Some seasons are much harder than others. 2022-23 was poor for every method (0.131 for ours).
- Points deductions are not forecast. We gave Everton (8) and Nottingham Forest (4) theirs only
  when working out who really went down in 2023-24. All nine bottom threes were checked: none of
  those clubs played in the next season's league.
- Injuries were not in the past-season forecasts.
- Real kick-off dates of later games were used, including rearranged ones. With rest switched off
  that makes no difference to the forecast.
- A game waiting for its odds counts for only 10% in the ratings if its xG has arrived, and not at
  all if neither has. So a very recent change in form shows up a few days late.
- The ratings assume clubs stay about as good as they are now. New managers and January signings
  are not foreseen.
