import { FACES, bars, digits, edges, face, icon, svg, title, underline } from "./doodle.js";

const STALE_HOURS = 36;
const HISTORY_DAYS = 14;
const CLUBS = 20;
const FIRST_IN_DROP = 18;
const GAME_HOURS = 3; // how long after kickoff a game still counts as next
const RESULTS = ["Win", "Draw", "Lose"];
const REASONS = { // `without` finishes "9% ...", the number if this reason were taken away
  form: { label: "Form", without: "if every game counted the same" },
  fixtures: { label: "Fixtures", without: "against average opponents" },
  injuries: { label: "Injuries", without: "with everyone fit" },
  rivals: { label: "Rivals", without: "if our rivals were average" },
};
const WORDS = ("no one two three four five six seven eight nine ten eleven twelve thirteen " +
  "fourteen fifteen sixteen seventeen eighteen nineteen").split(" ");

// Words

function ordinal(n) {
  const teen = n % 100 >= 11 && n % 100 <= 13;
  return n + ((!teen && { 1: "st", 2: "nd", 3: "rd" }[n % 10]) || "th");
}

/** `gap` counts from 18th place, or from 17th (so zero or less) for a club in the drop zone. */
export function placeLine({ position, gap, settled }) {
  if (settled) return "";
  const size = Math.abs(gap);
  const points = `${WORDS[size] ?? size} point${size === 1 ? "" : "s"}`;
  const inDrop = position >= FIRST_IN_DROP;
  const where = size === 0 ? `level on points with ${inDrop ? "safety" : "the drop zone"}`
    : inDrop ? `${points} from safety` : `${points} above the drop`;
  return `${ordinal(position)}, ${where}`;
}

/** What the number would be without this reason. Nothing, once the season is settled. */
export function effect({ id, delta, without }, { display, settled }) {
  if (settled) return "";
  if (!without || without === display || Math.abs(delta) < 0.5) return "barely matters";
  return `${without} ${REASONS[id].without}`;
}

export function gameLine({ club, home, kickoff }) {
  const day = ukDate(kickoff, { weekday: "long", day: "numeric", month: "long" });
  return `${club} ${home ? "at home" : "away"}, ${day}`;
}

/** Until the game is over, when these odds are out of date. */
export function isComing(next, now) {
  return Boolean(next) && now - new Date(next.kickoff) < GAME_HOURS * 3600e3;
}

export function gamesLeft(upcoming, now) {
  return upcoming.games.filter((game) => isComing(game, now));
}

/** The points are for the saved games, so go unsaid once any of those has been played. */
export function pointsLine(upcoming, now) {
  const points = Math.round(upcoming.points);
  const about = gamesLeft(upcoming, now).length === upcoming.games.length
    ? `About ${points} point${points === 1 ? "" : "s"} from these, on average. ` : "";
  return `${about}League games only.`;
}

export function finishLine({ middle, low, high }) {
  const range = low === high ? ""
    : ` Most likely somewhere from ${ordinal(low)} to ${ordinal(high)}.`;
  return `About ${ordinal(middle)}.${range}`;
}

/** Nothing once the season is settled, when the odds are 0% or 100%, or if no bars are red. */
export function redLine({ display }, places) {
  const red = places.slice(FIRST_IN_DROP - 1).some((share) => share > 0);
  return red && !["0%", "100%"].includes(display) ? `The red bits are the ${display}.` : "";
}

export function othersTitle({ pct }) {
  return `Who's going down ${pct > 50 ? "with us" : "instead"}?`;
}

export function penaltyLine({ club, points, display }) {
  return `If ${club} were docked ${points} points, we'd be at ${display}. No penalty has been decided.`;
}

export function gapLine(number, mood) {
  return [number && `${number.display} doomed.`, mood && `Feels like ${mood.gloom}%.`]
    .filter(Boolean).join(" ");
}

function ukDate(when, format) {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/London", ...format })
    .format(new Date(when)).replace(",", "");
}

const longDate = (when) =>
  ukDate(when, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

export function updatedLine(number, mood) {
  const times = [number, mood].filter((part) => part?.as_of).map((part) => new Date(part.as_of));
  return times.length ? `Updated ${longDate(Math.min(...times))}.` : "";
}

/** Says which parts are old, unless the season is over and nothing will change again. */
export function staleNotes(number, mood, now) {
  if (number?.final) return [];
  return Object.entries({ number, mood })
    .filter(([, part]) => part?.as_of && now - new Date(part.as_of) > STALE_HOURS * 3600e3)
    .map(([name, part]) => `The ${name} is from ${longDate(part.as_of)}.`);
}

/** The address if it is safe to link to, otherwise null. */
export function webAddress(url) {
  try {
    return ["http:", "https:"].includes(new URL(url).protocol) ? url : null;
  } catch {
    return null;
  }
}

// Data

const noon = (date) => new Date(`${date}T12:00:00Z`);

/** The saved days, or none if anything about them is wrong. */
export function readHistory(saved) {
  const valid = Array.isArray(saved) &&
    saved.every((day) => Number.isFinite(day?.pct) && !Number.isNaN(noon(day.date).getTime()));
  return valid ? saved : [];
}

const isGame = (game) => typeof game?.club === "string" && typeof game.home === "boolean" &&
  typeof game.kickoff === "string" && !Number.isNaN(Date.parse(game.kickoff)) &&
  [game.win, game.draw, game.lose].every(Number.isFinite);

/** The next games, or null if any are missing or anything about them is wrong. */
export function readUpcoming(saved) {
  const valid = Array.isArray(saved?.games) && saved.games.every(isGame) &&
    Number.isFinite(saved.points);
  return valid ? saved : null;
}

const isPlace = (n) => Number.isInteger(n) && n >= 1 && n <= CLUBS;

/** Where we might finish, or null if it is missing or anything about it is wrong. */
export function readFinish(saved) {
  const valid = Array.isArray(saved?.places) && saved.places.length === CLUBS &&
    saved.places.every((share) => Number.isFinite(share) && share >= 0) &&
    [saved.middle, saved.low, saved.high].every(isPlace);
  return valid ? saved : null;
}

const isLocal = (hostname) => ["localhost", "127.0.0.1", "[::1]"].includes(hostname);

export function wantsSample({ hostname, search }) {
  return isLocal(hostname) && new URLSearchParams(search).get("sample") === "1";
}

// Same rule as display() in build.py, for days saved before it kept its answer
function percent(pct) {
  if (pct < 1) return "<1%";
  return pct > 99 ? ">99%" : `${Math.round(pct)}%`;
}

// Drawing. Data only ever goes in as text, never as HTML.

const $ = (id) => document.getElementById(id);

function make(tag, className, ...content) {
  const made = document.createElement(tag);
  if (className) made.className = className;
  made.append(...content);
  return made;
}

const drawFace = (name, frames) => svg(face(name, frames), "0 -18 200 208",
  name ? `${FACES[name].label} face` : "Face with a question mark");

function drawNumber(display) {
  const { shapes, width } = digits(display);
  const spoken = display.replace("<", "less than ").replace(">", "more than ");
  return svg(shapes, `0 0 ${width} 112`, spoken);
}

function reasonItem(reason, number) {
  const heading = [REASONS[reason.id].label, effect(reason, number)].filter(Boolean).join(": ");
  return make("li", "", svg(icon(reason.id), "0 0 50 50"),
    make("div", "", make("p", "lead", heading), make("p", "small", reason.text)));
}

function linkItem({ title: words, url, source }) {
  const address = webAddress(url);
  const story = make(address ? "a" : "span", "", words);
  if (address) {
    story.href = address;
    story.rel = "noopener noreferrer";
  }
  return make("li", "", story, " ", make("span", "small", `(${source})`));
}

/** Says what the odds are of, as the table below has the same headings for something else. */
function resultsLine({ win, draw, lose }) {
  const odds = (words) => make("strong", "", words);
  return ["Win, and our chance of going down is ", odds(win), ". Draw, ", odds(draw),
    ". Lose, ", odds(lose), "."];
}

function heading(words, scope) {
  const cell = make("th", "", words);
  cell.setAttribute("scope", scope);
  return cell;
}

const dropRow = ({ club, points, display, us }) =>
  make("tr", us ? "us" : "", heading(club, "row"), make("td", "", points), make("td", "", display));

function dropTable(rows) {
  const top = ["Club", "Points", "Going down"].map((words) => heading(words, "col"));
  return [make("thead", "", make("tr", "", ...top)), make("tbody", "", ...rows.map(dropRow))];
}

function gameRow({ club, home, kickoff, win, draw, lose }) {
  const name = heading("", "row");
  name.append(make("span", "", `${club} (${home ? "H" : "A"})`), " ",
    make("span", "when", ukDate(kickoff, { day: "numeric", month: "short" })));
  return make("tr", "", name, ...[win, draw, lose].map((share) => make("td", "", `${share}%`)));
}

function gamesTable(games) {
  const top = RESULTS.map((words) => heading(words, "col"));
  return [make("thead", "", make("tr", "", make("td", ""), ...top)),
    make("tbody", "", ...games.map(gameRow))];
}

function dayItem({ date, pct, display, face: name }, number) {
  const isShownAbove = number && ukDate(number.as_of, { dateStyle: "short" }) ===
    ukDate(noon(date), { dateStyle: "short" });
  const isKnown = Object.hasOwn(FACES, name);
  return make("li", "", make("span", "", ukDate(noon(date), { day: "numeric", month: "short" })),
    drawFace(isKnown ? name : null),
    make("span", "", isShownAbove ? number.display : display ?? percent(pct)),
    ...(isKnown ? [make("span", "small", FACES[name].label)] : []));
}

export function render(latest, history, { now, sample = false }) {
  const { number } = latest;
  const mood = Object.hasOwn(FACES, latest.mood?.face) ? latest.mood : null;

  $("number").replaceChildren(...(number ? [drawNumber(number.display)] : []));
  $("verdict").textContent = number ? number.verdict : "No number yet.";
  $("place").textContent = number ? placeLine(number) : "";
  $("face").replaceChildren(drawFace(mood ? mood.face : null, 3));
  $("mood").textContent = `Mood: ${mood ? FACES[mood.face].label : "no idea"}`;
  $("gap").textContent = gapLine(number, mood);
  $("gap").hidden = !number && !mood;
  $("hero").hidden = false;

  const next = isComing(number?.next, now) ? number.next : null;
  $("next-game").textContent = next ? gameLine(next) : "";
  $("results").replaceChildren(...(next ? resultsLine(next) : []));
  $("next-one").hidden = !next;
  const upcoming = readUpcoming(number?.upcoming);
  const left = upcoming ? gamesLeft(upcoming, now) : [];
  const listed = left.length > 1;
  $("upcoming-title").textContent = listed ? `The next ${WORDS[left.length] ?? left.length}` : "";
  $("games").replaceChildren(...(listed ? gamesTable(left) : []));
  $("points").textContent = listed ? pointsLine(upcoming, now) : "";
  $("upcoming").hidden = !listed;
  $("next").hidden = !next && !listed;

  const finish = readFinish(number?.finish);
  const line = finish ? finishLine(finish) : "";
  const red = finish ? redLine(number, finish.places) : "";
  $("bars").replaceChildren(...(finish ? [svg(bars(finish.places), "0 0 640 200", line)] : []));
  $("finish-line").textContent = line;
  $("finish-red").textContent = red;
  $("finish-red").hidden = !red;
  $("finish").hidden = !finish;

  const rows = number?.drop ?? [];
  $("others-title").textContent = number ? othersTitle(number) : "";
  $("drop").replaceChildren(...(rows.length ? dropTable(rows) : []));
  const penalty = number?.settled ? null : number?.penalty;
  $("what-if").textContent = penalty ? penaltyLine(penalty) : "";
  $("what-if").hidden = !penalty;
  $("others").hidden = !rows.length;

  $("reasons").replaceChildren(...(number?.reasons ?? [])
    .filter(({ id }) => Object.hasOwn(REASONS, id))
    .map((reason) => reasonItem(reason, number)));
  $("why-number").hidden = !number;
  $("mood-reason").textContent = mood?.reason ?? "";
  $("links").replaceChildren(...(mood?.links ?? []).map(linkItem));
  $("why-face").hidden = !mood;
  $("why").hidden = !number && !mood;
  $("days").replaceChildren(
    ...history.slice(-HISTORY_DAYS).map((day) => dayItem(day, number)));
  $("history").hidden = history.length < 2;

  const notes = [...(sample ? ["(sample mood)"] : []), ...staleNotes(number, mood, now)];
  $("notes").replaceChildren(...notes.map((words) => make("p", "", words)));
  $("updated").textContent = updatedLine(number, mood);
}

export function showFailure() {
  const parts = ["hero", "next", "finish", "why", "others", "history"];
  for (const id of parts) $(id).hidden = true;
  $("notes").replaceChildren(
    make("p", "", "Sorry, we couldn't load today's number. Please try again later."));
}

function drawTitle() {
  const words = $("title-text");
  words.className = "unseen";
  $("title").append(...title(words.textContent.toUpperCase())
    .map(({ shapes, width }) => svg(shapes, `0 0 ${width} 120`)));
  $("under").replaceChildren(svg(underline(), "0 0 520 22"));
}

function drawEdges() {
  document.querySelectorAll(".box").forEach((box, n) => {
    box.querySelector(".edge")?.remove();
    if (box.hidden) return;
    const edge = svg(edges(box.clientWidth, box.clientHeight, n));
    edge.setAttribute("class", "edge");
    box.prepend(edge);
  });
}

// Start

async function load(path) {
  const response = await fetch(path, { cache: "no-cache" });
  if (!response.ok) throw new Error(`${path}: ${response.status}`);
  return response.json();
}

/** Only on this computer, with the whole repo being served. It has no date, so is never old. */
async function addSampleMood(latest) {
  return { ...latest, mood: (await load("../docs/samples/latest.json")).mood };
}

async function start() {
  drawTitle();
  try {
    const sample = wantsSample(location);
    const [latest, history] = await Promise.all([
      load("data/latest.json"), load("data/history.json").then(readHistory).catch(() => [])]);
    render(sample ? await addSampleMood(latest) : latest, history, { now: new Date(), sample });
  } catch (error) {
    console.error(error);
    showFailure();
  }
  drawEdges();
  addEventListener("resize", drawEdges);
  document.fonts?.addEventListener("loadingdone", drawEdges); // the text changes size
}

if (typeof document !== "undefined") start();
