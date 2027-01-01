"""Compare every page in Chrome: with the fonts, as one SVG, and as one SVG per line.

Chrome opens the finished files as they are, and takes pictures of each page:

- the HTML page, which uses the fonts
- the SVG of the whole page
- the SVGs of its lines, each in the place that its viewBox says

The two pictures of SVGs have to be the same. The numbers in the fonts have an ornament, so
the HTML page is compared with another picture of the whole page, which has the SVG of that
ornament in the place that is saved for each ayah. All ink of one has to be next to ink of the
other. The fonts have basmalas in the same place
on every page and the drawings don't, so those are moved to where they are drawn first.

Needs Google Chrome. Set CHROME to its path if it isn't found.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import render_words
from PIL import Image

OUTPUT_DIR = render_words.OUTPUT_DIR
BROWSERS = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
]

PAGES_AT_ONCE = 4
ATTEMPTS = 3
WIDTH, HEIGHT = 690, 1040  # of the space for a page, in CSS pixels
FONT_SIZE = 36
UNIT = FONT_SIZE / render_words.EM  # CSS pixels in a page unit
SCALE = 2  # screen pixels in a CSS pixel
# the line of the title on the opening pages, which isn't in the cleaned drawings
TITLE_GAP = 0.6 * FONT_SIZE

# browsers move text to whole pixels, so that a page can be off by one
REACH = 2
# pixels darker than the first need some ink next to them in the other picture
DARK, LIGHT = 0.6, 0.3
# how much more or less ink there can be. Strokes that are too thick have 10% more
INK = 0.01
# how far a basmala can be from its place in the drawing, in page units
BASMALA_REACH = 4.5
# how much more or less ink a basmala can have. It is only one line, so it varies more
BASMALA_INK = 0.015
# how much the ink of 3 by 3 pixels can differ between the lines and the whole page, where
# 1 is all of it. Chrome smooths the edges of small and large SVGs differently, by up to 0.19
SAME = 0.25
# how dark the color of the drawings is. The text of the HTML pages is black
DRAWING_INK = (
    1 - Image.new("RGB", (1, 1), "#231f20").convert("L").getpixel((0, 0)) / 255
)

AROUND = [(y, x) for y in (-1, 0, 1) for x in (-1, 0, 1) if (y, x) != (0, 0)]


def find_browser():
    names = [os.environ["CHROME"]] if "CHROME" in os.environ else BROWSERS
    for name in names:
        if shutil.which(name):
            return shutil.which(name)
    return None


def run_browser(browser, source, picture, profile, width):
    """Take a picture of a page. Return what went wrong, or None."""
    command = [
        browser,
        "--headless=new",
        "--disable-gpu",
        "--no-first-run",
        "--hide-scrollbars",
        "--allow-file-access-from-files",
        "--virtual-time-budget=20000",
        f"--force-device-scale-factor={SCALE}",
        f"--user-data-dir={profile}",
        f"--window-size={width},{HEIGHT}",
        f"--screenshot={picture}",
        source.as_uri(),
    ]
    picture.unlink(missing_ok=True)
    try:
        result = subprocess.run(command, capture_output=True, timeout=180)
    except subprocess.TimeoutExpired:
        return "it took more than 3 minutes"
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    # when the computer is busy, Chrome can take too long to close and end with an error
    # after it took the picture. So what counts is that the whole picture was written
    output = result.stderr.decode(errors="replace").strip()
    written = re.search(r"^(\d+) bytes written to file", output, re.MULTILINE)
    if written and picture.is_file() and picture.stat().st_size == int(written[1]):
        return None
    return f"it ended with {result.returncode}: {output[-1000:]}"


def take_picture(browser, html, folder, name, width):
    """Return how dark every pixel of a page is, from 0 to 1."""
    source, picture = folder / f"{name}.html", folder / f"{name}.png"
    source.write_text(html, encoding="utf-8")
    # Chrome sometimes doesn't start when the computer is busy, so it starts over then.
    # That can't hide a difference, because there is no picture to compare yet
    for attempt in range(ATTEMPTS):
        time.sleep(5 * attempt)
        profile = folder / f"{name}-{attempt}"
        problem = run_browser(browser, source, picture, profile, width)
        if problem is None:
            break
        print(f"Chrome took no picture of {name}, {problem}", file=sys.stderr)
    else:
        raise SystemExit(f"Chrome took no picture of {name}, {problem}")
    with Image.open(picture) as image:
        pixels = 1 - np.asarray(image.convert("L")).astype(np.float32) / 255
    picture.unlink()
    return pixels


def view_box(file):
    start = file.read_text(encoding="utf-8")[:1000]
    return [float(x) for x in re.search('viewBox="([^"]*)"', start)[1].split()]


def drawing(page_number, files, boxes=()):
    """Return HTML that shows SVG files in their places on a page, and ornaments in boxes."""
    layout = render_words.page_layout(page_number)
    is_opening = page_number in render_words.positions.OPENING_PAGES
    top = layout.line_height * UNIT + TITLE_GAP if is_opening else 0
    images = ""
    places = [(file, view_box(file)) for file in files]
    places += [(OUTPUT_DIR / "ornaments" / "ayah.svg", box) for box in boxes]
    for file, (x, y, width, height) in places:
        images += f'<image href="{file.as_uri()}" x="{x}" y="{y}" '
        images += f'width="{width}" height="{height}"/>'
    return (
        f'<svg viewBox="0 0 {layout.width} {layout.height}" style="position:absolute;'
        f"overflow:visible;left:{(WIDTH - layout.width * UNIT) / 2}px;top:{top}px;"
        f'width:{layout.width * UNIT}px;height:{layout.height * UNIT}px">{images}</svg>'
    )


def ornament_boxes(page_number):
    """Return where the ornaments of a page go."""
    file = OUTPUT_DIR / f"{page_number:03}" / "page.json"
    page = json.loads(file.read_text(encoding="utf-8"))
    size = page["ornament_width"], page["ornament_height"]
    ayahs = [ayah for line in page["lines"] for ayah in line.get("ayahs", [])]
    markers = [ayah["marker"] for ayah in ayahs if "marker" in ayah]
    return [(m["ornament_x"], m["ornament_y"], *size) for m in markers]


def line_files(page_number, kind=None):
    """Return the files of the lines of a page, or only those of one kind."""
    kinds = [line["type"] for line in render_words.load_words()[page_number]["lines"]]
    if page_number in render_words.positions.OPENING_PAGES:
        kinds = kinds[1:]  # the title isn't in the cleaned drawings
    folder = OUTPUT_DIR / f"{page_number:03}"
    return [
        folder / f"{number}.svg"
        for number, found in enumerate(kinds, 1)
        if kind in (None, found)
    ]


def text(page_number, only):
    """Return the HTML page with or without its basmalas, in the same layout."""
    file = OUTPUT_DIR / f"{page_number:03}" / "page.html"
    html = file.read_text(encoding="utf-8")
    hidden = ".basmala" if only == "text" else ".line:not(.basmala)"
    # the title of the opening pages is only checked by verify_pages.py
    if only == "text" and page_number in render_words.positions.OPENING_PAGES:
        hidden += ", .title"
    base = f'<base href="{file.parent.as_uri()}/">'
    return html.replace("<head>", f"<head>{base}").replace(
        "</style>", f"{hidden} {{ visibility: hidden; }}</style>"
    )


def grow(pixels):
    """Return the darkest of each pixel and those around it."""
    padded = np.pad(pixels, 1)
    height, width = pixels.shape
    return np.max(
        [padded[y : y + height, x : x + width] for y in range(3) for x in range(3)],
        axis=0,
    )


def move(pixels, down, right):
    return np.roll(pixels, (down, right), (0, 1))


def align(ours, theirs, start=(0, 0)):
    """Return how far to move theirs, near start, so that it is most like ours."""
    places = [
        (start[0] + y, start[1] + x)
        for y in range(-REACH, REACH + 1)
        for x in range(-REACH, REACH + 1)
    ]
    return min(places, key=lambda place: np.abs(ours - move(theirs, *place)).sum())


def compare(ours, theirs):
    """Return (pixels without ink next to them, how much more ink ours has)."""
    missing = (ours > DARK) & (grow(theirs) < LIGHT)
    missing |= (theirs > DARK) & (grow(ours) < LIGHT)
    # the tip of a stroke can be one pixel that is just dark enough. Even a dot is 8 wide
    padded = np.pad(missing, 1)
    missing &= sum(move(padded, y, x)[1:-1, 1:-1].astype(int) for y, x in AROUND) > 0
    return int(missing.sum()), float(ours.sum() / max(theirs.sum(), 1) - 1)


def patches(ours, theirs):
    """Return the difference in ink of every patch of 3 by 3 pixels, from 0 to 1."""
    padded = np.pad(ours - theirs, 1)
    height, width = ours.shape
    total = sum(
        padded[y : y + height, x : x + width] for y in range(3) for x in range(3)
    )
    return np.abs(total) / 9


def basmala_rows(page_number):
    """Return the rows of pixels around each basmala of a page."""
    layout = render_words.page_layout(page_number)
    is_opening = page_number in render_words.positions.OPENING_PAGES
    rows = []
    for i, line in enumerate(render_words.load_words()[page_number]["lines"]):
        if line["type"] == "basmala":
            top = (layout.top + i * layout.line_height) * UNIT
            top += TITLE_GAP if is_opening else 0
            around = 0.3 * layout.line_height * UNIT
            low, high = top - around, top + layout.line_height * UNIT + around
            rows.append(slice(round(low * SCALE), round(high * SCALE)))
    return rows


def edges(pixels):
    y, x = np.nonzero(pixels > DARK)
    return np.array([y.max(), x.max()])


def place_basmalas(page_number, page, basmalas, drawn):
    """Return (the page with its basmalas where they are drawn, problem or None)."""
    problem = None
    for rows in basmala_rows(page_number):
        ours, theirs = basmalas[rows], drawn[rows]
        if ours.max() < DARK or theirs.max() < DARK:
            return page, "has no basmala"
        shift = edges(theirs) - edges(ours)
        if np.abs(shift).max() > BASMALA_REACH * UNIT * SCALE + 2:
            problem = "has a basmala in another place"
        alone = np.zeros_like(page)
        alone[rows] = ours
        alone = move(alone, *align(drawn, alone, shift.tolist()))
        missing, ink = compare(alone[rows], theirs)
        if missing:
            problem = f"has {missing} pixels of a basmala that are different"
        elif abs(ink) > BASMALA_INK:
            problem = f"has a basmala that is {ink:+.1%} blacker"
        page = 1 - (1 - page) * (1 - alone)
    return page, problem


def check_pages(browser, folder, pages):
    """Return [(page, problems, difference in ink, difference of the lines)]."""
    start = '<!DOCTYPE html><meta charset="utf-8"><body style="margin:0">'

    def take(name, show):
        html = start
        for i, n in enumerate(pages):
            place = f"position:absolute;top:0;left:{i * WIDTH}px;width:{WIDTH}px;"
            place += f"height:{HEIGHT}px;border:0;overflow:hidden"
            html += show(n, place)
        name, width = f"{pages[0]}-{name}", WIDTH * len(pages)
        pixels = take_picture(browser, html, folder, name, width)
        return np.split(pixels, len(pages), axis=1)

    def take_fonts(only):
        def show(n, place):
            file = folder / f"{only}{n}.html"
            file.write_text(text(n, only), encoding="utf-8")
            return f'<iframe scrolling="no" style="{place}" src="{file.name}"></iframe>'

        return take(f"{only}-fonts", show)

    def take_drawings(name, files, boxes=lambda n: ()):
        def show(n, place):
            return f'<div style="{place}">{drawing(n, files(n), boxes(n))}</div>'

        return [x / DRAWING_INK for x in take(name, show)]

    fonts = take_fonts("text")

    def whole_page(n):
        return [OUTPUT_DIR / f"{n:03}" / "page.svg"]

    wholes = take_drawings("page", whole_page)
    with_ornaments = take_drawings("ornaments", whole_page, ornament_boxes)
    lines = take_drawings("lines", line_files)
    if any(basmala_rows(n) for n in pages):
        basmalas = take_fonts("basmala")
        drawn = take_drawings("basmala", lambda n: line_files(n, "basmala"))

    results = []
    for i, n in enumerate(pages):
        problems = []
        ours, whole, with_ornament = fonts[i], wholes[i], with_ornaments[i]
        if min(ours.max(), whole.max(), lines[i].max()) < DARK:
            results.append((n, [f"{n:03} is empty"], 0, 0))
            continue
        ours = move(ours, *align(with_ornament, ours))
        if basmala_rows(n):
            ours, problem = place_basmalas(n, ours, basmalas[i], drawn[i])
            if problem:
                problems.append(f"{n:03}/page.html {problem}")
        missing, ink = compare(ours, with_ornament)
        if missing:
            problems.append(
                f"{n:03}/page.html has {missing} pixels unlike {n:03}/page.svg"
            )
        if abs(ink) > INK:
            problems.append(f"{n:03}/page.html is {ink:+.1%} blacker")
        difference = float(patches(lines[i], whole).max())
        if difference > SAME or compare(lines[i], whole)[0]:
            problems.append(
                f"the lines of {n:03} aren't like {n:03}/page.svg in a place"
            )
        results.append((n, problems, ink, difference))
    return results


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    browser = find_browser()
    if browser is None:
        raise SystemExit("Chrome wasn't found")
    pages = sorted(render_words.load_words())
    # pages with a basmala need more pictures
    groups = [[n for n in pages if bool(basmala_rows(n)) == has] for has in (0, 1)]
    jobs = [
        group[i : i + PAGES_AT_ONCE]
        for group in groups
        for i in range(0, len(group), PAGES_AT_ONCE)
    ]
    folder = Path(tempfile.mkdtemp())
    try:
        with ThreadPoolExecutor(5) as pool:
            results = list(
                pool.map(lambda job: check_pages(browser, folder, job), jobs)
            )
    finally:
        # Chrome can still be writing there
        shutil.rmtree(folder, ignore_errors=True)
    results = [result for found in results for result in found]
    problems = [x for _, found, _, _ in sorted(results) for x in found]
    for problem in problems:
        print(problem)
    if problems:
        raise SystemExit(1)
    furthest = max(abs(ink) for _, _, ink, _ in results)
    lines = max(difference for *_, difference in results)
    print(
        f"Chrome shows all {len(results)} web pages like the SVGs of the whole pages, "
        f"with nothing more than a pixel away from the other. The black area is the same "
        f"to within {furthest:.1%}. The SVGs of the lines look the same as those of the "
        f"pages, apart from up to {lines:.0%} of a pixel where Chrome smooths an edge"
    )


if __name__ == "__main__":
    main()
