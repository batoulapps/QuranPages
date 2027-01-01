"""Compare the fonts made by build_fonts.py with the drawings they were made from.

Every line in data/words.json is set the way a browser would, using only the widths in
the font, and nothing is moved to fit. Then every point of every outline has to be where
it is in the drawing, the same places have to be filled, and the shapes under each word
have to be the ones in its text.

That is done with the fonts for websites. The ones for apps have to have exactly the same data.
"""

import argparse
import json
import math
from itertools import groupby
from multiprocessing import Pool
from typing import NamedTuple
from xml.etree import ElementTree

import match_words  # before numpy, because it limits numpy's threads
import render_words
import verify_lines
import verify_text
from pixels import PIXELS, fill, signed_area
from paths import CHECKS_DIR

import numpy as np
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from svgelements import CubicBezier, Matrix, Move
from svgelements import Path as SvgPath

FONTS_DIR = render_words.FONTS_DIR
APP_FONTS_DIR = render_words.APP_FONTS_DIR
EXCEPTIONS_FILE = CHECKS_DIR / "font_check" / "exceptions.json"

# all distances are in page units. A page is 345 wide and a dot is about 2.3
# fonts have whole numbers, which are 0.01 apart
TOLERANCE = 0.02
# every surah has the same basmala in the same place, which the drawings don't
BASMALA_REACH = 4.5
# and its shape is that of one surah
BASMALA_TOLERANCE = 0.06
# outlines smaller than this disappear when they are rounded, and can't be seen
SPECK = 0.05
# how many pixels an edge can be off by, of which there are 6 in a page unit
EDGE = 1


class Word(NamedTuple):
    line: int
    kind: str  # word, quarter, sajda, marker, title or basmala
    text: str
    contours: list  # [(all points, points along the curve)]


def percent(distance):
    """Return a distance as a percent of the width of a page, rounded up."""
    return f"{math.ceil(distance / 345 * 1_000_000) / 10_000:g}%"


def flatten(operations):
    """Return the contours of a recorded glyph."""
    steps = np.linspace(0, 1, 9)[1:, None]
    contours = []
    for operator, points in operations:
        points = [np.array(point, float) for point in points]
        if operator == "moveTo":
            contours.append(([points[0]], [points[0][None]]))
        elif operator == "lineTo":
            contours[-1][0].append(points[0])
            contours[-1][1].append(points[0][None])
        elif operator == "curveTo":
            start = contours[-1][1][-1][-1]
            first, second, end = points
            contours[-1][0].extend(points)
            contours[-1][1].append(
                (1 - steps) ** 3 * start
                + 3 * steps * (1 - steps) ** 2 * first
                + 3 * steps**2 * (1 - steps) * second
                + steps**3 * end
            )
        elif operator != "closePath":
            raise ValueError(f"unexpected {operator}")
    return [(np.array(points), np.vstack(curve)) for points, curve in contours]


def set_page(page_number, fonts):
    """Return every word of a page where a browser puts it."""
    layout = render_words.page_layout(page_number)
    lines = groupby(match_words.read_words(page_number), key=lambda word: word.line)
    words = []
    for number, on_line in lines:
        placed = []
        x = 0
        for word in on_line:
            font, glyphs, characters = fonts[word.font]
            # the ornaments aren't in the drawing, so verify_ornaments.py checks the numbers
            # that have them
            name = characters[ord(word.number or word.character)]
            size = render_words.EM / font["head"].unitsPerEm
            pen = RecordingPen()
            glyphs[name].draw(pen)
            x -= font["hmtx"][name][0] * size
            baseline = (
                layout.top + layout.line_height * (number - 1) + render_words.ASCENT
            )
            placed.append((word, x, baseline, size, flatten(pen.value)))
        start = layout.width / 2 - x / 2
        for word, x, baseline, size, contours in placed:
            contours = [
                tuple(points * (size, -size) + (start + x, baseline) for points in pair)
                for pair in contours
            ]
            words.append(Word(number, word.kind, word.text, contours))
    return words


def open_font(name):
    font = TTFont(FONTS_DIR / f"{name}.woff2")
    return font, font.getGlyphSet(), font.getBestCmap()


def edges(shapes):
    return np.array([[*s.min(axis=0), *s.max(axis=0)] for s in shapes]).reshape(-1, 4)


def distance(points, curve, drawn, limit):
    """Return the furthest that an outline of a font is from one of the drawing."""
    away = np.sqrt(((points[:, None] - drawn[None]) ** 2).sum(axis=2))
    furthest, from_drawing = away.min(axis=1).max(), away.min(axis=0)
    missing = drawn[from_drawing > limit]
    if not len(missing):
        return max(furthest, from_drawing.max())
    # fonts leave out points in the middle of a straight line
    start, end = curve, np.roll(curve, -1, axis=0)
    along = end - start
    length = np.maximum((along**2).sum(axis=1), 1e-12)
    at = ((missing[:, None] - start) * along).sum(axis=2) / length
    nearest = start + np.clip(at, 0, 1)[..., None] * along
    off = np.sqrt(((missing[:, None] - nearest) ** 2).sum(axis=2)).min(axis=1)
    found = from_drawing[from_drawing <= limit]
    return max(furthest, off.max(), found.max(initial=0))


def read_curves(filepath):
    """Return [(whether a path is filled by the evenodd rule, its curves)]."""
    paths = []

    def visit(node, matrix):
        if node.get("transform"):
            matrix = Matrix(node.get("transform")) * matrix
        if node.tag == verify_text.SVG + "path":
            operations = []
            for segment in SvgPath(node.get("d")):
                if isinstance(segment, CubicBezier):
                    name = "curveTo"
                    points = (segment.control1, segment.control2, segment.end)
                else:
                    name = "moveTo" if isinstance(segment, Move) else "lineTo"
                    points = (segment.end,)
                points = [matrix.point_in_matrix_space(point) for point in points]
                operations.append((name, [(point.x, point.y) for point in points]))
            curves = [curve for _, curve in flatten(operations)]
            paths.append((node.get("fill-rule") == "evenodd", curves))
        for child in node:
            visit(child, matrix)

    visit(ElementTree.parse(str(filepath)).getroot(), Matrix())
    return paths


def fill_drawing(paths, corner, shape):
    """Fill the drawing the way an SVG is, with the fill rule of each path."""
    ink = np.zeros(shape, bool)
    for is_evenodd, curves in paths:
        if is_evenodd:
            filled = np.zeros(shape, bool)
            for curve in curves:
                # only the pixels around it, because the others don't change
                places = curve * PIXELS - corner
                left, top = np.maximum(np.floor(places.min(axis=0)).astype(int) - 2, 0)
                right, bottom = np.ceil(places.max(axis=0)).astype(int) + 3
                window = filled[top:bottom, left:right]
                if window.size:
                    window ^= fill([curve], corner + (left, top), window.shape)
            ink |= filled
        else:
            ink |= fill(curves, corner, shape)
    return ink


def solid(pixels):
    """Return the pixels with others all around them, so not those along an edge."""
    size = 2 * EDGE + 1
    height, width = pixels.shape
    inside = np.ones((height - size + 1, width - size + 1), bool)
    for y in range(size):
        for x in range(size):
            inside &= pixels[y : y + inside.shape[0], x : x + inside.shape[1]]
    return inside


def compare_page(page_number, words, page, drawn, paths):
    """Return (problems, {line: words with other shapes}, furthest point)."""
    problems = []
    basmala_lines = {word.line for word in words if word.kind == "basmala"}
    shifts = {}
    drawn_edges = edges(drawn)
    for line in basmala_lines:
        [word] = [word for word in words if word.line == line]
        ours = edges([points for points, _ in word.contours])
        size = drawn_edges[:, 2:] - drawn_edges[:, :2]
        theirs = drawn_edges[(page["lines"] == line) & (size > SPECK).any(axis=1)]
        shift = theirs[:, 2:].max(axis=0) - ours[:, 2:].max(axis=0)
        apart = theirs[:, None] - ours[None] - np.tile(shift, 2)
        closest = np.abs(apart).max(axis=2).argmin(axis=1)
        shift += np.median(apart[np.arange(len(theirs)), closest], axis=0)[:2]
        if np.abs(shift).max() > BASMALA_REACH:
            problems.append(f"{page_number}:{line}: the basmala is in another place")
        shifts[line] = shift

    # pair up the outlines
    owners = np.full(len(drawn), -1)
    turns = np.zeros(len(drawn))
    furthest = 0
    for i, word in enumerate(words):
        shift = shifts.get(word.line, np.zeros(2))
        for points, curve in word.contours:
            points = points + shift
            off = np.abs(drawn_edges - edges([points])).max(axis=1)
            off[owners >= 0] = np.inf
            nearest = np.where(off <= BASMALA_TOLERANCE)[0]
            limit = BASMALA_TOLERANCE if word.line in shifts else TOLERANCE
            away = [distance(points, curve + shift, drawn[k], limit) for k in nearest]
            if not away or min(away) > limit:
                problems.append(
                    f"{page_number}:{word.line}: {word.text or word.kind} has an outline "
                    "that isn't in the drawing"
                )
                continue
            match = nearest[int(np.argmin(away))]
            owners[match] = i
            turns[match] = np.sign(signed_area(curve))
            if word.line not in shifts:
                furthest = max(furthest, min(away))
    left = (owners < 0) & (drawn_edges[:, 2:] - drawn_edges[:, :2] > SPECK).any(axis=1)
    for k in np.where(left)[0]:
        problems.append(
            f"{page_number}:{page['lines'][k]}: {page['names'][k]} is only in the drawing"
        )
    for k in np.where(owners >= 0)[0]:
        if words[owners[k]].line != page["lines"][k]:
            problems.append(f"{page_number}:{page['lines'][k]}: is on another line")

    # holes are only left open if they go the other way around
    is_forward = np.ones(len(drawn), bool)
    for k in range(len(drawn)):
        parent = page["parents"][k]
        while parent >= 0:  # what is in a hole isn't a hole
            is_forward[k] = not is_forward[k]
            parent = page["parents"][parent]
    seen = (owners >= 0) & (drawn_edges[:, 2:] - drawn_edges[:, :2] > SPECK).any(axis=1)
    for k in np.where(seen & ((turns > 0) != is_forward))[0]:
        problems.append(f"{page_number}:{page['lines'][k]}: a hole is filled")

    # what is filled
    layout = render_words.page_layout(page_number)
    corner = np.array([0, 0])
    shape = (round(layout.height * PIXELS), round(layout.width * PIXELS))
    drawing = fill_drawing(paths, corner, shape)
    ours = np.zeros(shape, bool)
    for word in words:
        curves = [c + shifts.get(word.line, 0) for _, c in word.contours]
        ours |= fill(curves, corner, shape)
    if solid(ours & ~drawing).any() or solid(drawing & ~ours).any():
        problems.append(f"{page_number}: a different part is filled")

    # the shapes of each word
    different = {}
    for line in sorted({word.line for word in words}):
        chosen = [
            i
            for i, word in enumerate(words)
            if word.line == line and word.kind not in ("marker", "title", "basmala")
        ]
        expected = verify_text.expected_line([words[i].text for i in chosen])
        differences = {}
        for i, counts in zip(chosen, expected):
            shapes = verify_text.count_shapes(page["names"][owners == i])
            difference = {
                kind: int(shapes[kind] - counts[kind])
                for kind in sorted(set(shapes) | set(counts))
                if shapes[kind] != counts[kind]
            }
            if difference:
                differences[words[i].text] = difference
        # one bar can cover several words, so it only has to be on the line
        if sum(d.get("sajda bar", 0) for d in differences.values()) == 0:
            for difference in differences.values():
                difference.pop("sajda bar", None)
        differences = {text: d for text, d in differences.items() if d}
        if differences:
            different[line] = differences
    return problems, different, furthest


def read_drawing(page_number):
    filepath = render_words.OUTPUT_DIR / f"{page_number:03}" / "page.svg"
    page = verify_text.recognise_page(page_number)
    drawn = [
        np.array(outline, float).reshape(-1, 2)
        for outline in verify_lines.read_outlines(filepath)
    ]
    return page, drawn, read_curves(filepath)


def check_page(page_number):
    page_fonts = render_words.fonts_of_page(page_number)
    fonts = {name: open_font(name) for name in page_fonts}
    words = set_page(page_number, fonts)
    return compare_page(page_number, words, *read_drawing(page_number))


def describe(differences):
    return ", ".join(
        f"{text} has {verify_text.describe(difference)}"
        for text, difference in differences.items()
    )


def read_tables(file):
    """Return {name: bytes} for everything in a font."""
    reader = TTFont(file).reader
    tables = {name: reader[name] for name in reader.keys()}
    # these four bytes are a checksum of the file, which is not the same in another format
    tables["head"] = tables["head"][:8] + tables["head"][12:]
    return tables


def compare_formats():
    """Return what is different in the fonts for apps."""
    names = {file.stem for file in FONTS_DIR.iterdir()}
    others = {file.stem for file in APP_FONTS_DIR.iterdir()}
    problems = [f"{name} is only there in one format" for name in names ^ others]
    for name in sorted(names & others):
        app_font = APP_FONTS_DIR / f"{name}.otf"
        if read_tables(FONTS_DIR / f"{name}.woff2") != read_tables(app_font):
            problems.append(f"{name}.otf isn't the same font as {name}.woff2")
    return problems


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    pages = range(1, verify_text.PAGE_COUNT + 1)
    with Pool() as pool:
        results = pool.map(check_page, pages, 2)

    known = json.loads(EXCEPTIONS_FILE.read_text(encoding="utf-8"))
    problems = []
    for page_number, (found, different, _) in zip(pages, results):
        problems += found
        for line, differences in different.items():
            key = f"{page_number}:{line}"
            if known.pop(key, {}).get("difference") != describe(differences):
                problems.append(f"{key}: {describe(differences)}")
    problems += [f"{key}: listed as an exception but now matches" for key in known]
    problems += compare_formats()
    for problem in problems:
        print(problem)
    if problems:
        raise SystemExit(1)
    furthest = max(result[2] for result in results)
    print(
        f"The fonts match the drawings on all {len(pages)} pages. No point is off "
        f"by more than {percent(furthest)} of the width of the page. The OTF files have the "
        f"same fonts as the WOFF2 files"
    )


if __name__ == "__main__":
    main()
