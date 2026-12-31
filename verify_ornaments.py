"""Compare the ornaments with the files of the King Fahd Complex.

Those are the ones around the ayah numbers, and the frames around the surah titles.

They aren't in the finished pages, so their places are read from the Illustrator files, with
another PDF reader than build_fonts.py uses. There are two drawings of them. The filled one is
that of the Illustrator files, and the outlined one is that of the font of the Complex's text.

The SVGs are set in the box that is saved for every ayah:

- the filled one has to have the outline of the original, in the same place on the page
- the outlined one has to have the outlines of the font, and the same middle
- the box has to be on the line that is saved with it, around the number of that ayah

In the word fonts an ayah number is one character with the outlined ornament. It is set the
way a browser would, and then:

- it has to have the outlines of the number without an ornament, and be as wide.
  verify_fonts.py compares that number with the pages
- its other outlines have to be those of the font, with the size and middle of the original
- the number has to be inside of it, without touching it

Every ornament of the original has to be used once. On 19 pages the original ones are a little
narrower, and ours have the usual size. Those are stretched to that size around their middle
before they are compared.

The frames are compared in the same way, in the box that is saved for every title. The one on
page 564 is a little smaller. Every title has to fit in both frames without touching them, and
the frame in the font of the titles has to be that of the SVG.
"""

import argparse
import io
import json
import zipfile
from functools import cache
from itertools import groupby
from multiprocessing import Pool
from xml.etree import ElementTree

import read_ai
import read_text
import render_words
import verify_pages  # before numpy, because it limits numpy's threads
import match_words
import verify_fonts
import verify_text
from pixels import signed_area

import numpy as np
from fontTools.pens.basePen import BasePen
from fontTools.pens.recordingPen import RecordingPen
from fontTools.svgLib.path import parse_path
from fontTools.ttLib import TTFont

OUTPUT_DIR = render_words.OUTPUT_DIR

# The sizes of the ornaments in page units: the usual one, the one of the first two pages,
# and those of 18 pages and of page 567. Nothing else that is green has these sizes.
STANDARD_SIZE = np.array([17.195, 22.779])
SIZES = np.array([STANDARD_SIZE, (13.93, 18.451)])
NARROWER_SIZES = np.array([(16.01, 22.1), (17.075, 22.78)])
SIZE_TOLERANCE = 0.05
STANDARD_FRAME = np.array([331.889, 37.088])
SMALLER_FRAME = np.array([329.761, 36.851])
FRAME_CHARACTER = 0xE200
TOLERANCE = verify_fonts.TOLERANCE


def has_size(size, sizes):
    return (np.abs(sizes - size).max(axis=1) < SIZE_TOLERANCE).any()


def read_drawn(page_number):
    """Return the outlines of the ornaments in the original, as (points, curve).

    Also returns how many of them are stretched to the usual size.
    """
    corner = verify_pages.text_area(page_number)[1]
    paths = {}
    for shape, _ in verify_pages.read_original(read_ai.read_file(page_number)):
        if shape.fill == verify_pages.GREEN:
            paths.setdefault(shape.path, []).append(shape)
    drawn, stretched = [], 0
    for shapes in paths.values():
        # some have the number cut out of them, so only the outside is compared
        outside = max(shapes, key=lambda shape: np.ptp(shape.curve[:, 0]))
        size = np.ptp(outside.curve, axis=0)
        if has_size(size, SIZES):
            drawn.append((outside.points - corner, outside.curve - corner))
        elif has_size(size, NARROWER_SIZES):
            middle = (outside.curve.min(axis=0) + outside.curve.max(axis=0)) / 2
            drawn.append(
                tuple(
                    (points - middle) * STANDARD_SIZE / size + middle - corner
                    for points in (outside.points, outside.curve)
                )
            )
            stretched += 1
    return drawn, stretched


class CubicPen(BasePen):
    """Record a glyph, with the curves of TrueType fonts as those of the others."""

    def __init__(self, glyphs):
        super().__init__(glyphs)
        self.value = []

    def _moveTo(self, point):
        self.value.append(("moveTo", (point,)))

    def _lineTo(self, point):
        self.value.append(("lineTo", (point,)))

    def _curveToOne(self, *points):
        self.value.append(("curveTo", points))


def read_outlined():
    """Return the contours of the ornament in the text font, as wide as it is and around 0,0."""
    return read_character(0x06DD, STANDARD_SIZE[0])


@cache
def read_character(code, width):
    """Return the contours of a character in the text font, in a width and around 0,0."""
    read_ai.check_file(read_text.TEXT_FILE, read_text.TEXT_CHECKSUM)
    with zipfile.ZipFile(read_text.TEXT_FILE) as file:
        font = TTFont(io.BytesIO(file.read(read_text.FONT_NAME)))
    glyphs = font.getGlyphSet()
    pen = CubicPen(glyphs)
    glyphs[font.getBestCmap()[code]].draw(pen)
    contours = [curve * (1, -1) for _, curve in verify_fonts.flatten(pen.value)]
    low, high = bounds(contours)
    scale = width / (high - low)[0]
    return [(curve - (low + high) / 2) * scale for curve in contours]


def bounds(curves):
    points = np.vstack(curves)
    return points.min(axis=0), points.max(axis=0)


def match_outlines(ours, theirs):
    """Return the furthest that outlines are from others, or infinity if some are missing."""
    if len(ours) != len(theirs):
        return np.inf
    away = np.array(
        [
            [
                max(
                    verify_pages.distance_to_outline(a, b),
                    verify_pages.distance_to_outline(b, a),
                )
                for b in theirs
            ]
            for a in ours
        ]
    )
    if len(set(away.argmin(axis=1))) != len(theirs):
        return np.inf
    return away.min(axis=1).max()


def has_same_holes(ours, theirs):
    """Return whether outlines go around the same way as the others, or all the other way.

    That is what decides if a part inside of another one is a hole.
    """
    same = set()
    for curve in ours:
        closest = min(
            theirs, key=lambda other: verify_pages.distance_to_outline(curve, other)
        )
        same.add((signed_area(curve) > 0) == (signed_area(closest) > 0))
    return len(same) == 1


def set_numbers(page_number, font):
    """Return [(line, widths, contours with the ornament, and without it)] of a page."""
    layout = render_words.page_layout(page_number)
    font, glyphs, characters = font
    size = render_words.EM / font["head"].unitsPerEm

    def draw(character):
        name = characters[ord(character)]
        pen = RecordingPen()
        glyphs[name].draw(pen)
        contours = [curve for _, curve in verify_fonts.flatten(pen.value)]
        return font["hmtx"][name][0] * size, contours

    found = []
    words = match_words.read_words(page_number)
    for line, on_line in groupby(words, key=lambda word: word.line):
        on_line = list(on_line)
        if on_line[0].kind in ("title", "basmala"):
            continue
        baseline = layout.top + layout.line_height * (line - 1) + render_words.ASCENT
        x, placed = 0, []
        for word in on_line:
            width, contours = draw(word.character)
            x -= width
            if word.kind == "marker":
                plain_width, plain = draw(word.number)
                placed.append((x, (width, plain_width), contours, plain))
        start = layout.width / 2 - x / 2
        for x, widths, *both in placed:
            place = (start + x, baseline)
            both = [[c * (size, -size) + place for c in contours] for contours in both]
            found.append((line, widths, *both))
    return found


def compare_numbers(numbers, drawn):
    """Return (problems, furthest that an outline is from where it should be)."""
    problems, furthest = [], 0
    left = [bounds([curve]) for _, curve in drawn]
    for line, (width, plain_width), contours, plain in numbers:
        if width != plain_width:
            problems.append(f"line {line} has a number with another width")
        digits = [any(np.array_equal(c, p) for p in plain) for c in contours]
        around = [c for c, is_digit in zip(contours, digits) if not is_digit]
        if sum(digits) != len(plain) or not around:
            problems.append(f"line {line} has another number or no ornament")
            continue
        # the outside goes one way around and the holes in it the other way
        around.sort(key=lambda curve: -np.ptp(curve[:, 0]))
        turns = [signed_area(curve) > 0 for curve in around]
        if turns != [True] + [False] * (len(around) - 1):
            problems.append(f"line {line} has an ornament that isn't open")
            continue
        if any(verify_text.share_inside(p, around[1]) < 1 for p in plain):
            problems.append(f"line {line} has a number that touches its ornament")
        low, high = bounds(around)
        away = [np.abs((low + high - a - b) / 2).max() for a, b in left]
        if not away or min(away) > TOLERANCE:
            problems.append(f"line {line} has an ornament in another place")
            continue
        low, high = left.pop(int(np.argmin(away)))
        scale = (high - low)[0] / STANDARD_SIZE[0]
        expected = [c * scale + (low + high) / 2 for c in read_outlined()]
        off = match_outlines(around, expected)
        if off > TOLERANCE:
            problems.append(f"line {line} has an ornament with another outline")
            continue
        furthest = max(furthest, off)
    if left:
        problems.append(f"{len(left)} ornaments of the original are missing")
    return problems, furthest


@cache
def read_svg(name):
    """Return (the size of the box of an SVG, its contours in that box)."""
    part = "frame" if name.startswith("surah") else "ornament"
    root = ElementTree.parse(OUTPUT_DIR / "ornaments" / f"{name}.svg").getroot()
    [inside] = root
    [path] = inside
    if (
        inside.get("id") != part
        or inside.get("viewBox") != root.get("viewBox")
        or set(path.keys()) != {"d"}
        or not root.get("viewBox").startswith("0 0 ")
    ):
        raise ValueError(f"{name}.svg is built in another way")
    pen = RecordingPen()
    parse_path(path.get("d"), pen)
    contours = [curve for _, curve in verify_fonts.flatten(pen.value)]
    size = np.array(root.get("viewBox").split()[2:], float)
    low, high = bounds(contours)
    if (low < -TOLERANCE).any() or (high > size + TOLERANCE).any():
        raise ValueError(f"{name}.svg is cut off")
    return size, contours


def read_ayahs(page_number):
    """Return the ayahs that end on a page, with the box of their ornament."""
    file = OUTPUT_DIR / f"{page_number:03}" / "page.json"
    page = json.loads(file.read_text(encoding="utf-8"))
    size = {"width": page["ornament_width"], "height": page["ornament_height"]}
    found = []
    for line in page["lines"]:
        for ayah in line.get("ayahs", []):
            if "marker" not in ayah:
                continue
            marker = ayah["marker"]
            corner = {"x": marker["ornament_x"], "y": marker["ornament_y"]}
            found.append(
                {
                    "name": f"{ayah['surah']}:{ayah['number']}",
                    "line": line["svg"],
                    "x": marker["x"],
                    "y": marker["y"],
                    "ornament": corner | size,
                }
            )
    return found


def check_boxes(ayahs, drawn):
    """Compare the SVGs with the original, in the box that is saved for every ayah."""
    problems, furthest = [], 0
    left = [curve for _, curve in drawn]
    size, [filled] = read_svg("ayah-filled")
    for ayah in ayahs:
        name = ayah["name"]
        corner, box = (
            np.array([ayah["ornament"][k] for k in keys])
            for keys in (("x", "y"), ("width", "height"))
        )
        ours = filled * (box / size).min() + corner
        away = [
            (
                match_outlines([ours], [curve])
                if np.abs(ours.min(axis=0) - curve.min(axis=0)).max() < 1
                else np.inf
            )
            for curve in left
        ]
        if not away or min(away) > TOLERANCE:
            problems.append(f"{name} has an ornament that isn't in the original")
            continue
        furthest = max(furthest, min(away))
        left.pop(int(np.argmin(away)))

        view_box, line = verify_pages.read_rendered(OUTPUT_DIR / ayah["line"])
        x, y, width, height = view_box
        if (corner < (x, y)).any() or (corner + box > (x + width, y + height)).any():
            problems.append(f"{name} has an ornament that is cut off in its line")
        inside = [
            shape.curve
            for shape in line
            if (shape.curve.min(axis=0) > corner).all()
            and (shape.curve.max(axis=0) < corner + box).all()
        ]
        middle = sum(bounds(inside)) / 2 if inside else np.inf
        if np.abs(middle - np.array([ayah["x"], ayah["y"]])).max() > 0.03:
            problems.append(f"{name} has an ornament that isn't around its number")
    if left:
        problems.append(f"{len(left)} ornaments of the original are missing")
    return problems, furthest


def check_outlined():
    """Return how far the outlined SVG is from the font of the text."""
    size, contours = read_svg("ayah")
    if (size != read_svg("ayah-filled")[0]).any():
        raise ValueError("the SVGs of the ornaments have different boxes")
    away = match_outlines(contours, [c + size / 2 for c in read_outlined()])
    if away > TOLERANCE:
        raise ValueError("ayah.svg isn't the ornament of the text font")
    return away


# --- the frames of the titles --------------------------------------------------------


def read_drawn_frames(page_number):
    """Return the outlines of each frame in the original, in the usual size."""
    corner = verify_pages.text_area(page_number)[1]
    paths = {}
    for shape, _ in verify_pages.read_original(read_ai.read_file(page_number)):
        if shape.fill == verify_pages.GREEN:
            paths.setdefault(shape.path, []).append(shape.curve - corner)
    frames = []
    for curves in paths.values():
        low, high = bounds(curves)
        if has_size(high - low, STANDARD_FRAME[None]):
            frames.append(curves)
        elif has_size(high - low, SMALLER_FRAME[None]):
            middle, scale = (low + high) / 2, STANDARD_FRAME / (high - low)
            frames.append([(curve - middle) * scale + middle for curve in curves])
    return frames


def find_opening(contours):
    """Return the contour of a frame that is the closest one around its middle."""
    low, high = bounds(contours)
    middle = (low + high)[None] / 2
    around = [c for c in contours if verify_text.share_inside(middle, c) == 1]
    return min(around, key=lambda curve: np.ptp(curve, axis=0).prod())


def is_drawn_at(points, contours):
    """Return whether any of the points is on a part of a drawing that is filled."""
    inside = np.zeros(len(points), bool)
    x, y = points[:, :1], points[:, 1:]
    for curve in contours:
        (from_x, from_y), (to_x, to_y) = curve.T, np.roll(curve, -1, axis=0).T
        crosses = (from_y > y) != (to_y > y)
        with np.errstate(all="ignore"):
            at = (to_x - from_x) * (y - from_y) / (to_y - from_y) + from_x
        inside ^= (crosses & (x < at)).sum(axis=1) % 2 == 1
    return inside.any()


def touches(first, second):
    """Return whether two drawings have a part in common."""
    return is_drawn_at(np.vstack(first), second) or is_drawn_at(
        np.vstack(second), first
    )


def read_titles(page_number):
    """Return the lines of a page that are a title, apart from those in its border."""
    file = OUTPUT_DIR / f"{page_number:03}" / "page.json"
    lines = json.loads(file.read_text(encoding="utf-8"))["lines"]
    return [line for line in lines if line["type"] == "title" and line["svg"]]


def check_frames(titles, drawn):
    """Compare the frames with the original, in the place that is saved for every title."""
    problems, furthest, left = [], 0, list(drawn)
    drawings = [read_svg(name)[1] for name in ("surah-filled", "surah")]
    for line in titles:
        name, corner = line["svg"], np.array([line["frame_x"], line["frame_y"]])
        away = [match_outlines([c + corner for c in drawings[0]], d) for d in left]
        if not away or min(away) > TOLERANCE:
            problems.append(f"{name} has a frame that isn't in the original")
            continue
        furthest = max(furthest, min(away))
        left.pop(int(np.argmin(away)))
        shapes = verify_pages.read_rendered(OUTPUT_DIR / name)[1]
        title = [shape.curve for shape in shapes]
        for contours in drawings:
            if touches(title, [c + corner for c in contours]):
                problems.append(f"{name} touches its frame")
    if left:
        problems.append(f"{len(left)} frames of the original are missing")
    return problems, furthest


def read_font_frame():
    """Return the contours of the frame in the font of the titles, around the middle of a line."""
    font, glyphs, characters = verify_fonts.open_font("QuranPages-Headings")
    name = characters[FRAME_CHARACTER]
    pen = RecordingPen()
    glyphs[name].draw(pen)
    size = render_words.EM / font["head"].unitsPerEm
    line = render_words.page_layout(3).line_height
    # from the start of the character on the baseline
    middle = (font["hmtx"][name][0] * size / 2, line / 2 - render_words.ASCENT)
    return [c * (size, -size) - middle for _, c in verify_fonts.flatten(pen.value)]


def check_outlined_frame(from_font):
    """Return how far the outlined frame is from the font of the text, as SVG and character."""
    size, contours = read_svg("surah")
    if (size != read_svg("surah-filled")[0]).any():
        raise ValueError("the SVGs of the frames have different boxes")
    # the outside goes one way around and its opening the other way, so that it is open
    for name in ("surah-filled", "surah"):
        inside = read_svg(name)[1]
        outside = max(inside, key=lambda curve: np.ptp(curve[:, 0]))
        if (signed_area(outside) > 0) == (signed_area(find_opening(inside)) > 0):
            raise ValueError(f"{name}.svg isn't open")
    expected = read_character(0x0600, STANDARD_FRAME[0])
    contours = [c - size / 2 for c in contours]
    away = match_outlines(contours, expected)
    if away > TOLERANCE:
        raise ValueError("surah.svg isn't the frame of the text font")
    in_font = match_outlines(from_font, expected)
    if in_font > TOLERANCE:
        raise ValueError("the font of the titles has another frame")
    if not all(has_same_holes(c, expected) for c in (contours, from_font)):
        raise ValueError("a frame has other holes than in the text font")
    return max(away, in_font)


def check_page(page_number):
    font = verify_fonts.open_font(render_words.load_words()[page_number]["font"])
    numbers = set_numbers(page_number, font)
    drawn, stretched = read_drawn(page_number)
    problems, furthest = compare_numbers(numbers, drawn)
    more_problems, further = check_boxes(read_ayahs(page_number), drawn)
    problems += [f"SVG: {problem}" for problem in more_problems]
    titles = read_titles(page_number)
    more_problems, off = check_frames(titles, read_drawn_frames(page_number))
    problems += more_problems
    furthest = max(furthest, further, off)
    return problems, furthest, len(numbers), stretched, len(titles)


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    pages = range(1, verify_pages.PAGE_COUNT + 1)
    read_ai.check_file()
    outlined = max(check_outlined(), check_outlined_frame(read_font_frame()))
    with Pool() as pool:
        results = pool.map(check_page, pages, 2)
    problems = [(n, p) for n, result in zip(pages, results) for p in result[0]]
    for page_number, problem in problems:
        print(f"page {page_number:03}: {problem}")
    if problems:
        raise SystemExit(1)
    furthest = max(outlined, *(result[1] for result in results))
    print(
        f"The ornaments of all {sum(result[2] for result in results):,} ayah numbers "
        f"are in the places of the original pages, in the fonts and as SVGs. The filled "
        f"one is that of the pages, and the outlined one that of the text font. The same "
        f"is so for the frames of {sum(result[4] for result in results)} surah titles, and "
        f"every title fits in them. None is "
        f"off by more than {verify_fonts.percent(furthest)} of the width of the page. "
        f"{sum(result[3] for result in results)} of them are a little narrower on the "
        f"pages, and were stretched to the usual size to compare them"
    )


if __name__ == "__main__":
    main()
