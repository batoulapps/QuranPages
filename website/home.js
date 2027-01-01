import { draw, findPage, loadPage, loadSurahs, pageLayout } from "./quran-page.js";

const $ = (id) => document.getElementById(id);
const PITCH = 35.867; // the height of a line, in the units of a page

/** Draw a page in a sheet, or only the lines from one to another. */
async function place(sheet, page, mode, [first, last] = [1, 15], isWanted = () => true) {
  const drawn = await draw(page, mode);
  if (!isWanted()) return;
  if (page <= 2) {
    // these pages are small and square, so the sheet is as wide as they are
    drawn.style.setProperty("--part", 1);
    drawn.querySelector(".above")?.remove(); // the title isn't in the SVGs
  } else {
    const { top, width } = pageLayout(page);
    const start = first === 1 ? 0 : top + (first - 1) * PITCH;
    sheet.style.aspectRatio = `${width} / ${top + last * PITCH + 6 - start}`;
    drawn.style.inset = `calc(-100cqw * ${start / width}) 0 auto`;
    const lines = mode === "words" ? drawn.children : drawn.querySelectorAll("[data-line]");
    [...lines].forEach((line, i) => {
      const number = line.dataset.line ?? i + 1;
      if (number < first || number > last) line.style.visibility = "hidden";
    });
  }
  drawn.setAttribute("role", "img");
  drawn.setAttribute("aria-label", `Page ${page} of the mushaf`);
  sheet.replaceChildren(drawn);
}

/** Start an example when it is almost on the screen, because its files are large. */
function whenNear(sheet, start) {
  const watcher = new IntersectionObserver((entries) => {
    if (!entries.some((entry) => entry.isIntersecting)) return;
    watcher.disconnect();
    start().catch((error) => {
      console.error(error);
      const message = document.createElement("p");
      message.textContent = "This example didn't load. Check your connection and reload the page.";
      sheet.replaceChildren(message);
    });
  }, { rootMargin: "500px" });
  watcher.observe(sheet);
}

// --- the formats -------------------------------------------------------------------

for (const mode of ["page", "lines", "words"]) {
  whenNear($(`format-${mode}`), () => place($(`format-${mode}`), 1, mode));
}

// --- find an ayah ------------------------------------------------------------------

/** Return the page of an ayah and its lines on it. */
async function findAyah(ayah) {
  const page = await findPage(ayah);
  if (!page) return null;
  const lines = (await loadPage(page)).lines
    .filter((line) => line.ayahs?.some((part) => `${part.surah}:${part.number}` === ayah))
    .map((line) => line.number);
  return { page, first: lines[0], last: lines.at(-1) };
}

let looking = 0;
async function showAyah(ayah) {
  const turn = ++looking;
  const sheet = $("ayah-stage");
  const [found, surahs] = await Promise.all([findAyah(ayah), loadSurahs()]);
  if (turn !== looking) return; // another ayah was asked for in the meantime
  $("ayah").setAttribute("aria-invalid", !found);
  if (!found) {
    $("found").textContent = "There is no such ayah. Enter the surah and ayah number, such as 18:10.";
    return;
  }
  const { page, first, last } = found;
  if (sheet.dataset.page !== String(page) || first < sheet.dataset.first || last > sheet.dataset.last) {
    // at least 9 lines, so that the picture doesn't change its size much
    const start = Math.max(1, Math.min(first - 1, 15 - 8));
    const end = Math.min(15, Math.max(last + 1, start + 8));
    await place(sheet, page, "words", [start, end], () => turn === looking);
    if (turn !== looking) return;
    Object.assign(sheet.dataset, { page, first: start, last: end });
    sheet.classList.toggle("small", page <= 2);
    if (page <= 2) sheet.style.aspectRatio = "";
  }
  for (const node of sheet.querySelectorAll("[data-ayah]")) {
    node.classList.toggle("chosen", node.dataset.ayah === ayah);
  }
  const name = surahs.find(({ number }) => number === Number(ayah.split(":")[0])).name_english;
  const lines = first === last ? `line ${first}` : `lines ${first} to ${last}`;
  $("found").textContent = `${name} ${ayah} is on page ${page}, ${lines}.`;
}
$("find").addEventListener("submit", (event) => {
  event.preventDefault();
  const numbers = $("ayah").value.match(/\d+/g) ?? [];
  showAyah(numbers.map(Number).join(":")).catch(() => {
    $("found").textContent = "This page didn't load. Check your connection and try again.";
  });
});
$("ayah-stage").addEventListener("click", (event) => {
  const { ayah } = event.target.closest("[data-ayah]")?.dataset ?? {};
  if (!ayah) return;
  $("ayah").value = ayah;
  showAyah(ayah);
});
whenNear($("ayah-stage"), async () => {
  if (!looking) await showAyah("2:255"); // unless the reader was faster
});

// --- memorize ----------------------------------------------------------------------

const hidden = () => $("memorize-stage").querySelectorAll('[data-kind="word"]:not(.shown)');
function updateHidden() {
  $("next-word").disabled = !hidden().length;
}
whenNear($("memorize-stage"), async () => {
  await place($("memorize-stage"), 604, "words", [1, 9]);
  // some are shown already, so that it is clear what the others are
  [...hidden()].slice(0, 6).forEach((word) => word.classList.add("shown"));
  updateHidden();
});
$("memorize-stage").addEventListener("click", (event) => {
  event.target.closest('[data-kind="word"]')?.classList.toggle("shown");
  updateHidden();
});
$("next-word").addEventListener("click", () => {
  [...hidden()].find((word) => word.parentNode.style.visibility !== "hidden")?.classList.add("shown");
  updateHidden();
});
$("hide-words").addEventListener("click", () => {
  for (const word of $("memorize-stage").querySelectorAll(".shown")) word.classList.remove("shown");
  updateHidden();
});

// --- one line at a time ------------------------------------------------------------

function showLine(number) {
  $("line").value = number;
  for (const line of $("line-stage").querySelectorAll(".line, .ornament-line")) {
    line.classList.toggle("faded", Number(line.dataset.line) !== Number(number));
  }
}
whenNear($("line-stage"), async () => {
  await place($("line-stage"), 440, "lines", [1, 10]);
  showLine($("line").value);
});
$("line").addEventListener("input", (event) => showLine(event.target.value));
$("line-stage").addEventListener("click", (event) => {
  const line = event.target.closest(".line, .area");
  if (line) showLine(line.dataset.line);
});

// --- ornaments ---------------------------------------------------------------------

/** Show the page or a line, in the same way as the code next to it. */
async function showOrnaments() {
  const pressed = (id) => $(id).querySelector('[aria-pressed="true"]').value;
  const isLine = pressed("ornament-part") === "line";
  const drawing = pressed("ornament-drawing");
  // the filled one is behind the number, so it has a lighter color
  const color = pressed("ornament-colors").split(" ")[drawing === "filled" ? 1 : 0];
  // the third line of the page, and the viewBox of its SVG
  const [file, y, height] = isLine ? ["050/3.svg", 79, 50] : ["050/page.svg", 0, 550];
  $("ornament-box").textContent = `0 ${y} 345 ${height}`;
  $("ornament-image").textContent =
    `href="output/${file}"${isLine ? ` y="${y}"` : ""} width="345" height="${height}"`;
  $("ornament-line").textContent = isLine ? `    if (line.number !== 3) continue;\n` : "";
  $("ornament-color").textContent = color;
  const ending = drawing === "filled" ? "-filled" : "";
  $("ornament-file").textContent = `ayah${ending}`;
  $("frame-file").textContent = `surah${ending}`;

  const data = await loadPage(50);
  const add = (parent, name, attributes) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", name);
    for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
    parent.prepend(node);
    return node;
  };
  const stage = $("ornament-stage");
  if (stage.dataset.file !== file) {
    stage.dataset.file = file;
    stage.replaceChildren();
    const svg = add(stage, "svg", {
      viewBox: `0 ${y} 345 ${height}`,
      role: "img",
      "aria-label": isLine ? "Line 3 of page 50" : "Page 50 of the mushaf",
    });
    add(svg, "image", { href: `output/${file}`, y, width: 345, height });
    for (const line of data.lines) {
      if (isLine && line.number !== 3) continue;
      if (line.frame_x) {
        const { frame_x: x, frame_y: y } = line;
        add(svg, "use", { class: "title-frame", x, y, width: 331.89, height: 37.09 });
      }
      for (const { marker } of line.ayahs ?? []) {
        if (!marker) continue; // the ayah goes on with the next line
        add(svg, "use", {
          x: marker.ornament_x,
          y: marker.ornament_y,
          width: data.ornament_width,
          height: data.ornament_height,
        });
      }
    }
  }
  for (const use of stage.querySelectorAll("use")) {
    const file = use.matches(".title-frame") ? `surah${ending}.svg#frame` : `ayah${ending}.svg#ornament`;
    use.setAttribute("href", `output/ornaments/${file}`);
    use.setAttribute("fill", color);
  }
}
for (const id of ["ornament-part", "ornament-drawing", "ornament-colors"]) {
  $(id).addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    for (const other of $(id).children) other.setAttribute("aria-pressed", other === button);
    showOrnaments().catch(console.error);
  });
}
whenNear($("ornament-stage"), showOrnaments);

// --- different screens -------------------------------------------------------------

function showScreen() {
  const ratio = Number($("screen-ratio").value);
  $("screen-shape").textContent = `9:${ratio}`;
  const drawing = $("screen-stage").querySelector("svg");
  if (!drawing) return;
  const isStretched = $("screen-mode").querySelector('[aria-pressed="true"]').value === "stretched";
  const height = (345 * ratio) / 9;
  const space = isStretched ? 0 : (height - 550) / 14;
  drawing.style.aspectRatio = `9 / ${ratio}`;
  drawing.setAttribute("viewBox", `0 0 345 ${isStretched ? 550 : height}`);
  drawing.setAttribute("preserveAspectRatio", isStretched ? "none" : "xMidYMid");
  for (const node of drawing.querySelectorAll("[data-line]")) {
    node.setAttribute("transform", `translate(0 ${(node.dataset.line - 1) * space})`);
  }
}
$("screen-ratio").addEventListener("input", showScreen);
$("screen-mode").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  for (const other of $("screen-mode").children) other.setAttribute("aria-pressed", other === button);
  showScreen();
});
showScreen();
whenNear($("screen-stage"), async () => {
  const drawing = await draw(3, "lines");
  drawing.setAttribute("role", "img");
  drawing.setAttribute("aria-label", "Page 3 of the mushaf, on a screen of another shape");
  $("screen-stage").replaceChildren(drawing);
  showScreen();
});

// --- colors ------------------------------------------------------------------------

function showColors(button) {
  const [text, paper, ornament] = button.value.split(" ");
  for (const other of $("themes").children) other.setAttribute("aria-pressed", other === button);
  Object.assign($("color-stage").style, { color: text, background: paper });
  $("color-stage").style.setProperty("--ornament", ornament);
  $("around").textContent = ornament;
  $("ink").textContent = text;
  $("paper").textContent = paper;
}
$("themes").addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (button) showColors(button);
});
showColors($("themes").querySelector('[aria-pressed="true"]'));
whenNear($("color-stage"), async () => {
  await place($("color-stage"), 2, "page");
  for (const use of $("color-stage").querySelectorAll("use")) {
    use.setAttribute("href", "output/ornaments/ayah-filled.svg#ornament");
  }
});
