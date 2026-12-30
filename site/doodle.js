// The drawing kit. Everything here is made of plain shapes, [tag, attributes, children],
// that svg() turns into elements. The same seed always gives the same wobble.

const INK = "#1d3a94";
const CHALK = "#fff";
const PAPER = "#fbf8ef";
const RED = "#d6392c";

let state = 7;
const seed = (n) => { state = n; };
const random = () => (state = (state * 16807) % 2147483647) / 2147483647;
const jitter = (size) => (random() - 0.5) * 2 * size;
const fixed = (numbers) => numbers.map((n) => n.toFixed(1));

/** A smooth line through jittered points. */
function line(points, wobble) {
  const p = points.map(([x, y]) => [x + jitter(wobble), y + jitter(wobble)]);
  let d = `M${fixed(p[0])}`;
  for (let i = 0; i < p.length - 1; i++) {
    const a = p[i - 1] || p[i], b = p[i], c = p[i + 1], e = p[i + 2] || c;
    d += `C${fixed([b[0] + (c[0] - a[0]) / 6, b[1] + (c[1] - a[1]) / 6,
      c[0] - (e[0] - b[0]) / 6, c[1] - (e[1] - b[1]) / 6])} ${fixed(c)}`;
  }
  return d;
}

const stroke = (d, width, colour, opacity) => ["path", {
  d, fill: "none", stroke: colour, "stroke-width": width, "stroke-linecap": "round",
  "stroke-linejoin": "round", opacity,
}];

const pen = (points, wobble = 1.6, width = 4, times = 2, colour = INK) =>
  Array.from({ length: times }, (_, i) =>
    stroke(line(points, wobble), i ? width * 0.55 : width, colour, i ? 0.75 : 1));

const oval = (x, y, rx, ry, turn = 1, n = 14) =>
  Array.from({ length: Math.round(n * turn) + 2 }, (_, i) => {
    const t = -1.9 + (i / n) * 6.283;
    return [x + rx * Math.cos(t), y + ry * Math.sin(t)];
  });

/** A zigzag that stays roughly inside a circle, and misses a bit. */
function crayon(x, y, r, colour, width = 9) {
  const points = [];
  let k = 0;
  for (let v = -r + 6; v < r - 4; v += width * 0.62) {
    const half = Math.sqrt(Math.max(0, r * r - v * v)) * 0.97;
    points.push([(k++ % 2 ? half : -half) + jitter(6), v + jitter(2)]);
  }
  const t = -0.6;
  const turned = points.map(([a, b]) => fixed(
    [x + a * Math.cos(t) - b * Math.sin(t), y + a * Math.sin(t) + b * Math.cos(t)]));
  return [stroke(`M${turned.join("L")}`, width, colour, 0.8)];
}

// Faces, happiest first. `brow` is how far the inner ends of the eyebrows rise.
export const FACES = {
  buzzing: { label: "Buzzing", colour: "#ffd62e", brow: 6,
    mouth: [[56, 118], [76, 143], [100, 152], [126, 142], [146, 116]] },
  cheerful: { label: "Cheerful", colour: "#ffd62e", brow: 3,
    mouth: [[62, 126], [80, 141], [101, 146], [122, 140], [140, 124]] },
  twitchy: { label: "Twitchy", colour: "#ffc94a", brow: 6,
    mouth: [[60, 134], [74, 126], [88, 139], [102, 127], [116, 140], [130, 128], [143, 135]] },
  worried: { label: "Worried", colour: "#f7b45c", brow: 12,
    mouth: [[66, 145], [82, 134], [100, 130], [119, 134], [135, 144]] },
  miserable: { label: "Miserable", colour: "#8fb4ec", brow: 17,
    mouth: [[58, 152], [74, 132], [100, 122], [127, 132], [143, 151]] },
  meltdown: { label: "Full meltdown", colour: "#ff7d5c", brow: 22, mouth: null },
};
const NAMES = Object.keys(FACES);

function drop(x, y, height) {
  const points = [[x, y], [x - 8, y + height * 0.65], [x, y + height],
    [x + 8, y + height * 0.65], [x, y]];
  return [["path", { d: line(points, 0.8), fill: "#6cc0ff" }], ...pen(points, 1, 3, 1)];
}

const head = (colour, wobble) =>
  [...crayon(100, 100, 82, colour), ...pen(oval(100, 100, 85, 83, 1.12, 16), wobble * 1.6, 4.5, 2)];

function features(name, wobble) {
  const { brow, mouth } = FACES[name];
  const level = NAMES.indexOf(name);
  const shapes = [];
  for (const x of [72, 129]) {
    shapes.push(["path", { d: line(oval(x, 84, 14, 17, 1), 1), fill: "#fff" }],
      ...pen(oval(x, 84, 14, 17, 1.1), wobble, 3.4, 1),
      ...pen(oval(x + jitter(1), level > 3 ? 91 : 86, 3, 3.4, 1.6, 7), 0.5, 5, 1));
  }
  shapes.push(...pen([[52, 55 + brow / 2], [68, 51], [86, 55 - brow / 2]], wobble, 4.5, 2),
    ...pen([[148, 55 + brow / 2], [132, 51], [114, 55 - brow / 2]], wobble, 4.5, 2));
  if (mouth) shapes.push(...pen(mouth, wobble, 5, 2));
  else shapes.push(...crayon(101, 145, 23, "#8d2231", 7),
    ...pen(oval(101, 145, 21, 26, 1.15), wobble, 4.5, 2));
  if (name === "buzzing") shapes.push(...pen([[56, 118], [100, 121], [146, 116]], wobble, 4, 2));
  if (name === "twitchy" || name === "worried") shapes.push(...drop(163, 42, 27));
  if (level >= 4) shapes.push(...drop(60, 107, 28), ...drop(142, 107, 28));
  if (name === "meltdown") {
    shapes.push(...drop(48, 134, 22), ...drop(155, 134, 22));
    for (const x of [68, 100, 132]) {
      shapes.push(...pen([[x, 10], [x - 7, 2], [x + 5, -6], [x - 2, -15]], 1.5, 4, 1));
    }
  }
  return shapes;
}

const questionMark = (wobble) => LETTERS["?"].flatMap((points) =>
  pen(points.map(([x, y]) => [x + 73, y + 50]), wobble, 8, 2));

/** `name` is a key of FACES, or null for a face with a question mark. */
export function face(name, frames = 1) {
  seed(31 + Math.max(0, NAMES.indexOf(name)) * 97);
  const once = (wobble) => (name
    ? [...head(FACES[name].colour, wobble), ...features(name, wobble)]
    : [...head("#d8d3c4", wobble), ...questionMark(wobble)]);
  if (frames === 1) return once(1.5);
  return Array.from({ length: frames }, (_, k) => ["g", { class: `f f${k}` }, once(1.7)]);
}

// Pen strokes on a grid 60 wide and 100 high
const DIGITS = {
  0: [oval(30, 50, 24, 44, 1.05)],
  1: [[[14, 24], [33, 6], [32, 50], [33, 95]]],
  2: [[[8, 26], [18, 8], [40, 6], [50, 24], [40, 50], [8, 94]], [[8, 94], [30, 91], [54, 94]]],
  3: [[[10, 14], [30, 4], [48, 18], [44, 38], [24, 47]],
    [[24, 47], [48, 54], [51, 78], [32, 95], [8, 85]]],
  4: [[[40, 6], [22, 36], [6, 64], [56, 63]], [[41, 36], [41, 96]]],
  5: [[[50, 7], [14, 8], [11, 44]], [[11, 44], [36, 38], [52, 62], [40, 90], [8, 90]]],
  6: [[[44, 6], [18, 34], [8, 68], [26, 95], [50, 80], [44, 55], [12, 62]]],
  7: [[[6, 9], [30, 8], [54, 7]], [[54, 7], [34, 50], [22, 96]]],
  8: [[[32, 47], [17, 34], [15, 16], [31, 5], [47, 16], [45, 33], [30, 48], [12, 62], [11, 82],
    [30, 95], [50, 83], [50, 63], [32, 47]]],
  9: [[[49, 27], [42, 11], [28, 5], [14, 12], [8, 29], [14, 46], [28, 53], [42, 45], [49, 27],
    [50, 50], [46, 74], [36, 96]]],
  "%": [oval(16, 24, 13, 17, 1.08, 10), oval(56, 77, 13, 17, 1.08, 10),
    [[60, 5], [36, 50], [12, 96]]],
  "<": [[[50, 24], [30, 38], [9, 52]], [[9, 52], [30, 65], [51, 80]]],
  ">": [[[9, 24], [30, 38], [51, 52]], [[51, 52], [30, 65], [8, 80]]],
};

const LETTERS = {
  A: [[[4, 96], [18, 50], [30, 5]], [[30, 5], [42, 48], [56, 97]], [[13, 64], [48, 61]]],
  R: [[[10, 5], [9, 50], [11, 96]], [[10, 7], [40, 8], [48, 28], [34, 46], [11, 50]],
    [[24, 50], [38, 72], [54, 96]]],
  E: [[[10, 6], [9, 50], [11, 95]], [[10, 7], [48, 4]], [[10, 49], [40, 47]], [[11, 95], [50, 92]]],
  W: [[[2, 6], [10, 52], [19, 95]], [[19, 95], [28, 60], [36, 34]], [[36, 34], [45, 64], [54, 95]],
    [[54, 95], [63, 50], [72, 5]]],
  G: [[[50, 20], [32, 5], [12, 24], [6, 56], [20, 92], [42, 90], [51, 58]], [[30, 58], [56, 56]]],
  O: [oval(30, 50, 25, 45, 1.06)],
  I: [[[10, 5], [12, 50], [10, 96]]],
  N: [[[9, 96], [8, 50], [10, 5]], [[10, 5], [30, 52], [50, 95]], [[50, 95], [52, 50], [51, 4]]],
  D: [[[10, 5], [9, 50], [11, 96]], [[8, 6], [38, 14], [53, 48], [38, 86], [9, 95]]],
  "?": [[[8, 24], [20, 6], [42, 10], [46, 30], [28, 50], [26, 68]], oval(26, 92, 2, 2, 1.4, 6)],
};

const moved = (points, dx, dy) => points.map(([x, y]) => [x + dx, y + dy]);

/** A percentage such as "13%" or "<1%", 112 high. */
export function digits(text) {
  seed(11);
  let width = 6;
  const shapes = [];
  for (const c of text) {
    if (!(c in DIGITS)) throw new Error(`cannot draw ${text}`);
    for (const points of DIGITS[c]) shapes.push(...pen(moved(points, width, 6), 1.5, 8.5, 3));
    width += c === "%" ? 80 : c === "1" ? 54 : 68;
  }
  return { shapes, width };
}

/** One drawing per word, 120 high. */
export function title(text) {
  seed(23);
  return text.split(" ").map((word) => {
    let width = 8;
    const shapes = [];
    for (const c of word) {
      const drift = jitter(4);
      for (const points of LETTERS[c]) {
        shapes.push(...pen(moved(points, width, 10 + drift), 1.7, 8, 3, CHALK));
      }
      width += c === "W" ? 84 : c === "I" ? 28 : 66;
    }
    return { shapes, width };
  });
}

/** Two chalk lines, 520 by 22. */
export function underline() {
  seed(5);
  return [...pen([[4, 10], [140, 7], [300, 12], [516, 6]], 2, 4, 1, CHALK),
    ...pen([[30, 17], [200, 14], [480, 16]], 2, 3, 1, CHALK)];
}

const ICONS = {
  form: () => [...pen([[6, 6], [7, 42], [44, 43]], 1, 3),
    ...pen([[11, 12], [20, 20], [25, 17], [33, 31], [42, 37]], 1, 3.5, 2, RED)],
  fixtures: () => [...crayon(25, 15, 9, "#ffd62e", 5),
    ...pen([[7, 10], [43, 9], [42, 42], [8, 43], [7, 10]], 1, 3), ...pen([[8, 19], [42, 18]], 1, 3),
    ...pen([[15, 5], [15, 13]], 0.6, 3), ...pen([[34, 5], [34, 13]], 0.6, 3),
    ...pen([[19, 25], [31, 37]], 1, 3, 2, RED), ...pen([[31, 25], [19, 37]], 1, 3, 2, RED)],
  injuries: () => [...crayon(25, 25, 13, "#f3b98e", 6),
    ...pen([[6, 32], [32, 6], [43, 16], [17, 43], [6, 32]], 1.2, 3),
    ...pen([[21, 25], [29, 25]], 0.5, 3), ...pen([[25, 21], [25, 29]], 0.5, 3)],
  rivals: () => [...crayon(25, 25, 18, "#ff9b86", 6),
    ["circle", { cx: 25, cy: 25, r: 8, fill: PAPER }],
    ...pen(oval(25, 25, 19, 19, 1.1), 1, 3), ...pen(oval(25, 25, 8, 8, 1.1, 9), 0.8, 3)],
};

/** `name` is the id of a reason. 50 by 50. */
export function icon(name) {
  seed(50 + Object.keys(ICONS).indexOf(name) * 13);
  return ICONS[name]();
}

// The finish chart, 640 by 200: a slot for each place, with room for the wobble
const SLOT = 32;
const FLOOR = 190;
const TALLEST = 174;
const NUB = 16; // shorter than this, an outline is just a mess

/** A crayon zigzag up a rectangle that stands on the floor, missing a bit. */
function scribble(x, height, half, colour, width = 7) {
  const points = [];
  for (let up = 4, k = 0; up < height - 3; up += width * 0.7) {
    points.push(fixed([x + (k++ % 2 ? half : -half) + jitter(2.5), FLOOR - up + jitter(1)]));
  }
  return stroke(`M${points.join("L")}`, width, colour, 0.65);
}

function bar(x, height, colour) {
  const half = 11;
  if (height < NUB) {
    const y = FLOOR - height / 2, end = half - height / 2;
    return [stroke(line([[x - end, y], [x + end, y]], 0.4), height, colour, 0.8)];
  }
  const top = FLOOR - height;
  const side = (at) => pen([[at, FLOOR], [at, (FLOOR + top) / 2], [at, top]], 1.2, 3, 1, colour);
  return [scribble(x, height, half - 3, colour), ...side(x - half), ...side(x + half),
    ...pen([[x - half - 1, top], [x + half + 1, top]], 1.2, 3, 1, colour)];
}

/** One group per place with any chance, then the line they stand on. */
export function bars(places) {
  const most = Math.max(...places);
  const shapes = places.flatMap((share, i) => {
    if (!share) return [];
    seed(400 + i * 37);
    const colour = i >= places.length - 3 ? RED : INK;
    return [["g", { "data-place": i + 1 },
      bar((i + 0.5) * SLOT, Math.max(5, (share / most) * TALLEST), colour)]];
  });
  seed(17);
  const floor = [[3, 1], [160, 0], [330, 2], [490, 0], [637, 1]].map(([x, y]) => [x, FLOOR + y]);
  return [...shapes, ...pen(floor, 1.2, 3.5, 2)];
}

/** A biro border for a box of this size. `n` gives each box its own wobble. */
export function edges(width, height, n) {
  seed(200 + n * 31);
  const side = (x1, y1, x2, y2) => {
    const steps = Math.max(3, Math.round(Math.hypot(x2 - x1, y2 - y1) / 110));
    return pen(Array.from({ length: steps + 1 }, (_, i) =>
      [x1 + ((x2 - x1) * i) / steps, y1 + ((y2 - y1) * i) / steps]), 2.4, 3.2, 2);
  };
  return [...side(-3, 5, width + 3, 3), ...side(width - 4, -2, width - 3, height + 3),
    ...side(width + 2, height - 4, -2, height - 3), ...side(4, height + 3, 4, -3)];
}

function element([tag, attributes, children = []]) {
  const made = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) made.setAttribute(name, value);
  made.append(...children.map(element));
  return made;
}

/** An SVG element. Without a label it is decoration, and screen readers skip it. */
export function svg(shapes, viewBox, label) {
  const access = label ? { role: "img", "aria-label": label } : { "aria-hidden": "true" };
  return element(["svg", { ...(viewBox && { viewBox }), ...access }, shapes]);
}
