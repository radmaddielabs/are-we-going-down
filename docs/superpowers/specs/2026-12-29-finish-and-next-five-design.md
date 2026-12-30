# Finish chart and next five games: short design

Status: draft, waiting for approval. Nothing is built. Numbers below are from a trial run on 29 December 2026.

## Intent
Visitors have responded well, and two additions follow naturally: where we'll finish, and how the next few games look. Both must support "are we going down?", not turn the page into a stats site.

**Not doing:** a predicted table, predicted scores, xG per game, cup games, other clubs' finishes.
**Failure would be:** a guess that looks like a promise, or the joke at the top getting buried.

## What people see

Page order: number and face, What's next?, **Where will we finish?**, Why the number?, then the rest as now.

### What's next? (changed)

```
What's next?
Leeds away, Friday 1 January

Our chance of going down if we:
   Win        Draw       Lose
   3%         6%         9%

The next five
                       Win   Draw   Lose
Leeds (A)    1 Jan     27%   26%    47%
Villa (H)    5 Jan     41%   25%    34%
Coventry (A) 16 Jan    45%   25%    30%
Brentford (H) 24 Jan   38%   25%    37%
Liverpool (A) 30 Jan   19%   21%    60%
About 6 points from these, on average. League games only.
```

- The two blocks both say win, draw and lose but mean different things: 3% is our chance of going down if we beat Leeds, 27% is our chance of beating them. So the first block's explanation moves from below its numbers to above them.
- No game gets a predicted winner. Most are close to coin flips.
- Each row adds up to 100% after rounding.
- Points are the average: three times the win chance plus the draw chance, added up and rounded.
- With fewer than five dated games left, show those and change the heading to match ("The next three"). With one left, or once we are mathematically safe or down, hide the list.
- A game drops off three hours after kickoff, as the next game does now. The points line hides until the next update, because it would no longer match the rows.

### Where will we finish? (new)

```
Where will we finish?
                                 _  #
                              _  #  #  #
                           _  #  #  #  #  #
                        _  #  #  #  #  #  #  #
         .  .  _  _  #  #  #  #  #  #  #  #  #  R  r  .
1st                          10th                   20th

About 14th. Most likely somewhere from 10th to 17th.
The red bits are the 7%.
```

- One crayon bar per place, 1st to 20th. The bottom three are red, the rest biro blue. No percentages on the bars.
- "About" is the middle simulated finish. The range leaves out the lowest and highest tenth of seasons. It holds at least 80% of them; in the trial it held 86%, because places are whole numbers.
- If both ends of the range are the same place, say only "About 14th."
- The red bars come from the same simulated seasons as the headline number, so they always agree. The last line repeats the headline as displayed, and hides if it is 0% or 100%, or if there are no red bars.
- Screen readers get the caption as the picture's description.
- Hidden once the season is over.

## Approaches
1. **Keep more from the main simulation (picked).** It already works out every finish and every score, then keeps only the bottom three. Everything on the page then comes from one set of seasons and cannot disagree. No new data, no extra Claude calls.
2. **A separate formula for each game.** Slightly smoother percentages, but a second method that could drift from the first.
3. **Simulate in the visitor's browser.** Only worth it for "what if" buttons, which we ruled out.

## How it fits
- `simulate.py`: the main run also returns Everton's share of finishes in each place, and win/draw/lose shares for chosen games. The random draws stay the same, so today's number must not change.
- `build.py`: `latest.json` gains `finish` (20 shares, middle, low, high) and `upcoming` (club, home or away, kickoff, three percentages, average points). Existing fields stay as they are.
- `app.js`, `doodle.js`, `index.html`, `style.css`: the new section, chart and list. If the new fields are missing or malformed, those parts hide and the rest of the page works.
- `history.json` is unchanged.

## Check before publishing
We have tested relegation odds and match results on past seasons, but not finishing places. Extend `scripts/backtest.py` to use the same nine seasons and three stopping points:

- **Range:** how often did clubs really finish inside it, against how often the simulation said they would?
- **Middle:** is it closer to the real finish than "everyone stays where they are now"?
- Compare with final tables before points deductions, since the forecast does not foresee those.

**Pass:** in the last four seasons the range is right within 10 percentage points of what was promised, and the middle beats staying put. If not, stop and show the owner before publishing the chart. Do not adjust the settings to pass. Add the result to `docs/backtest.md` either way.

The next-five list does not depend on this check. Its match forecasts were tested on past seasons, though on this season's 67-game sample they barely beat a blind guess.

## Tests
- Finish shares add up to 1, and the bottom three match the relegation odds.
- The headline number is identical before and after the change, with the same inputs and seed.
- Win/draw/lose are from Everton's side both home and away, and rows add up to 100.
- Changing the mood changes none of the new values.
- Page: fewer than five games, a game just played, settled, season over, and old data without the new fields.
- Look at it at phone and desktop widths, including the longest club names.

## Order
1. Finish shares and the past-season check.
2. Finish chart.
3. Next five games.

## Left to the builder
Bar wobble and spacing, exact small-print wording, and how dates wrap on phones.
