import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import { FACES, bars, digits, face, title } from "../site/doodle.js";
import {
  effect, finishLine, gameLine, gamesLeft, gapLine, isComing, othersTitle, placeLine, pointsLine,
  readFinish, readHistory, readUpcoming, redLine, render, showFailure, staleNotes, updatedLine, wantsSample, webAddress,
} from "../site/app.js";

const page = readFileSync(new URL("../site/index.html", import.meta.url), "utf8");
const NOW = new Date("2026-12-27T18:00:00Z");
const NUMBER = {
  as_of: "2026-12-27T16:00:00+00:00", pct: 8.53, display: "9%", verdict: "Probably not.",
  position: 14, points: 18, gap: 5, settled: null, final: false,
  reasons: [
    { id: "form", delta: -0.4, without: "9%", text: "Seven league games without a win." },
    { id: "rivals", delta: -12.6, without: "21%", text: "The lowest rated near us: Hull." },
  ],
};
const NEXT = {
  club: "Man City", home: true, kickoff: "2026-12-29T20:00:00+00:00",
  win: "6%", draw: "8%", lose: "10%",
};
const game = (club, home, day, win, draw, lose) =>
  ({ club, home, kickoff: `2027-01-${day}T20:00:00+00:00`, win, draw, lose });
const UPCOMING = {
  games: [game("Leeds", false, "01", 27, 26, 47), game("Villa", true, "05", 41, 25, 34),
    game("Coventry", false, "16", 45, 25, 30), game("Brentford", true, "24", 38, 25, 37),
    game("Liverpool", false, "30", 19, 21, 60)],
  points: 6.32,
};
const FINISH = {
  places: [0, 0, 0.0001, 0.0007, 0.0015, 0.005, 0.0111, 0.0191, 0.0347, 0.0522, 0.0819, 0.1216,
    0.1495, 0.1542, 0.1277, 0.1046, 0.0698, 0.0396, 0.0199, 0.0069],
  middle: 14, low: 10, high: 17,
};
const DROP = [
  { club: "Hull", points: 9, display: "81%", us: false },
  { club: "Everton", points: 18, display: "9%", us: true },
];
const MOOD = {
  as_of: "2026-12-27T16:02:00+00:00", gloom: 84, face: "miserable", reason: "Boos at full time.",
  links: [{ title: "A story", url: "https://example.com/a", source: "BBC Sport" }],
};
const DAYS = [
  { date: "2026-12-26", pct: 0.4, gloom: null, face: null },
  { date: "2026-12-27", pct: 8.53, gloom: 84, face: "miserable" },
];

// Just enough of a DOM for render(). Text is kept as text, and anything that would parse
// a string as HTML throws, so using it for data (or for anything else) fails the tests.
class Element {
  constructor(tag) {
    Object.assign(this, { tag, attributes: {}, children: [], hidden: false });
  }
  setAttribute(name, value) { this.attributes[name] = String(value); }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  set textContent(text) { this.children = [String(text)]; }
  get textContent() { return this.children.map((c) => c.textContent ?? c).join(""); }
  set href(url) { this.attributes.href = url; }
  set rel(value) { this.attributes.rel = value; }
  set className(value) { this.attributes.class = value; }
  set innerHTML(_) { throw new Error("innerHTML used"); }
  set outerHTML(_) { throw new Error("outerHTML used"); }
  insertAdjacentHTML() { throw new Error("insertAdjacentHTML used"); }
  all(tag) {
    return this.children.filter((c) => c instanceof Element)
      .flatMap((c) => [...(c.tag === tag ? [c] : []), ...c.all(tag)]);
  }
}

/** Render onto a fake page that has the ids of the real one. */
function show(latest, history = [], options = {}) {
  const ids = Object.fromEntries(
    [...page.matchAll(/<(\w+)[^>]*? id="([\w-]+)"/g)].map(([, tag, id]) => [id, new Element(tag)]));
  globalThis.document = {
    createElement: (tag) => new Element(tag),
    createElementNS: (_, tag) => new Element(tag),
    getElementById: (id) => ids[id] ?? null,
  };
  render(latest, history, { now: NOW, ...options });
  return ids;
}

test("the page shows the number, the mood and why", () => {
  const ids = show({ number: NUMBER, mood: MOOD }, DAYS);
  assert.equal(ids.number.all("svg")[0].attributes["aria-label"], "9%");
  assert.equal(ids.verdict.textContent, "Probably not.");
  assert.equal(ids.place.textContent, "14th, five points above the drop");
  assert.equal(ids.mood.textContent, "Mood: Miserable");
  assert.equal(ids.gap.textContent, "9% doomed. Feels like 84%.");
  assert.match(ids.reasons.textContent, /Form: barely matters.*Rivals: 21% if our rivals were average/);
  assert.equal(ids["mood-reason"].textContent, "Boos at full time.");
  assert.deepEqual(ids.links.all("a")[0].attributes,
    { href: "https://example.com/a", rel: "noopener noreferrer" });
  assert.match(ids.links.textContent, /A story.*BBC Sport/);
  assert.equal(ids.updated.textContent, "Updated Sunday 27 December 2026.");
  assert.equal(ids.notes.textContent, "");
  for (const id of ["hero", "why-number", "why-face", "history"]) assert.equal(ids[id].hidden, false);
});

test("faceless mood hides feels-like", () => {
  for (const mood of [null, undefined, { ...MOOD, face: "smug" }, { ...MOOD, face: "toString" }]) {
    const ids = show({ number: NUMBER, mood });
    assert.equal(ids.gap.textContent, "9% doomed.");
    assert.equal(ids.face.all("svg")[0].attributes["aria-label"], "Face with a question mark");
    assert.equal(ids["why-face"].hidden, true);
  }
});

test("a mood without a number still shows", () => {
  const ids = show({ number: null, mood: MOOD });
  assert.equal(ids.verdict.textContent, "No number yet.");
  assert.equal(ids.gap.textContent, "Feels like 84%.");
  assert.equal(ids["why-number"].hidden, true);
});

test("stale number shows its date", () => {
  const at = (hours) => new Date(NOW - hours * 3600e3).toISOString();
  const old = { ...NUMBER, as_of: at(36.1) };
  const ids = show({ number: old, mood: MOOD });
  assert.equal(ids.notes.textContent, "The number is from Saturday 26 December 2026.");
  assert.deepEqual(staleNotes({ ...NUMBER, as_of: at(35.9) }, MOOD, NOW), []);
  assert.deepEqual(staleNotes(NUMBER, { ...MOOD, as_of: at(72) }, NOW),
    ["The mood is from Thursday 24 December 2026."]);
  assert.equal(staleNotes(old, { ...MOOD, as_of: at(72) }, NOW).length, 2);
  assert.deepEqual(staleNotes({ ...old, final: true }, { ...MOOD, as_of: at(72) }, NOW), []);
});

test("html in reason is inert", () => {
  const bad = '<img src=x onerror="alert(1)"><b>hi</b>';
  const ids = show({
    number: { ...NUMBER, verdict: bad, reasons: [{ id: "form", delta: 1, text: bad }] },
    mood: { ...MOOD, reason: bad, links: [
      { title: bad, url: "https://example.com/", source: bad },
      { title: "script", url: "javascript:alert(1)", source: "x" }] },
  });
  assert.equal(ids["mood-reason"].textContent, bad);
  assert.ok(ids.reasons.textContent.includes(bad));
  assert.ok(ids.links.textContent.includes(bad));
  assert.equal(ids.links.all("a").length, 1);
  for (const element of Object.values(ids)) {
    assert.deepEqual([...element.all("img"), ...element.all("b")], []);
  }
});

test("only web addresses become links", () => {
  assert.equal(webAddress("http://example.com/a?b=1"), "http://example.com/a?b=1");
  for (const bad of ["javascript:alert(1)", "data:text/html,x", "/a", "", null]) {
    assert.equal(webAddress(bad), null);
  }
});

test("every display string draws", () => {
  const all = ["0%", "<1%", ">99%", "100%", ...Array.from({ length: 99 }, (_, i) => `${i + 1}%`)];
  for (const text of all) {
    const { shapes, width } = digits(text);
    // Every character leaves ink in its own stretch of the picture
    const starts = new Set(shapes.map(([, { d }]) => d.match(/^M([-\d.]+)/)[1]));
    assert.ok(starts.size >= text.length && width > 60 * text.length, text);
    assert.ok(!shapes.some(([, { d }]) => d.includes("NaN")), text);
  }
  for (const c of new Set(all.join(""))) assert.ok(digits(c).shapes.length > 0, c);
  assert.throws(() => digits("x%"));
});

test("small numbers are spoken in words", () => {
  const label = (display) => show({ number: { ...NUMBER, display }, mood: MOOD })
    .number.all("svg")[0].attributes["aria-label"];
  assert.equal(label("<1%"), "less than 1%");
  assert.equal(label(">99%"), "more than 99%");
});

test("every face and the title draw", () => {
  const names = ["buzzing", "cheerful", "twitchy", "worried", "miserable", "meltdown"];
  assert.deepEqual(Object.keys(FACES), names);
  assert.equal(FACES.meltdown.label, "Full meltdown");
  for (const name of [...names, null]) assert.ok(face(name).length > 5);
  assert.equal(title("ARE WE GOING DOWN?").length, 4);
});

test("place line", () => {
  const place = (position, gap) => placeLine({ position, gap, settled: null });
  assert.equal(place(14, 5), "14th, five points above the drop");
  assert.equal(place(17, 1), "17th, one point above the drop");
  assert.equal(place(17, 0), "17th, level on points with the drop zone");
  assert.equal(place(18, 0), "18th, level on points with safety");
  assert.equal(place(18, -2), "18th, two points from safety");
  assert.equal(place(20, -1), "20th, one point from safety");
  assert.equal(place(1, 40), "1st, 40 points above the drop");
  assert.equal(place(2, 19), "2nd, nineteen points above the drop");
  assert.equal(place(3, 20), "3rd, 20 points above the drop");
  assert.equal(place(11, 3), "11th, three points above the drop");
  assert.equal(placeLine({ position: 14, gap: 30, settled: "safe" }), "");
});

test("a reason says what the number would be without it", () => {
  const said = (id, without, delta = -3) => effect({ id, delta, without }, { display: "8%", settled: null });
  assert.equal(said("form", "9%"), "9% if every game counted the same");
  assert.equal(said("fixtures", "<1%"), "<1% against average opponents");
  assert.equal(said("injuries", "10%"), "10% with everyone fit");
  assert.equal(said("rivals", "21%"), "21% if our rivals were average");
  assert.equal(said("form", "9%", 0.5), "9% if every game counted the same");
  assert.equal(said("form", "9%", -0.5), "9% if every game counted the same");
  for (const small of [-0.4, 0, 0.4]) assert.equal(said("form", "9%", small), "barely matters");
  assert.equal(said("form", "8%", -0.7), "barely matters"); // the same as the big number
  assert.equal(said("form", undefined), "barely matters"); // data saved before this was added
});

test("a settled season keeps the reasons but not the comparisons", () => {
  const { reasons } = show({ number: { ...NUMBER, settled: "safe", display: "0%" }, mood: MOOD });
  assert.deepEqual(reasons.children.map((li) => li.textContent),
    ["FormSeven league games without a win.", "RivalsThe lowest rated near us: Hull."]);
});

test("unknown reasons are skipped", () => {
  const extra = ["weather", "toString", undefined].map((id) => ({ id, delta: 1, text: "?" }));
  const { reasons } = show({ number: { ...NUMBER, reasons: [...extra, ...NUMBER.reasons] } });
  assert.equal(reasons.children.length, 2);
});

test("the highlight goes when it has nothing to say", () => {
  assert.equal(show({ number: null, mood: null }).gap.hidden, true);
  assert.equal(show({ number: NUMBER, mood: null }).gap.hidden, false);
});

test("gap line", () => {
  assert.equal(gapLine({ display: "<1%" }, { gloom: 95 }), "<1% doomed. Feels like 95%.");
  assert.equal(gapLine({ display: "100%" }, null), "100% doomed.");
});

test("updated uses the older date, in UK time", () => {
  const at = (as_of) => ({ as_of });
  assert.equal(updatedLine(at("2026-06-30T23:30:00+00:00"), at("2026-07-03T12:00:00+00:00")),
    "Updated Wednesday 1 July 2026.");
  assert.equal(updatedLine(at("2026-12-27T12:00:00+00:00"), at("2026-12-25T12:00:00+00:00")),
    "Updated Friday 25 December 2026.");
  assert.equal(updatedLine(at("2026-12-27T12:00:00+00:00"), null),
    "Updated Sunday 27 December 2026.");
});

test("history shows from two days, and at most fourteen", () => {
  assert.equal(show({ number: NUMBER, mood: MOOD }, DAYS.slice(1)).history.hidden, true);
  const { days } = show({ number: { ...NUMBER, display: "8%" }, mood: MOOD }, DAYS);
  const [first, second] = days.children;
  assert.equal(first.textContent, "26 Dec<1%");
  assert.equal(first.all("svg")[0].attributes["aria-label"], "Face with a question mark");
  assert.equal(second.textContent, "27 Dec8%Miserable"); // the same as the big number
  assert.equal(second.all("svg")[0].attributes["aria-label"], "Miserable face");
  const many = Array.from({ length: 20 }, (_, i) => ({ ...DAYS[1], date: `2026-12-${i + 10}` }));
  const shown = show({ number: NUMBER, mood: MOOD }, many).days.children;
  assert.equal(shown.length, 14);
  assert.match(shown[0].textContent, /^16 Dec/);
});

test("past days show the saved words, or are rounded if there are none", () => {
  const past = { ...DAYS[1], date: "2026-12-20", face: "constructor" };
  const { days } = show({ number: NUMBER, mood: MOOD },
    [past, { ...past, pct: 0, display: "0%" }, { ...past, pct: 100, display: "100%" }]);
  assert.deepEqual(days.children.map((li) => li.textContent),
    ["20 Dec9%", "20 Dec0%", "20 Dec100%"]);
});

test("malformed history counts as none", () => {
  assert.deepEqual(readHistory(DAYS), DAYS);
  for (const bad of [null, {}, "x", [null], [{ date: "soon", pct: 1 }],
    [{ date: "2026-99-99", pct: 1 }], [{ date: "2026-12-27", pct: null }]]) {
    assert.deepEqual(readHistory(bad), []);
  }
});

test("a failed load says so", () => {
  const ids = show({ number: { ...NUMBER, finish: FINISH }, mood: MOOD });
  assert.equal(ids.finish.hidden, false);
  showFailure();
  assert.match(ids.notes.textContent, /couldn't load/i);
  assert.equal(ids.hero.hidden, true);
  assert.equal(ids.finish.hidden, true);
});

test("sample mood is local only and says what it is", () => {
  const at = (hostname, search) => wantsSample({ hostname, search });
  assert.equal(at("localhost", "?sample=1"), true);
  assert.equal(at("127.0.0.1", "?sample=1"), true);
  assert.equal(at("localhost", ""), false);
  assert.equal(at("example.github.io", "?sample=1"), false);
  const { as_of, ...sample } = MOOD;
  const ids = show({ number: NUMBER, mood: sample }, [], { sample: true });
  assert.equal(ids.notes.textContent, "(sample mood)");
  assert.equal(ids.updated.textContent, "Updated Sunday 27 December 2026.");
});

test("the page has its fixed words and no inline code", () => {
  assert.ok(page.includes("(we = Everton)"));
  assert.ok(page.includes(
    "Made by a fan, just for fun. Not connected to Everton Football Club."));
  assert.equal(page.match(/http-equiv="Content-Security-Policy" content="([^"]*)"/)[1],
    "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; " +
    "img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'");
  assert.equal(page.match(/content="[^"]*worked out from results and match odds,/g).length, 2);
  assert.ok(page.includes("Mostly bookmakers' match odds, plus xG and the table, " +
    "played out 20,000 times."));
  assert.doesNotMatch(page, / style=|<style| on\w+=|<script>|(src|href)="(https?:)?\//);
});

test("the next game shows our odds after each result", () => {
  const ids = show({ number: { ...NUMBER, next: NEXT }, mood: MOOD });
  assert.equal(ids.next.hidden, false);
  assert.equal(ids["next-game"].textContent, "Man City at home, Tuesday 29 December");
  assert.equal(ids.results.textContent,
    "Win, and our chance of going down is 6%. Draw, 8%. Lose, 10%.");
  assert.equal(gameLine({ ...NEXT, home: false }), "Man City away, Tuesday 29 December");
});

test("the next game goes once it is over, or if there is none", () => {
  const after = (hours) => new Date(new Date(NEXT.kickoff).getTime() + hours * 3600e3);
  assert.equal(isComing(NEXT, after(-48)), true);
  assert.equal(isComing(NEXT, after(2.9)), true);
  assert.equal(isComing(NEXT, after(3.1)), false);
  for (const next of [null, undefined]) {
    const ids = show({ number: { ...NUMBER, next }, mood: MOOD });
    assert.equal(ids.next.hidden, true);
    assert.equal(ids.results.textContent, "");
  }
});

test("the drop table lists the clubs and marks us", () => {
  const ids = show({ number: { ...NUMBER, drop: DROP }, mood: MOOD });
  assert.equal(ids.others.hidden, false);
  assert.equal(ids["others-title"].textContent, "Who's going down instead?");
  const rows = ids.drop.all("tr");
  assert.deepEqual(rows.map((row) => row.textContent),
    ["ClubPointsGoing down", "Hull981%", "Everton189%"]);
  assert.deepEqual(rows.map((row) => row.attributes.class), [undefined, undefined, "us"]);
  assert.equal(othersTitle({ pct: 50.1 }), "Who's going down with us?");
});

test("data saved before the new sections hides them", () => {
  for (const number of [NUMBER, null]) {
    const ids = show({ number, mood: MOOD });
    assert.equal(ids.next.hidden && ids.others.hidden, true);
  }
});

const AFTER_LEEDS = new Date("2027-01-02T00:00:00Z");
const showGames = (upcoming, options, next = NEXT) =>
  show({ number: { ...NUMBER, next, upcoming }, mood: MOOD }, [], options);
const cells = (row) => row.children.map((cell) => cell.textContent);

test("the next five games show our chance of each result", () => {
  const ids = showGames(UPCOMING);
  assert.equal(ids.upcoming.hidden, false);
  assert.equal(ids["upcoming-title"].textContent, "The next five");
  const [top, first, ...rest] = ids.games.all("tr");
  assert.deepEqual(cells(top), ["", "Win", "Draw", "Lose"]);
  assert.deepEqual(first.all("span").map((span) => span.textContent), ["Leeds (A)", "1 Jan"]);
  assert.deepEqual(cells(first).slice(1), ["27%", "26%", "47%"]);
  assert.match(rest[0].textContent, /^Villa \(H\) 5 Jan/);
  assert.equal(rest.length, 4);
  assert.equal(ids.points.textContent, "About 6 points from these, on average. League games only.");
  assert.equal(pointsLine({ ...UPCOMING, points: 1.4 }, NOW),
    "About 1 point from these, on average. League games only.");
});

test("the what-if says what a penalty would do, and that there is none yet", () => {
  const penalty = { club: "Man City", points: 50, display: "2%" };
  const shown = (change) => show({ number: { ...NUMBER, drop: DROP, ...change }, mood: MOOD })["what-if"];
  assert.equal(shown({ penalty }).textContent,
    "If Man City were docked 50 points, we'd be at 2%. No penalty has been decided.");
  assert.equal(shown({ penalty }).hidden, false);
  for (const change of [{}, { penalty: null }, { penalty, settled: "safe" }]) {
    assert.equal(shown(change).hidden, true);
    assert.equal(shown(change).textContent, "");
  }
});

test("a game drops off the list once it is over, and the points with it", () => {
  const now = new Date("2027-01-01T23:59:00Z");
  assert.equal(gamesLeft(UPCOMING, now).length, 4);
  const ids = showGames(UPCOMING, { now });
  assert.equal(ids["next-one"].hidden, true);
  assert.equal(ids.next.hidden, false);
  assert.equal(ids["upcoming-title"].textContent, "The next four");
  assert.equal(ids.games.all("tr").length, 5);
  assert.equal(ids.points.textContent, "League games only.");
});

test("one game left is not a list", () => {
  const ids = showGames({ ...UPCOMING, games: UPCOMING.games.slice(0, 2) }, { now: AFTER_LEEDS },
    { ...NEXT, kickoff: UPCOMING.games[1].kickoff });
  assert.equal(ids.upcoming.hidden, true);
  assert.equal(ids["next-one"].hidden, false);
  assert.equal(ids.next.hidden, false);
  assert.equal(showGames({ games: [], points: 0 }, {}, null).next.hidden, true);
});

test("missing or malformed games hide only the list", () => {
  const [first, ...rest] = UPCOMING.games;
  const broken = (change) => ({ ...UPCOMING, games: [{ ...first, ...change }, ...rest] });
  assert.equal(readUpcoming(UPCOMING), UPCOMING);
  for (const bad of [undefined, null, { games: "x" }, { ...UPCOMING, games: [null] },
    broken({ kickoff: "soon" }), broken({ kickoff: null }), broken({ club: 1 }), broken({ home: "no" }),
    broken({ win: "27" }), broken({ lose: NaN }), { ...UPCOMING, points: "6" }]) {
    assert.equal(readUpcoming(bad), null);
    const ids = showGames(bad);
    assert.equal(ids.upcoming.hidden, true);
    assert.equal(ids.games.textContent, "");
    for (const id of ["hero", "next", "next-one", "why-number"]) assert.equal(ids[id].hidden, false);
  }
});

test("html in a club name stays text", () => {
  const club = '<img src=x onerror="alert(1)">';
  const [first, ...rest] = UPCOMING.games;
  const { games } = showGames({ ...UPCOMING, games: [{ ...first, club }, ...rest] });
  assert.ok(games.textContent.includes(club));
  assert.deepEqual(games.all("img"), []);
});

test("the number and the face are explained together, right after them", () => {
  assert.deepEqual([...page.matchAll(/<section class="box[^"]*" id="([\w-]+)"/g)].map(([, id]) => id),
    ["hero", "why", "history", "next", "finish", "others"]);
  const why = page.match(/id="why" hidden>.*?<\/section>/s)[0];
  assert.ok(why.indexOf('id="why-number"') > 0);
  assert.ok(why.indexOf('id="why-face"') > why.indexOf('id="why-number"'));
  assert.equal(show({ number: NUMBER, mood: null }).why.hidden, false);
  assert.equal(show({ number: null, mood: MOOD }).why.hidden, false);
  assert.equal(show({ number: null, mood: null }).why.hidden, true);
});

const showFinish = (finish, change) =>
  show({ number: { ...NUMBER, display: "7%", finish, ...change }, mood: MOOD });

test("the finish chart says where we might end up", () => {
  const ids = showFinish(FINISH);
  const line = "About 14th. Most likely somewhere from 10th to 17th.";
  assert.equal(ids.finish.hidden, false);
  assert.equal(ids["finish-line"].textContent, line);
  assert.equal(ids.bars.all("svg")[0].attributes["aria-label"], line);
  assert.equal(ids["finish-red"].textContent, "The red bits are the 7%.");
  assert.equal(finishLine({ middle: 14, low: 14, high: 14 }), "About 14th.");
  assert.match(page, /id="finish-labels" aria-hidden="true"><span>1st<\/span><span>10th<\/span><span>20th</);
});

test("the red line goes when the odds are settled, but the chart stays", () => {
  for (const [display, settled] of [["0%", "safe"], ["100%", "down"]]) {
    assert.equal(redLine({ display, settled }, FINISH.places), "");
    const ids = showFinish(FINISH, { display, settled });
    assert.equal(ids.finish.hidden, false);
    assert.equal(ids["finish-red"].hidden, true);
  }
});

test("the red line needs red bars", () => {
  const ending = (...last) => ({ ...FINISH, places: [...FINISH.places.slice(0, 17), ...last] });
  const small = { display: "<1%", settled: null };
  const none = showFinish(ending(0, 0, 0), small);
  assert.equal(none.finish.hidden, false);
  assert.equal(none["finish-red"].hidden, true);
  assert.equal(none["finish-red"].textContent, "");
  const one = showFinish(ending(0.0001, 0, 0), small);
  assert.equal(one["finish-red"].hidden, false);
  assert.equal(one["finish-red"].textContent, "The red bits are the <1%.");
});

/** Each place's bar: its colours, and how far its ink reaches up from the baseline at 190. */
const drawn = (places) => Object.fromEntries(bars(places).filter(([tag]) => tag === "g")
  .map(([, attributes, paths]) => [attributes["data-place"], {
    colours: new Set(paths.map(([, { stroke }]) => stroke)),
    height: 190 - Math.min(...paths.flatMap(([, { d, "stroke-width": width }]) =>
      [...d.matchAll(/[-\d.]+,([-\d.]+)/g)].map(([, y]) => y - width / 2))),
  }]));

test("one bar per place, red in the drop zone", () => {
  const all = drawn(FINISH.places);
  assert.deepEqual(Object.keys(all).map(Number), Array.from({ length: 18 }, (_, i) => i + 3));
  for (const [place, { colours, height }] of Object.entries(all)) {
    assert.deepEqual([...colours], [place >= 18 ? "#d6392c" : "#1d3a94"], place);
    assert.ok(height >= 4 && height <= 190, `${place}: ${height}`);
    if (place !== "14") assert.ok(height < all[14].height, place);
  }
  assert.deepEqual(bars(FINISH.places), bars(FINISH.places));
  const tags = bars(FINISH.places).map(([tag]) => tag);
  assert.ok(tags.lastIndexOf("path") < tags.indexOf("g"), "the baseline is under the bars");
  for (const places of [FINISH.places, Array(20).fill(0), Array(20).fill(0.05)]) {
    assert.ok(!JSON.stringify(bars(places)).includes("NaN"));
  }
});

test("missing or malformed places hide only the finish chart", () => {
  const places = (at, share) => ({ ...FINISH, places: FINISH.places.with(at, share) });
  assert.equal(readFinish(FINISH), FINISH);
  for (const bad of [undefined, null, {}, { ...FINISH, places: FINISH.places.slice(1) },
    places(3, -0.1), places(3, "0.1"), places(3, null), { ...FINISH, middle: 0 },
    { ...FINISH, middle: 21 }, { ...FINISH, low: "10" }, { ...FINISH, high: undefined }]) {
    assert.equal(readFinish(bad), null);
    const ids = showFinish(bad);
    assert.equal(ids.finish.hidden, true);
    assert.equal(ids.hero.hidden, false);
  }
  assert.equal(show({ number: null, mood: MOOD }).finish.hidden, true);
});

test("the share picture exists and is the size it says", () => {
  const png = readFileSync(new URL("../site/share.png", import.meta.url));
  assert.deepEqual([png.readUInt32BE(16), png.readUInt32BE(20)], [1200, 630]);
  assert.ok(png.length < 300e3, "some chat apps ignore bigger pictures");
  assert.match(page, /og:image" content="https:\/\/arewegoingdown\.co\.uk\/share\.png"/);
});
