// Draws a page of the Quran from the files of this repository, as a whole SVG, as the SVGs
// of its lines, or as text in the word fonts. All three have the same size and place.

const SVG = "http://www.w3.org/2000/svg";
export const PAGE_COUNT = 604;
const EM = 20.48; // the size of the fonts, in the units of a page
const COLORS = 6;
// the frame around a surah title, and its character in the font of the titles
const FRAME = { width: 331.89, height: 37.09, code: "\ue200" };
// the first two pages are smaller. Sizes are in the units of the SVGs
export const pageLayout = (page) =>
  page <= 2
    ? { width: 235, height: 235, top: 20, pitch: 1.360212, padding: 1.172108 }
    : { width: 345, height: 550, top: 6, pitch: 1.751302, padding: 0.292969 };
export const pageName = (page) => String(page).padStart(3, "0");

// --- loading files -----------------------------------------------------------------

const files = new Map();
export function load(path, kind = "text") {
  if (!files.has(path)) {
    const file = fetch(path).then((response) => {
      if (!response.ok) throw new Error(`${path}: ${response.status}`);
      return response[kind]();
    });
    files.set(path, file);
    file.catch(() => files.delete(path));
    // whole pages are large, so only the last ones are kept
    if (files.size > 90) files.delete([...files.keys()].find((key) => key.endsWith(".svg")));
  }
  return files.get(path);
}
/** Load what is on a page and where. */
export const loadPage = (page) => load(`output/${pageName(page)}/page.json`, "json");
export const loadSurahs = () => load("output/surah.json", "json");

/** Return the page of an ayah such as "2:255", or undefined. */
export async function findPage(ayah) {
  const [surah, number] = ayah.split(":");
  return (await loadSurahs())[surah - 1]?.ayah_pages[number - 1];
}

const fonts = new Map();
function loadFont(name) {
  if (!fonts.has(name)) {
    const font = new FontFace(name, `url("fonts/woff2/${name}.woff2")`).load();
    fonts.set(name, font.then((face) => document.fonts.add(face)));
    font.catch(() => fonts.delete(name));
  }
  return fonts.get(name);
}

const readSvg = (text) => new DOMParser().parseFromString(text, "image/svg+xml").documentElement;

function makeSvg(name, attributes, ...children) {
  const node = document.createElementNS(SVG, name);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children);
  return node;
}

const ayahKey = ({ surah, number }) => `${surah}:${number}`;
/** Return the ayahs with their number on a line. An ayah can go on with the next line. */
const endings = (line) => (line.ayahs ?? []).filter((ayah) => ayah.marker);

/** Return the frame around the title on a line. The first two pages don't have one. */
const drawFrame = ({ frame_x: x, frame_y: y }) => (x == null ? [] : [makeSvg("use", {
  class: "frame",
  href: "output/ornaments/surah.svg#frame",
  x,
  y,
  width: FRAME.width,
  height: FRAME.height,
})]);

/** Return the ornaments of a page in a group for each line. */
function drawOrnaments({ lines, ornament_width: width, ornament_height: height }) {
  return lines.map((line) => makeSvg("g", { class: "ornament-line", "data-line": line.number },
    ...drawFrame(line),
    ...endings(line).map((ayah) => makeSvg("use", {
      class: "ornament",
      href: "output/ornaments/ayah.svg#ornament",
      x: ayah.marker.ornament_x,
      y: ayah.marker.ornament_y,
      width,
      height,
      "data-ayah": ayahKey(ayah),
    })),
  ));
}

// --- the three ways to draw a page -------------------------------------------------

async function drawPage(page) {
  const [text, data] = await Promise.all([load(`output/${pageName(page)}/page.svg`), loadPage(page)]);
  const { width, height, lines } = data;
  const svg = makeSvg("svg", { viewBox: `0 0 ${width} ${height}` });
  svg.append(...[...readSvg(text).children].map((node) => document.importNode(node, true)));
  for (const node of svg.querySelectorAll("[id]")) node.removeAttribute("id");
  svg.prepend(...drawOrnaments(data));
  for (const ayah of lines.flatMap(endings)) {
    const { x, y } = ayah.marker;
    svg.append(makeSvg("circle", { class: "number", cx: x, cy: y, r: 10, "data-ayah": ayahKey(ayah) }));
  }
  return svg;
}

async function drawLines(page) {
  const data = await loadPage(page);
  const { width, height } = data;
  const lines = data.lines.filter((line) => line.svg);
  const texts = await Promise.all(lines.map((line) => load(`output/${line.svg}`)));
  const svg = makeSvg("svg", { viewBox: `0 0 ${width} ${height}` });
  // behind all of the lines, so that a marked line doesn't cover the letters of another
  const areas = makeSvg("g", { class: "areas" });
  const ornaments = drawOrnaments(data);
  for (const line of ornaments) line.classList.add(`color${(line.dataset.line - 1) % COLORS}`);
  svg.append(areas, ...ornaments);
  texts.forEach((text, i) => {
    const file = readSvg(text);
    const { number, y, height } = lines[i];
    // the SVGs overlap a little, but these don't
    areas.append(makeSvg("rect", { x: 0, y, width, height, class: "area", "data-line": number }));
    const line = makeSvg("g", {
      class: `line color${i % COLORS}`,
      "data-line": number,
      "data-box": file.getAttribute("viewBox"),
    });
    line.append(...[...file.children].map((node) => document.importNode(node, true)));
    svg.append(line);
  });
  return svg;
}

async function drawWords(page) {
  const { width, height, font, lines, ornament_width: ornament } = await loadPage(page);
  await Promise.all([font, ...lines.map((x) => x.font).filter(Boolean)].map(loadFont));
  const { pitch, padding } = pageLayout(page);
  const text = document.createElement("div");
  text.className = "words";
  text.style.cssText = `--pitch: ${pitch}em; --width: ${width / EM}em; font-family: ${font};`;
  text.style.setProperty("--ornament-width", ornament / EM);
  text.style.paddingTop = `${padding}em`;
  text.style.height = `${height / EM}em`;
  let count = 0;
  const addWord = (parent, code, kind, details) => {
    const word = document.createElement("span");
    word.className = kind === "marker" ? "marker" : `word color${count++ % COLORS}`;
    word.textContent = code;
    Object.assign(word.dataset, details);
    parent.append(word);
    return word;
  };
  for (const line of lines) {
    const { number } = line;
    const row = document.createElement("div");
    row.className = `row ${line.type}`;
    // the title of the first two pages isn't in their SVGs
    if (number === 0) row.classList.add("above");
    if (line.type !== "text") {
      row.style.fontFamily = line.font;
      if (line.frame_y != null) {
        const frame = document.createElement("span");
        frame.className = "frame";
        frame.textContent = FRAME.code;
        frame.ariaHidden = "true";
        // in the middle of its box, which is saved from the top left corner of the page
        frame.style.left = `${line.frame_x / EM}em`;
        frame.style.top = `${(line.frame_y - line.y) / EM}em`;
        frame.style.width = `${FRAME.width / EM}em`;
        frame.style.lineHeight = `${FRAME.height / EM}em`;
        row.append(frame);
      }
      addWord(row, line.code, line.type, {
        line: number, kind: line.type, surah: line.surah, font: line.font,
      });
    }
    for (const ayah of line.ayahs ?? []) {
      const details = { line: number, ayah: ayahKey(ayah), font };
      for (const { code, text: spelling } of ayah.words) {
        addWord(row, code, "word", { ...details, kind: "word", text: spelling });
      }
      if (ayah.marker) {
        const { code, plain_code: plain, ornament_x: x } = ayah.marker;
        const marker = addWord(row, code, "marker", { ...details, kind: "marker", plain });
        marker.style.setProperty("--x", x / EM);
      }
    }
    text.append(row);
  }
  return text;
}

const DRAW = { page: drawPage, lines: drawLines, words: drawWords };

/** Return an element with a page in it, drawn as "page", "lines" or "words". */
export async function draw(page, mode) {
  const drawn = await DRAW[mode](page);
  drawn.classList.add("quran-page");
  drawn.style.setProperty("--part", pageLayout(page).width / 345);
  return drawn;
}

/** Load what a page needs before it is asked for. */
export async function prepare(page, mode) {
  if (page < 1 || page > PAGE_COUNT) return;
  const { font, svg, lines } = await loadPage(page);
  if (mode === "page") load(`output/${svg}`);
  else if (mode === "lines") {
    for (const line of lines) if (line.svg) load(`output/${line.svg}`);
  } else loadFont(font);
}
