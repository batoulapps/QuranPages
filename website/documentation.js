import { loadPage } from "./quran-page.js";

const PAGE = 50;

/** Return a new HTML element. */
function make(name, attributes = {}, ...content) {
  const node = Object.assign(document.createElement(name), attributes);
  node.append(...content);
  return node;
}

// --- the positions on a page -------------------------------------------------------

const picture = document.getElementById("boxes");
const TEXTS = {
  lines: "The box of each line, from y and height.",
  svgs: "The place of each line SVG, from svg_y and svg_height. They overlap.",
  ayahs: "The box of each ayah on a line, from its x and width, and the y and height of the line.",
  words: "The box of each word, from its x and width, and the y and height of the line. The ornaments are between them.",
  ornaments: "The ornaments, from ornament_x and ornament_y of each ayah, and ornament_width and ornament_height of the page. The frame is at frame_x and frame_y of the surah title.",
};

function add(name, attributes) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const key in attributes) node.setAttribute(key, attributes[key]);
  picture.append(node);
}

/** Return the boxes of one kind, in reading order. */
function findBoxes(data, kind) {
  const all = { x: 0, width: data.width };
  if (kind === "lines") return data.lines.map(({ y, height }) => ({ ...all, y, height }));
  if (kind === "svgs") {
    return data.lines.map((line) => ({ ...all, y: line.svg_y, height: line.svg_height }));
  }
  return data.lines.flatMap(({ y, height, ayahs = [] }) =>
    ayahs
      .flatMap((ayah) => (kind === "words" ? ayah.words : [ayah]))
      .map((box) => ({ x: box.x, width: box.width, y, height, ayah: box.number })));
}

async function showBoxes(kind) {
  const data = await loadPage(PAGE);
  picture.replaceChildren();
  if (kind === "ornaments") {
    for (const line of data.lines) {
      if (!line.frame_x) continue; // only surah titles have a frame
      add("use", {
        class: "ornament", href: "output/ornaments/surah.svg#frame",
        x: line.frame_x, y: line.frame_y, width: 331.89, height: 37.09,
      });
    }
    for (const { marker } of data.lines.flatMap((line) => line.ayahs ?? [])) {
      if (!marker) continue; // the ayah goes on with the next line
      add("use", {
        class: "ornament", href: "output/ornaments/ayah.svg#ornament",
        x: marker.ornament_x, y: marker.ornament_y,
        width: data.ornament_width, height: data.ornament_height,
      });
    }
  } else {
    findBoxes(data, kind).forEach(({ ayah, ...box }, i) => {
      // all boxes of an ayah have the same color
      add("rect", { ...box, class: `${kind} ${(kind === "ayahs" ? ayah : i) % 2 ? "one" : "two"}` });
    });
  }
  add("image", { href: `output/${data.svg}`, width: data.width, height: data.height });
  document.getElementById("boxes-text").textContent = TEXTS[kind];
  for (const button of document.querySelectorAll("[data-show]")) {
    button.setAttribute("aria-pressed", button.dataset.show === kind);
  }
}
for (const button of document.querySelectorAll("[data-show]")) {
  button.addEventListener("click", () => showBoxes(button.dataset.show));
}
showBoxes("ayahs");

// --- the complete examples ---------------------------------------------------------

/** Show the code of an example, and the example itself if it is a web page. */
async function showExample(place) {
  const { file, title } = place.dataset;
  if (!place.matches(".code-only")) {
    const open = make("a", { href: `${file}?page=${PAGE}`, textContent: "Open the example by itself" });
    place.append(
      make("iframe", { src: `${file}?page=${PAGE}`, title, loading: "lazy" }),
      make("p", { className: "open" }, open, ". Change the number at the end of its address to see another page."),
    );
  }
  const code = make("code", { textContent: "Loading" });
  const name = make("span", {}, make("code", { textContent: `website/${file}` }));
  const heading = make("p", {}, name, make("button", { type: "button", textContent: "Copy" }));
  // it can be scrolled with the keyboard too
  const block = make("pre", { tabIndex: 0 }, code);
  place.append(make("div", { className: "code" }, heading, block));
  try {
    const response = await fetch(file);
    if (!response.ok) throw new Error(`${file}: ${response.status}`);
    code.textContent = (await response.text()).trimEnd();
  } catch (error) {
    console.error(error);
    code.textContent = "The code didn't load. Check your connection and reload the page.";
  }
}
document.querySelectorAll(".example").forEach(showExample);
