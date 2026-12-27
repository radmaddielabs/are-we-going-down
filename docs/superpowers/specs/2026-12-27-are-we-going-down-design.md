# Are we going down? Short design

Status: approved 2026-12-27, with three added factors (chance quality, match odds, uncertainty). Sketch: `docs/mockup.html` (sample numbers).

## Intent
A cartoony, just-for-fun page answering one question: what are Everton's chances of relegation right now, and why? Stats set the number, mood sets the face, and the gap between them is the joke.

**Not doing:** live in-match odds, "what if" buttons, accounts, other clubs.
**Failure would be:** mood leaking into the number, or old data passed off as today's.

## Approaches
1. **Daily robot and static page (picked):** least upkeep, and history comes free. Only as fresh as the last run.
2. **Live Cloudflare service:** could move mid-match, but more to build and look after.
3. **Simulation in the visitor's browser:** allows "what if", but mood still needs a scheduled job.

## The page
- Look: a scruffy hand-drawn doodle. Paper scraps on an Everton blue background, white chalk title, blue biro on the paper, wobbly lines, crayon scribble colouring. Title and big number drawn stroke by stroke; the rest in a scruffy handwriting font bundled with the site, so it looks the same everywhere. Never Comic Sans or anything like it. The big face jiggles slightly, and stays still for people who turn animation off.
- One big percentage, one big face, and the line "13% doomed. Feels like 82%."
- Why the number: form, fixtures, injuries, rivals. Each shows how far it moves the odds.
- Why the face: one or two sentences in our own words, with links to the stories.
- A strip of recent days' numbers and faces once there is history.
- An "updated" date, and a footer: "Made by a fan, just for fun. Not connected to Everton Football Club." The name Everton appears under the title. No club crest, official photos, ads or merchandise.

## The number
- Source: the free, unofficial Fantasy Premier League feed (fixtures, scores, availability).
- Second source: football-data.co.uk (past seasons, match odds, shots, and xG for this season only).
- Estimate each club's attack and defence from a blend of three signals per game: goals, chance quality (xG), and bookmakers' match odds. Recent games count more, and small samples are pulled towards average. A game missing a signal uses the ones it has.
- Honest uncertainty: each simulated season varies every club's strength a little, because we don't know it exactly.
- Smaller factors (rest days between games) go in only if they improve predictions on past seasons. Suspensions count like injuries where the feed shows them.
- A change of manager is never scored. No head-to-head, referee, weather or motivation factors.
- Play out every remaining league game 20,000 times; count how often Everton finish in the bottom three.
- Injuries: missing players weaken a club according to their share of minutes, with a small cap, until their expected return. Same rule for all 20 clubs.
- Reasons: rerun with one factor neutralised (all games weighted equally, average opponents, nobody injured) and report the difference.
- Points deductions go in a small hand-edited file, because the feed's match results won't show them.
- Show "<1%" or ">99%" unless it is mathematically settled.
- Before launch, test the settings against past seasons, so weights are chosen by evidence and not by feel. Choose on 2017-18 to 2021-22 and confirm on 2022-23 to 2025-26. Past seasons have no xG, so shots on target stand in for it; xG itself is checked only on this season, which is weaker evidence. Injuries cannot be tested, so their effect is capped and labelled an estimate. If a test gives an approved factor no weight, tell the owner; do not drop it silently.

## The face
- Source: headlines and summaries from BBC, Guardian, GrandOldTeam and Royal Blue Mersey feeds. No Reddit or Liverpool Echo.
- Claude returns a gloom score from 0 to 100 and a short reason. Feed text is treated as material to read, never as instructions.
- Six faces: Buzzing, Cheerful, Twitchy, Worried, Miserable, Full meltdown.
- The mood score is never an input to the simulation.

## The robot
- Public repo `are-we-going-down` under radmaddielabs. Python script, scheduled GitHub job, GitHub Pages.
- Runs every morning and late evening, UK time. Saves each result to a history file in the repo.
- The Claude key is stored as a GitHub secret and never reaches the page.
- If football data fails, keep the last number; if news fails, keep the last face. Either way, show the real date of what is on screen.
- Stops after the final game and shows the verdict.

## Checks
- Tests for the table, tie-breaking, simulation, and the rule that mood cannot change the number.
- First build step: confirm GitHub's servers can reach every feed. So far they have only been tested from this Mac.

## Left to the builder
Exact weights and injury cap (set by the past-season test), wording variations, animation, Claude model choice.
