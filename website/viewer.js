import { draw, loadPage, loadSurahs, pageName, PAGE_COUNT, prepare } from "./quran-page.js";

const $ = (id) => document.getElementById(id);
const sheet = $("sheet");
const MODES = ["page", "lines", "words"];
const ABOUT = {
  page: "The whole page as one SVG, with the ornaments added from SVGs of their own. Select an ayah number to see its position in the data.",
  lines: "Each line is a separate SVG, and the ornaments are added to them. Select a line to see its file.",
  words: "The page as text, with one character for each word. Select a word to see its text and character code.",
};
// the surah is only set when it was chosen from the menu
const state = { page: 1, mode: "words", ayah: null, surah: null };
let content, surahs; // what is on the page, and the list of surahs

function make(tag, attributes, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes ?? {})) node.setAttribute(key, value);
  node.append(...children.filter((child) => child != null));
  return node;
}
const arabic = (text, kind) => make("p", { lang: "ar", dir: "rtl", class: kind }, text);
const link = (path, name = path) => make("a", { href: path }, name);
const facts = (rows) =>
  make("dl", {}, ...rows.flatMap(([name, value]) => [make("dt", {}, name), make("dd", {}, value)]));

// --- what is on a page -------------------------------------------------------------

const surahName = (number) => surahs.find((surah) => surah.number === Number(number)).name_english;
const ayahName = (ayah) => `${surahName(ayah.split(":")[0])} ${ayah}`;
const lineText = (line) =>
  (line.ayahs ?? []).flatMap((ayah) => ayah.words.map((word) => word.text)).join(" ");

function surahsOnPage() {
  const found = content.lines.flatMap(
    (line) => line.surah ?? line.ayahs.map((ayah) => ayah.surah),
  );
  return [...new Set(found)];
}

// --- the page ----------------------------------------------------------------------

let drawing = 0;
async function show() {
  const turn = ++drawing;
  const { page, mode, ayah } = state;
  sheet.classList.add("loading");
  $("status").textContent = "";
  // only now, so that what is typed while the page loads stays there
  $("page").value = page;
  complain();
  const waiting = setTimeout(() => {
    if (turn === drawing) $("status").textContent = "Loading the page";
  }, 400);
  updateControls();
  let drawn, loaded;
  try {
    [loaded, surahs, drawn] = await Promise.all([loadPage(page), loadSurahs(), draw(page, mode)]);
  } catch {
    clearTimeout(waiting);
    if (turn === drawing) $("status").textContent = "This page didn't load. Check your connection and try again.";
    return;
  }
  clearTimeout(waiting);
  if (turn !== drawing) return; // another page was asked for in the meantime
  content = loaded;
  drawn.setAttribute("role", "img");
  drawn.setAttribute("aria-label", `Page ${page}. ${content.lines.map(lineText).join(" ")}`);
  sheet.replaceChildren(drawn);
  sheet.classList.remove("loading");
  $("status").textContent = "";
  updateControls();
  describePage();
  if (ayah) chooseAyah(ayah);
  for (const near of [page + 1, page - 1]) prepare(near, mode).catch(() => {});
}

function updateControls() {
  const { page, mode, ayah } = state;
  for (const button of $("modes").children) {
    button.setAttribute("aria-pressed", button.dataset.mode === mode);
  }
  for (const [id, number, name] of [["next", page + 1, "Next"], ["previous", page - 1, "Previous"]]) {
    const isThere = number >= 1 && number <= PAGE_COUNT;
    $(id).disabled = !isThere;
    $(id).querySelector("span").textContent = isThere ? number : "";
    $(id).setAttribute("aria-label", isThere ? `${name} page, ${number}` : `${name} page`);
  }
  $("colored").disabled = mode === "page";
  $("title").textContent = `Page ${page}`;
  document.title = `Page ${page} - Quran Pages`;
  updateSurah();
  const address = `#${[page, mode, ayah].filter(Boolean).join("/")}`;
  if (location.hash !== address) history.replaceState(null, "", address);
}

/** Show the surah and ayah in their menus. */
function updateSurah() {
  const { page, ayah, surah: chosen } = state;
  const [number, ayahNumber] = ayah?.split(":") ?? [chosen];
  const find = (wanted) => surahs?.find((surah) => surah.number === Number(wanted));
  // which surahs are on the page is only known once its file is there
  const surah = find(number) ?? (content?.number === page ? find(surahsOnPage()[0]) : null);
  if (!surah) return;
  $("surah").value = surah.number;
  const menu = $("ayah");
  if (menu.dataset.surah !== String(surah.number)) {
    menu.dataset.surah = surah.number;
    const numbers = surah.ayah_pages.map((_, i) => make("option", { value: i + 1 }, i + 1));
    menu.replaceChildren(make("option", { value: "" }, "Choose"), ...numbers);
  }
  // a link can have an ayah that doesn't exist
  menu.value = surah.ayah_pages[ayahNumber - 1] && find(number) ? ayahNumber : "";
}

function describePage() {
  const { page, mode } = state;
  const names = surahsOnPage().map((number) => surahName(number)).join(", ");
  $("about").replaceChildren(make("p", {}, names), make("p", {}, ABOUT[mode]));
  const name = pageName(page);
  const used = [content.font, ...content.lines.map((line) => line.font).filter(Boolean)];
  const ornaments = new Set(
    [...sheet.querySelectorAll(".ornament, .frame[href]")].map((node) => node.getAttribute("href").split("#")[0]),
  );
  const paths = {
    page: [`output/${name}/page.svg`, `output/${name}/page.json`, ...ornaments],
    lines: content.lines.filter((line) => line.svg).map((line) => `output/${line.svg}`),
    words: [`output/${name}/page.html`, ...new Set(used.map((font) => `fonts/woff2/${font}.woff2`)), `output/${name}/page.json`],
  }[mode];
  // the lines of a page all have the same folder
  $("folder").textContent = mode === "lines" ? `In output/${name}/` : "";
  $("files").classList.toggle("short", mode === "lines");
  $("files").replaceChildren(
    ...paths.map((path) => make("li", {}, link(path, mode === "lines" ? path.split("/").pop() : path))),
  );
}

// --- choosing something on the page ------------------------------------------------

function clear() {
  for (const node of sheet.querySelectorAll(".chosen, .near")) node.classList.remove("chosen", "near");
}

function ayahParts(ayah) {
  return sheet.querySelectorAll(`[data-ayah="${ayah}"]`);
}

function chooseAyah(ayah) {
  clear();
  for (const node of ayahParts(ayah)) node.classList.add(state.mode === "words" ? "near" : "chosen");
}

async function chooseNumber(ayah) {
  chooseAyah(ayah);
  const path = `output/${pageName(state.page)}/page.json`;
  const circle = sheet.querySelector(`.number[data-ayah="${ayah}"]`);
  const { width, height } = content;
  const percent = (name, all) => `${((circle.getAttribute(name) / all) * 100).toFixed(1)}%`;
  $("about").replaceChildren(
    make("p", {}, `The end of ${ayahName(ayah)}`),
    facts([["Across", percent("cx", width)], ["Down", percent("cy", height)], ["From", link(path)]]),
    make("p", {}, "The position of the middle of the number on the page. The file gives it in viewBox coordinates."),
  );
}

const linePart = (kind, number) => sheet.querySelector(`.${kind}[data-line="${number}"]`);

function chooseLine(number) {
  clear();
  linePart("area", number).classList.add("chosen");
  const node = linePart("line", number);
  const line = content.lines.find((other) => other.number === number);
  const kind = { title: "The title of the surah", basmala: "The basmala" }[line.type];
  $("about").replaceChildren(
    make("p", {}, `Line ${number}`),
    kind ? make("p", {}, kind) : arabic(lineText(line), "spelling"),
    facts([
      ["File", link(`output/${pageName(state.page)}/${number}.svg`)],
      ["viewBox", make("code", {}, node.dataset.box)],
    ]),
    make("p", {}, "The viewBox gives the position of the line on the page."),
  );
}

function chooseWord(node) {
  const { ayah, kind, text, font, line, surah, plain } = node.dataset;
  clear();
  node.classList.add("chosen");
  const code = node.textContent.codePointAt(0).toString(16);
  const number = plain?.codePointAt(0).toString(16).toUpperCase();
  const what = {
    word: null,
    marker: `The number of ${ayah && ayahName(ayah)}`,
    title: `The title of ${surah && surahName(surah)}`,
    basmala: "The basmala",
  }[kind];
  $("about").replaceChildren(
    text ? arabic(text, "big") : make("p", {}, what),
    facts([
      ...(ayah ? [["Ayah", ayahName(ayah)]] : []),
      ...(Number(line) ? [["Line", line]] : []),
      ["Character", make("code", {}, `U+${code.toUpperCase()}`)],
      ["In HTML", make("code", {}, `&#x${code};`)],
      ...(number ? [["Only the number", make("code", {}, `U+${number}`)]] : []),
      ["Font", link(`fonts/woff2/${font}.woff2`)],
    ]),
  );
}

sheet.addEventListener("click", (event) => {
  const node = event.target.closest(".number, .line, .area, .word, .marker");
  if (!node) {
    clear();
    if (content) describePage();
  } else if (node.matches(".number")) chooseNumber(node.dataset.ayah);
  else if (node.matches(".line, .area")) chooseLine(Number(node.dataset.line));
  else chooseWord(node);
});

for (const kind of ["pointerover", "pointerout"]) {
  sheet.addEventListener(kind, (event) => {
    const number = event.target.closest(".line, .area")?.dataset.line;
    if (number) linePart("area", number).classList.toggle("over", kind === "pointerover");
  });
}

// --- moving around -----------------------------------------------------------------

function go(change) {
  const next = { ...state, ayah: null, surah: null, ...change };
  if (next.page < 1 || next.page > PAGE_COUNT) return;
  Object.assign(state, next);
  show();
}
const turn = (by) => go({ page: state.page + by });

$("next").addEventListener("click", () => turn(1));
$("previous").addEventListener("click", () => turn(-1));
$("modes").addEventListener("click", (event) => {
  const { mode } = event.target.dataset;
  if (mode) go({ mode, ayah: state.ayah, surah: state.surah });
});
$("colored").addEventListener("change", (event) => sheet.classList.toggle("colored", event.target.checked));
$("surah").addEventListener("change", (event) => {
  const surah = surahs.find((surah) => surah.number === Number(event.target.value));
  go({ page: surah.page, surah: surah.number });
});

$("ayah").addEventListener("change", (event) => {
  const { value, dataset } = event.target;
  const surah = surahs.find((surah) => surah.number === Number(dataset.surah));
  if (value) go({ page: surah.ayah_pages[value - 1], ayah: `${surah.number}:${value}` });
  else go({ surah: surah.number });
});

/** Say what is wrong with the page that was typed, or that nothing is. */
function complain(text = "") {
  $("page").setAttribute("aria-invalid", Boolean(text));
  $("wrong").textContent = text;
}

function findPage() {
  // also in Arabic or Persian digits
  const text = $("page").value.trim().replace(/[٠-٩۰-۹]/g, (digit) => digit.charCodeAt(0) & 15);
  const page = /^\d+$/.test(text) ? Number(text) : 0;
  if (!text) {
    $("page").value = state.page;
    complain();
  } else if (page < 1 || page > PAGE_COUNT) complain(`Pages go from 1 to ${PAGE_COUNT}.`);
  else go({ page });
}
// the keyboard with numbers of an iPhone has no key for this, but it ends with a change
$("page").addEventListener("change", findPage);
$("find").addEventListener("submit", (event) => {
  event.preventDefault();
  $("page").select();
  findPage();
});
$("page").addEventListener("focus", (event) => event.target.select());

addEventListener("keydown", (event) => {
  if (event.target.matches("input, select") || event.metaKey || event.ctrlKey || event.altKey) return;
  // as in a book in Arabic, the next page is on the left
  if (event.key === "ArrowLeft") turn(1);
  else if (event.key === "ArrowRight") turn(-1);
  else if ("123".includes(event.key)) go({ mode: MODES[event.key - 1], ayah: state.ayah });
});

let touch = null;
sheet.addEventListener("touchstart", (event) => {
  touch = event.touches.length === 1 ? event.touches[0] : null;
}, { passive: true });
sheet.addEventListener("touchend", (event) => {
  if (!touch) return;
  const x = event.changedTouches[0].clientX - touch.clientX;
  const y = event.changedTouches[0].clientY - touch.clientY;
  if (Math.abs(x) > 60 && Math.abs(x) > 2 * Math.abs(y)) turn(x > 0 ? 1 : -1);
});

function readAddress() {
  const [page, mode, ayah] = location.hash.slice(1).split("/");
  state.page = Number(page) >= 1 && Number(page) <= PAGE_COUNT ? Math.floor(page) : 1;
  state.mode = MODES.includes(mode) ? mode : "words";
  state.ayah = /^\d+:\d+$/.test(ayah) ? ayah : null;
  show();
}
addEventListener("hashchange", readAddress);

loadSurahs().then((list) => {
  surahs = list;
  $("surah").append(
    ...list.map((surah) => make("option", { value: surah.number }, `${surah.number}. ${surah.name_english}`)),
  );
  updateControls();
}).catch(() => {});
readAddress();
