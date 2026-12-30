# Are we going down?

A just-for-fun page showing Everton's chance of relegation next to the mood around the club. The
number comes from results, match odds and 20,000 simulated seasons. The face comes from Claude
reading news and fan sites. The gap between them is the joke.

**The mood never affects the number.** They are worked out separately, and a test checks it.

## Run it locally

Needs Python 3.12 or later.

```sh
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"

.venv/bin/python -m doom.build number   # no key needed
.venv/bin/python -m doom.build mood     # needs ANTHROPIC_API_KEY; makes one paid Claude call
.venv/bin/pytest                        # no network, no key
node --test tests/*.test.mjs            # the page; needs Node 22 or later, no packages
```

Both updates write to `site/data`. If one fails, its old values and date stay and the command exits
non-zero. The number fails on purpose if a finished game more than 10 days old has no match odds.
`.github/workflows/update.yml` runs both every morning and late evening, UK time.

To see the page, run this and open http://localhost:8000:

```sh
python3 -m http.server -d site
```

To try it with a made-up mood, serve the whole repo with `python3 -m http.server -b 127.0.0.1`
instead and open http://localhost:8000/site/?sample=1. This only works on your own computer.

The number update also works out our chance of going down after each result of the next game (the same
simulated seasons, with that one game set to 1-0, 1-1 or 0-1) and the odds for the other clubs near the
bottom.
From the same seasons it saves where we are likely to finish, and our chances of winning, drawing and
losing each of the next five games.

How well the number did on past seasons: [docs/backtest.md](docs/backtest.md).

## Publish it for the first time

1. Push to a public GitHub repo and make the branch you want to publish the default one. GitHub only
   runs schedules from the default branch.
2. In Settings > Pages, set the source to "GitHub Actions".
3. In Settings > Secrets and variables > Actions, add a repository secret called
   `ANTHROPIC_API_KEY`. Without it the page still works, but the mood stops updating.
4. In the Actions tab, choose "Daily update" and "Run workflow". It publishes the page when it ends.

After that it looks after itself. Edits to the page go live at the next run, not when you push them,
so run the workflow by hand if you can't wait.

## The share picture

`site/share.png` is what chat apps show with a link. It has no number on it because they keep old
copies. To redraw it, change `docs/share-card.html`, serve the whole repo as above, and run this with
Chrome (or any browser that can save a 1200 by 630 screenshot):

```sh
chrome --headless=new --window-size=1200,630 --hide-scrollbars \
  --screenshot=site/share.png http://localhost:8000/docs/share-card.html
```

The page's address is written out in `site/index.html`, for that picture. Change it there if the site
ever moves.

## Points deductions

The results feed doesn't show them. Add the club and the points to take off to
`config/deductions.json`, using the feed's club names:

```json
{"Everton": 8}
```

The page also says what our number would be if a club were docked points, from
`config/what_if.json`. This never changes the number itself. It goes by itself once the club is in
`config/deductions.json`. To drop it sooner, or if a penalty is ruled out, make the file `{}`.

## A new season

The files freeze once the final game is in. Wait until the new fixtures are out and
football-data.co.uk has a results file for the new season, usually after the first games. Until then
the number can't update. Then:

1. Delete `site/data/latest.json` and `site/data/history.json`.
2. Set `config/deductions.json` back to `{}`, or to any deductions that carry over.
3. Run both updates. If the number fails with "unknown club names", a promoted club is spelled
   differently in the two sources: add it to `NAMES` in `src/doom/data.py`.
4. Turn the schedule back on: in the Actions tab, choose "Daily update" and "Enable workflow". GitHub
   switches schedules off in public repos after 60 days without activity.

Take the early numbers lightly. They start close to 15% for every club, and we have not tested them
before round 12.

Made by a fan, just for fun. Not connected to Everton Football Club.
