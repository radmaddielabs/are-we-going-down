import { FACES, digits, edges, face, icon, svg, title, underline } from "./doodle.js";

const STALE_HOURS = 36;
const HISTORY_DAYS = 14;
const FIRST_IN_DROP = 18;
const REASONS = { form: "Form", fixtures: "Fixtures", injuries: "Injuries", rivals: "Rivals" };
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

export function movement(delta) {
  const size = Math.abs(delta);
  if (size < 0.5) return "barely matters";
  return `${Math.round(size)}% ${delta < 0 ? "less" : "more"} doomed`;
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

const isLocal = (hostname) => ["localhost", "127.0.0.1", "[::1]"].includes(hostname);

export function wantsSample({ hostname, search }) {
  return isLocal(hostname) && new URLSearchParams(search).get("sample") === "1";
}

// Same rule as display() in build.py, which does not save its answer for past days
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

function reasonItem({ id, delta, text }) {
  return make("li", "", svg(icon(id), "0 0 50 50"),
    make("div", "", make("p", "", `${REASONS[id]}: ${movement(delta)}`), make("p", "small", text)));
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

function dayItem({ date, pct, face: name }, number) {
  const isShownAbove = number && ukDate(number.as_of, { dateStyle: "short" }) ===
    ukDate(noon(date), { dateStyle: "short" });
  return make("li", "", make("span", "", ukDate(noon(date), { day: "numeric", month: "short" })),
    drawFace(name in FACES ? name : null),
    make("span", "", isShownAbove ? number.display : percent(pct)));
}

export function render(latest, history, { now, sample = false }) {
  const { number } = latest;
  const mood = latest.mood?.face in FACES ? latest.mood : null;

  $("number").replaceChildren(...(number ? [drawNumber(number.display)] : []));
  $("verdict").textContent = number ? number.verdict : "No number yet.";
  $("place").textContent = number ? placeLine(number) : "";
  $("face").replaceChildren(drawFace(mood ? mood.face : null, 3));
  $("mood").textContent = `Mood: ${mood ? FACES[mood.face].label : "no idea"}`;
  $("gap").textContent = gapLine(number, mood);
  $("hero").hidden = false;

  $("reasons").replaceChildren(...(number?.reasons ?? []).map(reasonItem));
  $("why-number").hidden = !number;
  $("mood-reason").textContent = mood?.reason ?? "";
  $("links").replaceChildren(...(mood?.links ?? []).map(linkItem));
  $("why-face").hidden = !mood;
  $("days").replaceChildren(
    ...history.slice(-HISTORY_DAYS).map((day) => dayItem(day, number)));
  $("history").hidden = history.length < 2;

  const notes = [...(sample ? ["(sample mood)"] : []), ...staleNotes(number, mood, now)];
  $("notes").replaceChildren(...notes.map((words) => make("p", "", words)));
  $("updated").textContent = updatedLine(number, mood);
}

export function showFailure() {
  for (const id of ["hero", "why-number", "why-face", "history"]) $(id).hidden = true;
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
}

if (typeof document !== "undefined") start();
