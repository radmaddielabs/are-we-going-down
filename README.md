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
non-zero. `.github/workflows/update.yml` runs both twice a day.

To see the page, run this and open http://localhost:8000:

```sh
python3 -m http.server -d site
```

To try it with a made-up mood, serve the whole repo with `python3 -m http.server -b 127.0.0.1`
instead and open http://localhost:8000/site/?sample=1. This only works on your own computer.

How well the number did on past seasons: [docs/backtest.md](docs/backtest.md).

## Points deductions

The results feed doesn't show them. Add the club and the points to take off to
`config/deductions.json`, using the feed's club names:

```json
{"Everton": 8}
```

## A new season

The files freeze once the final game is in. When the new fixtures are out:

1. Delete `site/data/latest.json` and `site/data/history.json`.
2. Set `config/deductions.json` back to `{}`, or to any deductions that carry over.
3. Run both updates. If the number fails with "unknown club names", a promoted club is spelled
   differently in the two sources: add it to `NAMES` in `src/doom/data.py`.

Made by a fan, just for fun. Not connected to Everton Football Club.
