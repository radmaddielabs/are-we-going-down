# Does the forecast work? A test on past seasons

Run on 27 December 2026. Repeat it with `PYTHONPATH=src .venv/bin/python scripts/backtest.py`.

**Short version.** The forecast beats every simpler method we tried on seasons it had not been
tuned on. Nearly all the improvement comes from the betting odds. Chance quality adds nothing we
can measure once the odds are in. Rest between games did not help and is switched off.

## What we did

We took nine finished seasons, 2017-18 to 2025-26. In each we stopped the clock after 120, 170 and
240 games (12, 17 and 24 rounds' worth), hid everything later, and asked for a forecast. Then we
compared it with what happened.

- The first five seasons were used to choose the settings.
- The last four were scored once with those settings. Nothing was changed afterwards.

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
| Betting odds | +0.0299 [+0.0224, +0.0384] | +0.0111 [+0.0012, +0.0252] | Helps |
| Chance quality | -0.0003 [-0.0007, +0.0001] | +0.0015 [-0.0003, +0.0028] | No measurable help |
| Recent games count more | +0.0003 [-0.0005, +0.0014] | +0.0038 [+0.0019, +0.0056] | Unproven: helped only in the later set |
| Rest between games | 0 (switched off) | 0 (switched off) | Did not help |

- **Odds.** Taking them out here leaves chance quality alone. Against the best version without
  odds, the gain is +0.0184 [+0.0116, +0.0275], then +0.0075 [-0.0026, +0.0181]. So the size of the
  benefit is uncertain on the later seasons.
- **Chance quality.** It keeps a 10% weight only because of a rule set before the test: when
  settings score almost the same, take the one closest to where we started. Odds alone scored a
  hair better in the first five seasons. Without odds, adding chance quality to goals does help
  (+0.0100 [+0.0036, +0.0144], then +0.0110 [+0.0054, +0.0181]). The likely reason is that
  bookmakers already take it into account.
- **Goals** end up with no weight of their own. Scores still set the points table, and they are
  used for a game whose odds and xG have not arrived yet.
- **Rest.** Giving the better-rested club a small boost made the score worse in both sets
  (-0.0003 and -0.0016).

## Chosen settings

| Setting | Was | Now | Why |
|---|---|---|---|
| Half-life of a game, days | 60 | 60 | 30 days to "never fades" all scored within 0.001 |
| Pull towards average, goals | 8 | 0.5 | Lower was better at every step; going below 0.5 gained less than 0.0005 |
| Weight on chance quality | 0.3 | 0.1 | See above |
| Weight on odds | 0.3 | 0.9 | See above |
| Unknown strength of each club | 0.12 | 0.06 | See below |
| Rest | 0 | 0 | See above |
| Injury cap | 0.08 | 0.04 | A judgement. Past injuries are not in the data, so it is untested |

Nine of 2,640 combinations were within 0.0005 of the best, and we took the one nearest the
starting values. We first tried pulls of 4 and up; the best was at the edge, so we added lower
ones. That was done on the first five seasons only.

**Unknown strength** was chosen on the relegation score in the first five seasons:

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

## This season's xG (weak evidence)

Old seasons have no xG, so the test above used shots on target instead. For real xG we have only
this season: fit on the first 100 games, scored on the next 67. At the chosen weight xG improved
the match score by 0.0026, give or take 0.0058. That could easily be luck.

## Limits

- Nine seasons is 27 relegations. Small differences here are not to be trusted.
- Some seasons are much harder than others. 2022-23 was poor for every method (0.131 for ours).
- Points deductions are not forecast. We gave Everton (8) and Nottingham Forest (4) theirs only
  when working out who really went down in 2023-24. All nine bottom threes were checked: none of
  those clubs played in the next season's league.
- Injuries were not in the past-season forecasts.
- Real kick-off dates of later games were used, including rearranged ones. With rest switched off
  that makes no difference to the forecast.
- Odds arrive a few days late. Until then a new game is judged on its score alone, which this
  test did not cover.
- The ratings assume clubs stay about as good as they are now. New managers and January signings
  are not foreseen.
