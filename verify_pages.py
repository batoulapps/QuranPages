"""Check the cleaned pages in output/ against the Illustrator files.

Every other check starts from the cleaned pages, so this is the one that ties them all to
the original files. It reads those with another PDF reader than optimize.py does, and goes
by the color and the place of a shape instead of by its layer:

- everything black in the area of the text has to be in the cleaned page, once, in the
  same place and with the same outline, and nothing else can be in there
- everything black that was removed has to be outside of that area, in the margins
- nothing in the original can cover the text or cut a part of it off
- the same places have to be filled in the original, the cleaned page and the lines
"""

import argparse
import io
from collections import Counter
from multiprocessing import Pool
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree

import read_ai
import render_words
import read_text
import verify_fonts  # before numpy, because it limits numpy's threads
from pixels import PIXELS

import numpy as np
import pypdf
from fontTools.pens.recordingPen import RecordingPen
from pypdf.generic import ContentStream
from svgelements import CubicBezier, Matrix, Move
from svgelements import Path as SvgPath

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "output"
PAGE_COUNT = 604
SVG = "{http://www.w3.org/2000/svg}"

BLACK, WHITE, GREEN = "#231f20", "#ffffff", "#bfe8c1"
# the names of the colors, by their amounts of cyan, magenta, yellow and black
CMYK = {(0, 0, 0, 1): BLACK, (0, 0, 0, 0): WHITE, (0.25, 0, 0.25, 0): GREEN}
# from the units of the originals, which go up from the bottom, to page units
UNIT, PAGE_HEIGHT = 4 / 3, 547.086
# page units, of which there are 345 on the width of a page
# optimize.py rounds the numbers in a file
TOLERANCE = 0.06
CLIP_TOLERANCE = 0.02

# The area of the text: its size, and where its corner is in the original
OPENING_SIZE, OPENING_CORNER = (235, 235), (136, 247.448)
STANDARD_SIZE, EVEN_CORNER, ODD_CORNER = (345, 550), (115, 89.448), (55, 89.448)


class Shape(NamedTuple):
    fill: str
    path: int  # which path of the file it is in, in the order they are drawn
    points: np.ndarray  # everything that is in the file, in page units
    curve: np.ndarray  # points along the outline
    clips: tuple  # (low, high) corners of what is shown of it


def text_area(page_number):
    """Return the size of the text area, and its corner in the original."""
    if page_number in read_text.OPENING_PAGES:
        return np.array(OPENING_SIZE), np.array(OPENING_CORNER)
    corner = ODD_CORNER if page_number % 2 else EVEN_CORNER
    return np.array(STANDARD_SIZE), np.array(corner)


def read_path(d, matrix):
    """Return [(points, curve)] for the outlines of a path."""
    operations = []
    for segment in SvgPath(d):
        if isinstance(segment, CubicBezier):
            name = "curveTo"
            points = (segment.control1, segment.control2, segment.end)
        else:
            name = "moveTo" if isinstance(segment, Move) else "lineTo"
            points = (segment.end,)
        points = [matrix.point_in_matrix_space(point) for point in points]
        operations.append((name, [(point.x, point.y) for point in points]))
    return verify_fonts.flatten(operations)


def combine(first, second):
    """Return the PDF matrix that does the first and then the second."""
    return np.vstack([first[:2] @ second[:2], first[2] @ second[:2] + second[2]])


def to_page(matrix, points):
    """Return points of a PDF in page units, after moving them by a PDF matrix."""
    points = np.array(points, float).reshape(-1, 2)
    points = points @ matrix[:2] + matrix[2]
    return (points * (1, -1) + (0, PAGE_HEIGHT)) * UNIT


def read_clip(points):
    """Return the corners of a clip path, which has to be a rectangle."""
    low, high = points.min(axis=0), points.max(axis=0)
    if np.minimum(points - low, high - points).max() > CLIP_TOLERANCE:
        raise ValueError("a clip path isn't a rectangle")
    return low, high


def read_color(operator, amounts, space):
    """Return the name of a color, from how a PDF sets it."""
    if operator == "k":
        ink = amounts
    elif operator == "g":
        ink = (0, 0, 0, 1 - amounts[0])
    else:
        # a spot color, which is mixed from the usual ones in steps from 0 to 1
        kind, _, base, mix = (part.get_object() for part in space)
        if (kind, base) != ("/Separation", "/DeviceCMYK") or mix["/FunctionType"] != 2:
            raise ValueError(f"unexpected color space {kind}")
        low, high = np.array(mix["/C0"], float), np.array(mix["/C1"], float)
        ink = low + amounts[0] ** float(mix["/N"]) * (high - low)
    ink = tuple(round(float(amount), 4) for amount in ink)
    if ink not in CMYK:
        raise ValueError(f"unexpected color {ink}")
    return CMYK[ink]


def check_opaque(state):
    # black that darkens what is under it is still black
    if (
        state.get("/BM", "/Normal") not in ("/Normal", "/Darken")
        or (state.get("/ca", 1), state.get("/CA", 1)) != (1, 1)
        or state.get("/SMask", "/None") != "/None"
    ):
        raise ValueError("something isn't opaque")


def read_original(content):
    """Return [(shape, fill rule)] for an Illustrator file, in page units.

    Anything that isn't known to be harmless is an error, so nothing is skipped quietly.
    """
    reader = pypdf.PdfReader(io.BytesIO(content), strict=True)
    [page] = reader.pages
    if [float(side) for side in page.mediabox] != [0, 0, 382.677, PAGE_HEIGHT]:
        raise ValueError("the original has another size")
    if "/Annots" in page or page.get("/Rotate", 0):
        raise ValueError("the original has notes or is turned")
    if reader.root_object["/OCProperties"]["/D"].get("/OFF"):
        raise ValueError("the original has a hidden layer")
    shapes = []
    path_count = 0

    def visit(stream, resources, matrix, clips):
        nonlocal path_count
        color = space = None
        saved, path, is_clip = [], [], False

        def named(kind, name):
            return resources[kind][name].get_object()

        def add(operator, *points):
            path.append((operator, to_page(matrix, points)))

        def finish():
            nonlocal path, clips, is_clip
            outlines = verify_fonts.flatten(path)
            if is_clip:
                [(points, _)] = outlines
                clips = (*clips, read_clip(points))
            path, is_clip = [], False
            return outlines

        def fill_path(outlines, rule):
            nonlocal path_count
            if color is None:
                raise ValueError("a shape has no color")
            for points, curve in outlines:
                # page 272 has a starting point that nothing is drawn from
                if len(points) > 1:
                    shape = Shape(color, path_count, points, curve, clips)
                    shapes.append((shape, rule))
            path_count += 1

        for given, operator in stream.operations:
            operator = operator.decode()
            if operator == "q":
                saved.append((matrix, clips, color, space))
            elif operator == "Q":
                matrix, clips, color, space = saved.pop()
            elif operator == "cm":
                matrix = combine(np.array(given, float).reshape(3, 2), matrix)
            elif operator in ("m", "l"):
                add("moveTo" if operator == "m" else "lineTo", given)
                last = given
            elif operator in ("c", "v", "y"):
                if operator == "v":
                    given = [*last, *given]
                elif operator == "y":
                    given = [*given, *given[2:]]
                add("curveTo", given)
                last = given[4:]
            elif operator == "re":
                x, y, width, height = map(float, given)
                add("moveTo", (x, y))
                for corner in ((width, 0), (width, height), (0, height)):
                    add("lineTo", (x + corner[0], y + corner[1]))
            elif operator == "W":
                is_clip = True
            elif operator == "n":
                finish()
            elif operator in ("f", "f*"):
                fill_path(finish(), "evenodd" if operator == "f*" else "nonzero")
            elif operator == "cs":
                space = named("/ColorSpace", given[0])
            elif operator in ("k", "g", "scn"):
                color = read_color(operator, [float(n) for n in given], space)
            elif operator == "gs":
                check_opaque(named("/ExtGState", given[0]))
            elif operator == "Do":
                item = named("/XObject", given[0])
                if item["/Subtype"] == "/Image":
                    # page 7 has 8 of these, which are thinner than a hair. They count as
                    # something white, so they can't be over the text.
                    corners = to_page(matrix, [(0, 0), (1, 0), (1, 1), (0, 1)])
                    if np.ptp(corners, axis=0).max() > CLIP_TOLERANCE:
                        raise ValueError("the original has an image")
                    image = Shape(WHITE, path_count, corners, corners, clips)
                    shapes.append((image, "nonzero"))
                    path_count += 1
                else:
                    inner = np.array(item["/Matrix"], float).reshape(3, 2)
                    inner = combine(inner, matrix)
                    left, bottom, right, top = map(float, item["/BBox"])
                    corners = [
                        (left, bottom),
                        (right, bottom),
                        (right, top),
                        (left, top),
                    ]
                    visit(
                        ContentStream(item, reader),
                        item["/Resources"],
                        inner,
                        (*clips, read_clip(to_page(inner, corners))),
                    )
            elif operator not in ("h", "BDC", "EMC", "TL"):
                raise ValueError(f"unexpected {operator}")
        if saved or path:
            raise ValueError("the original isn't complete")

    start = np.array([(1, 0), (0, 1), (0, 0)], float)
    visit(page.get_contents(), page["/Resources"], start, ())
    return shapes


def read_rendered(filepath):
    """Return (corner and size of an SVG made by this repository, its shapes)."""
    root = ElementTree.parse(str(filepath)).getroot()
    shapes = []
    path_count = 0

    def visit(node, matrix):
        nonlocal path_count
        known = {"id", "transform", "{https://quranapp.com/svg}x"}
        known.add("{https://quranapp.com/svg}y")
        if node.get("transform"):
            matrix = Matrix(node.get("transform")) * matrix
        if node.tag == SVG + "path":
            known |= {"d", "fill", "fill-rule"}
            if (node.get("fill"), node.get("fill-rule")) != (BLACK, "evenodd"):
                raise ValueError(
                    f"{filepath.name} has a path that is filled differently"
                )
            for points, curve in read_path(node.get("d"), matrix):
                shapes.append(Shape(BLACK, path_count, points, curve, ()))
            path_count += 1
        elif node.tag != SVG + "g" and node is not root:
            raise ValueError(f"{filepath.name} has an unexpected {node.tag}")
        if node is not root and set(node.keys()) - known:
            raise ValueError(f"{filepath.name} has unexpected attributes")
        for child in node:
            visit(child, matrix)

    visit(root, Matrix())
    return [float(value) for value in root.get("viewBox").split()], shapes


def exact_edges(filepath):
    """Return the edges of everything drawn in a line file."""
    paths = ElementTree.parse(str(filepath)).getroot().iter(SVG + "path")
    found = [
        (SvgPath(path.get("d")) * Matrix(path.get("transform"))).bbox()
        for path in paths
    ]
    low, high = np.min(found, axis=0), np.max(found, axis=0)
    return *low[:2], *high[2:]


def edges(shapes):
    return verify_fonts.edges([shape.curve for shape in shapes])


def distance_to_outline(points, curve):
    """Return the furthest that any of the points is from an outline."""
    start, along = curve, np.roll(curve, -1, axis=0) - curve
    length = np.maximum((along**2).sum(axis=1), 1e-12)
    at = ((points[:, None] - start) * along).sum(axis=2) / length
    nearest = start + np.clip(at, 0, 1)[..., None] * along
    away = np.sqrt(((points[:, None] - nearest) ** 2).sum(axis=2))
    return away.min(axis=1).max()


def distance(first, second):
    """Return the furthest that two outlines are from each other."""
    if len(first.points) == len(second.points):
        away = np.sqrt(((first.points - second.points) ** 2).sum(axis=1)).max()
        if away <= TOLERANCE:
            return away
    # points that don't change the outline are left out of the cleaned page
    return max(
        distance_to_outline(first.curve, second.curve),
        distance_to_outline(second.curve, first.curve),
    )


def overlap(first, second):
    """Return whether the rectangles around shapes overlap, for every pair."""
    return (
        (first[:, None, :2] < second[None, :, 2:])
        & (first[:, None, 2:] > second[None, :, :2])
    ).all(axis=2)


def fill(shapes, size):
    """Fill shapes as an SVG is, with holes only where a path crosses itself."""
    paths = {}
    for shape in shapes:
        paths.setdefault(shape.path, []).append(shape.curve)
    pixels = (round(size[1] * PIXELS), round(size[0] * PIXELS))
    return verify_fonts.fill_drawing(
        [(True, curves) for curves in paths.values()], np.array([0, 0]), pixels
    )


def compare_page(page_number, original, cleaned, lines):
    """Compare the shapes of a page, which are lists of Shape.

    Returns (problems, counts, furthest that anything has moved).
    """
    size, corner = text_area(page_number)
    problems = []
    moved = [
        (
            shape._replace(
                points=shape.points - corner,
                curve=shape.curve - corner,
                clips=[(low - corner, high - corner) for low, high in shape.clips],
            ),
            rule,
        )
        for shape, rule in original
    ]
    black = [(shape, rule) for shape, rule in moved if shape.fill == BLACK]
    others = [shape for shape, _ in moved if shape.fill != BLACK]
    around = edges([shape for shape, _ in black])
    in_area = ((around[:, 2:] > 0) & (around[:, :2] < size)).all(axis=1)
    text = [black[i][0] for i in np.where(in_area)[0]]
    if any(black[i][1] != "evenodd" for i in np.where(in_area)[0]):
        problems.append("the text of the original isn't filled with the evenodd rule")

    # pair up the shapes
    text_edges, cleaned_edges = edges(text), edges(cleaned)
    is_free = np.ones(len(cleaned), bool)
    partner = np.full(len(text), -1)
    furthest = 0
    for i, shape in enumerate(text):
        off = np.abs(cleaned_edges - text_edges[i]).max(axis=1)
        near = np.where(is_free & (off <= TOLERANCE))[0]
        away = [distance(shape, cleaned[k]) for k in near]
        if not away or min(away) > TOLERANCE:
            place = np.round(shape.curve.mean(axis=0)).astype(int)
            problems.append(f"the shape at {place.tolist()} isn't in the cleaned page")
            continue
        match = near[int(np.argmin(away))]
        is_free[match] = False
        furthest = max(furthest, min(away))
        partner[i] = cleaned[match].path
    if is_free.any():
        problems.append(f"{is_free.sum()} shapes aren't in the original")
    # outlines only leave holes in others of the same path, so those that are over each
    # other have to stay together or apart
    over = overlap(text_edges, text_edges) & (partner >= 0) & (partner >= 0)[:, None]
    path = np.array([shape.path for shape in text])
    together, still_together = path == path[:, None], partner == partner[:, None]
    if (over & (together != still_together)).any():
        problems.append("paths are joined or split")

    # nothing hides a part of the text in the original
    if others:
        covered = overlap(edges(others), text_edges)
        later = np.array([[a.path > b.path for b in text] for a in others])
        if (covered & later).any():
            problems.append("something is drawn over the text of the original")
    for i, shape in enumerate(text):
        for low, high in shape.clips:
            cut = max((low - text_edges[i, :2]).max(), (text_edges[i, 2:] - high).max())
            if cut > CLIP_TOLERANCE:
                problems.append(f"the original cuts off {cut:.2f} of a shape")

    # and the same places are filled
    in_original = fill(text, size)
    in_lines = np.zeros_like(in_original)
    for line in lines:
        in_lines |= fill(line, size)
    for name, ink in (("cleaned page", fill(cleaned, size)), ("lines", in_lines)):
        for first, second in ((in_original, ink), (ink, in_original)):
            if verify_fonts.solid(first & ~second).any():
                problems.append(f"a different part is filled in the {name}")
                break

    counts = Counter(text=len(text), margins=int((~in_area).sum()))
    counts.update(shape.fill for shape in others)
    return problems, counts, furthest


def read_page(page_number):
    """Return the shapes of (the original, the cleaned page, each line)."""
    name = f"{page_number:03}"
    view_box, cleaned = read_rendered(OUTPUT_DIR / name / "page.svg")
    size, _ = text_area(page_number)
    if view_box != [0, 0, *size]:
        raise ValueError(f"page {page_number} has an unexpected size")
    lines = []
    for number in range(1, 8 if page_number in read_text.OPENING_PAGES else 16):
        (x, y, width, height), line = read_rendered(OUTPUT_DIR / name / f"{number}.svg")
        left, top, right, bottom = exact_edges(OUTPUT_DIR / name / f"{number}.svg")
        if left < x or top < y or right > x + width or bottom > y + height:
            raise ValueError(f"line {number} is cut off")
        if (x, width) != (0, size[0]):
            raise ValueError(f"line {number} isn't as wide as the page")
        lines.append(line)
    return read_original(read_ai.read_file(page_number)), cleaned, lines


def compare_title(outlines, original, page_number):
    """Compare the title of an opening page in the font with the original.

    The cleaned pages don't have it, because it is part of the frame. Nothing else black
    is in the margins of these pages, so all of it has to be in the font.
    """
    size, corner = text_area(page_number)
    drawn = [
        shape._replace(points=shape.points - corner, curve=shape.curve - corner)
        for shape, _ in original
        if shape.fill == BLACK
    ]
    drawn = [
        shape
        for shape, around in zip(drawn, edges(drawn))
        if (around[2:] <= 0).any() or (around[:2] >= size).any()
    ]
    drawn = [s for s in drawn if np.ptp(s.curve, axis=0).max() > verify_fonts.SPECK]
    ours = [Shape(BLACK, 0, points, curve, ()) for points, curve in outlines]
    if len(ours) != len(drawn):
        return [f"the title has {len(ours)} shapes instead of {len(drawn)}"]
    # in the font it is on a line of its own
    around, theirs = edges(ours), edges(drawn)
    shift = theirs[:, 2:].max(axis=0) - around[:, 2:].max(axis=0)
    left = [s._replace(points=s.points - shift, curve=s.curve - shift) for s in drawn]
    for shape in ours:
        away = [distance(shape, other) for other in left]
        if not away or min(away) > TOLERANCE:
            return ["the title has a shape that isn't in the original"]
        left.pop(int(np.argmin(away)))
    pixels = [
        fill([s._replace(path=0) for s in shapes], size)
        for shapes in (
            [s._replace(curve=s.curve + (0, 60)) for s in ours],
            [s._replace(curve=s.curve - shift + (0, 60)) for s in drawn],
        )
    ]
    if verify_fonts.solid(pixels[0] ^ pixels[1]).any():
        return ["the title is filled differently"]
    return []


def read_title(page_number):
    """Return the outlines of the title of an opening page, set with its font."""
    [line] = [
        line
        for line in render_words.load_words()[page_number]["lines"]
        if line["type"] == "title"
    ]
    font, glyphs, characters = verify_fonts.open_font(line["font"])
    pen = RecordingPen()
    glyphs[characters[ord(line["code"])]].draw(pen)
    size = render_words.EM / font["head"].unitsPerEm
    return [
        (points * (size, -size), curve * (size, -size))
        for points, curve in verify_fonts.flatten(pen.value)
    ]


def check_page(page_number):
    try:
        shapes = read_page(page_number)
    except ValueError as error:
        return [str(error)], Counter(), 0
    problems, counts, furthest = compare_page(page_number, *shapes)
    if page_number in read_text.OPENING_PAGES:
        problems += compare_title(read_title(page_number), shapes[0], page_number)
    return problems, counts, furthest


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    pages = range(1, PAGE_COUNT + 1)
    read_ai.check_file()
    with Pool() as pool:
        results = pool.map(check_page, pages, 2)

    problems = [(n, p) for n, result in zip(pages, results) for p in result[0]]
    for page_number, problem in problems:
        print(f"page {page_number:03}: {problem}")
    if problems:
        raise SystemExit(1)
    counts = sum((result[1] for result in results), Counter())
    print(
        f"All {counts['text']:,} black shapes in the text of the {len(pages)} original "
        f"pages are in the finished pages, and nothing else is. None moved by more than "
        f"{verify_fonts.percent(max(result[2] for result in results))} of the width of "
        f"the page. {counts['margins']:,} black shapes in the margins and "
        f"{counts[GREEN] + counts[WHITE]:,} green and white ones were removed"
    )


if __name__ == "__main__":
    main()
