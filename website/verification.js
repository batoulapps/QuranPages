import { draw, load } from "./quran-page.js";

const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const STEPS = 100; // the outlines of the demo are in hundredths of a unit
const number = (value) => value.toLocaleString("en");

function svg(name, attributes = {}, ...children) {
  const node = document.createElementNS(NS, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}
const picture = (box, label, ...children) =>
  svg("svg", { viewBox: box.join(" "), role: "img", "aria-label": label }, ...children);

/** Call back with the value of a row of buttons, now and when another one is pressed. */
function choose(group, show) {
  group.addEventListener("click", (event) => {
    const chosen = event.target.closest("button");
    if (!chosen) return;
    for (const button of group.children) button.setAttribute("aria-pressed", button === chosen);
    show(chosen.value);
  });
  show(group.querySelector('[aria-pressed="true"]').value);
}

function follow(slider, show) {
  slider.addEventListener("input", () => show(Number(slider.value)));
  show(Number(slider.value));
}

// --- 1. the original page ----------------------------------------------------------

function showOriginal({ corner, kept }) {
  const stage = $("original-stage");
  const image = new Image();
  image.src = "original.svg";
  image.alt = "Page 50 in the Illustrator file of the King Fahd Complex";
  image.width = 510.236;
  image.height = 729.448;
  const move = `translate(${corner.join(" ")}) scale(${1 / STEPS})`;
  stage.append(
    image,
    picture([0, 0, 510.236, 729.448], "The text of page 50", svg("path", { d: kept, transform: move })),
  );
  const results = {
    original: "The page in the Illustrator file.",
    compared: "The letters and tashkeel in blue are also in the finished page. The faded parts were left out.",
    finished: "The finished page.",
  };
  choose($("original-view"), (view) => {
    stage.className = `paper ${view}`;
    $("original-result").textContent = results[view];
  });
}

// --- 2. the text -------------------------------------------------------------------

function showText({ words, shapes, expected }, size) {
  const text = words.join(" ");
  const stage = $("text-stage");
  let chosen = null;
  $("line-text").textContent = text;
  const buttons = new Map();
  for (const kind of Object.keys(expected)) {
    const button = document.createElement("button");
    button.type = "button";
    button.append(kind, document.createElement("output"));
    button.addEventListener("click", () => {
      chosen = chosen === kind ? null : kind;
      update();
    });
    buttons.set(kind, button);
  }
  $("kinds").append(...buttons.values());
  const paths = shapes.map(({ kind, path }) => {
    const node = svg("path", { d: path, "fill-rule": "evenodd" });
    node.addEventListener("click", () => {
      node.classList.toggle("gone");
      chosen = null;
      update();
    });
    // dots and marks last, so that a letter never covers them
    return { kind, node };
  });
  const isLarge = ({ kind }) => kind === "letter groups";
  const ordered = [...paths.filter(isLarge), ...paths.filter((path) => !isLarge(path))];
  stage.append(picture([0, 0, ...size], text, ...ordered.map(({ node }) => node)));
  $("put-back").addEventListener("click", () => {
    for (const { node } of paths) node.classList.remove("gone");
    update();
  });

  function update() {
    const found = Object.fromEntries(Object.keys(expected).map((kind) => [kind, 0]));
    paths.forEach(({ kind, node }, i) => {
      if (!node.classList.contains("gone")) found[kind] += shapes[i].count;
      node.classList.toggle("is-chosen", kind === chosen);
    });
    stage.classList.toggle("chosen", chosen !== null);
    const wrong = Object.keys(expected).filter((kind) => found[kind] !== expected[kind]);
    for (const [kind, button] of buttons) {
      button.setAttribute("aria-pressed", kind === chosen);
      button.classList.toggle("wrong", wrong.includes(kind));
      button.lastChild.textContent = `${found[kind]} of ${expected[kind]}`;
    }
    const result = $("text-result");
    result.classList.toggle("wrong", wrong.length > 0);
    result.textContent = wrong.length
      ? `The line doesn't match its text: ${wrong.map((kind) => `${found[kind]} instead of ${expected[kind]} for ${kind}`).join(", ")}.`
      : "The line matches its text.";
    $("put-back").hidden = !wrong.length;
  }
  update();
}

// --- 3. the words ------------------------------------------------------------------

function showWords({ words, shapes, expected }, size) {
  const paths = shapes.map(({ word, path }) => {
    const node = svg("path", { d: path, "fill-rule": "evenodd" });
    node.addEventListener("click", () => select(word));
    return node;
  });
  const isLarge = (i) => shapes[i].kind === "letter groups";
  const order = [...paths.keys()].sort((a, b) => isLarge(b) - isLarge(a)); // as above
  $("words-stage").append(picture([0, 0, ...size], words.join(" "), ...order.map((i) => paths[i])));
  const buttons = words.map((text, i) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.addEventListener("click", () => select(i));
    return button;
  });
  $("word-list").append(...buttons);

  function select(word) {
    const counts = Object.fromEntries(Object.keys(expected).map((kind) => [kind, 0]));
    shapes.forEach(({ kind, count, word: owner }, i) => {
      paths[i].classList.toggle("is-chosen", owner === word);
      if (owner === word) counts[kind] += count;
    });
    buttons.forEach((button, i) => button.setAttribute("aria-pressed", i === word));
    // on a phone only a part of the line fits
    const middle = shapes.findIndex(({ word: owner, kind }) => owner === word && kind === "letter groups");
    const { x, width } = paths[middle].getBBox();
    const scroll = $("words-stage").parentElement;
    scroll.scrollLeft = ((x + width / 2) / size[0]) * scroll.scrollWidth - scroll.clientWidth / 2;
    const found = Object.entries(counts).filter(([, count]) => count);
    $("words-result").textContent = `Assigned to this word: ${found.map(([kind, count]) => `${count} ${count === 1 ? kind.replace(/s$/, "") : kind}`).join(", ")}.`;
  }
  select(1);
}

// --- 4. the new fonts --------------------------------------------------------------

function showOutlines({ page, font, box }) {
  const drawing = picture(
    [0, 0, 1, 1],
    "A word on the page and in the font, on top of each other",
    svg("path", { class: "of-page", d: page, "fill-rule": "evenodd" }),
    svg("path", { class: "of-font", d: font }),
  );
  $("zoom-stage").append(drawing);
  const [left, top, width, height] = box;
  const widest = Math.max(width, height) + 4;
  const closest = 0.05;
  follow($("zoom"), (value) => {
    const part = value / 100;
    const size = widest * (closest / widest) ** part;
    // from the middle of the word to the point
    const toPoint = (size - closest) / (widest - closest);
    const x = (left + width / 2) * toPoint - size / 2;
    const y = (top + height / 2) * toPoint - size / 2;
    drawing.setAttribute("viewBox", `${x} ${y} ${size} ${size}`);
  });
}

// --- 5. the browser ----------------------------------------------------------------

async function showBrowser() {
  const stage = $("browser-stage");
  const [page, text] = await Promise.all([draw(50, "page"), draw(50, "words")]);
  page.setAttribute("role", "img");
  page.setAttribute("aria-label", "Page 50 as an SVG");
  text.setAttribute("aria-hidden", "true");
  stage.append(page, text);
  choose($("browser-view"), (view) => {
    stage.className = `sheet paper ${view}`;
    $("wipe-label").hidden = view !== "wipe";
    $("both-key").hidden = view === "wipe";
  });
  follow($("wipe"), (value) => stage.style.setProperty("--edge-at", `${value}%`));
}

// --- start -------------------------------------------------------------------------

function failed(id) {
  const message = document.createElement("p");
  message.textContent = "This part didn't load. Check your connection and reload the page.";
  $(id).replaceChildren(message);
}

load("demo.json", "json").then((demo) => {
  showOriginal(demo.original);
  showText(demo.text, demo.size);
  showWords(demo.text, demo.size);
  showOutlines(demo.outlines);
}).catch((error) => {
  console.error(error);
  for (const id of ["original-stage", "text-stage", "words-stage", "zoom-stage"]) failed(id);
});
showBrowser().catch(() => failed("browser-stage"));
