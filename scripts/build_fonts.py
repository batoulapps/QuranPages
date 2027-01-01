"""Make the fonts in fonts/ from the drawings, with one character for each word.

The outlines are those of the drawings, and every word is as wide as its place in the
drawing, so a line set with these fonts is the line of the drawing. Which word an outline
belongs to is worked out by match_words.py.

An ayah number is one character with the ornament around it. That is the ornament of the
font that comes with the Complex's text, in the place that it has in the drawing. The number
without it is another character, which is as wide.

The font of the titles also has the frame that goes around them, from the same font. It is in
the middle of its space and of the height of a line, and reaches out of its space on both sides.

Each font is saved for websites in fonts/woff2/ and for apps in fonts/otf/. Both files have the
same font in them, and WOFF2 is only packed smaller.

Run build_words.py before this, and verify_fonts.py and verify_ornaments.py afterwards.
"""

from collections import defaultdict
from functools import cache
from multiprocessing import Pool
from typing import NamedTuple
from xml.etree import ElementTree

import match_words  # before numpy, because it limits numpy's threads
import build_words
import optimize
import ornaments
import read_ai
import read_text
import render_words
import verify_text
from pixels import signed_area
from saving import new_file

import numpy as np
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.ttLib import TTFont
from svgelements import Close, CubicBezier, Line, Matrix, Move
from svgelements import Path as SvgPath

FONTS_DIR = render_words.FONTS_DIR
APP_FONTS_DIR = render_words.APP_FONTS_DIR
ASCENT = render_words.ASCENT
UNITS = 100  # font units for each page unit
UNITS_PER_EM = round(render_words.EM * UNITS)
# seconds since 1904, fixed so that the same drawings always make the same files
CREATED = 3786912000
VERSION = "1.000"

# The page and line that each basmala is taken from. They are the same drawing for every
# surah, apart from 95 and 97 where the first letter has a shadda, and page 2.
BASMALA_SOURCES = {0xE100: (2, 1), 0xE101: (151, 2), 0xE102: (597, 4)}
# Where the middle of a basmala usually is, in page units from the middle of the page and
# the top of its line. The drawings have some up to 4 units from there, which is ignored.
BASMALA_PLACE = (-1.39, 20.03)
# the same for the titles of the first two pages, which are part of the frame
TITLE_PLACE = (0, 19.4)
FRAME_CODE = 0xE200
# How far the frame reaches out of its space, in font units. Numbers in a font can't be larger
# than 32767, and it is wider than that.
FRAME_OVERHANG = 500


class Glyph(NamedTuple):
    code: int
    outlines: list  # lists of points for moveTo, lineTo and curveTo
    left: int  # edges of the word, in font units from the left of the page
    right: int
    baseline: float  # in page units


# --- the drawings ------------------------------------------------------------------


def reverse(segments):
    """Return an outline drawn in the other direction."""
    points = [point for segment in segments for point in segment]
    if points[0] != points[-1]:
        segments = [*segments, [points[0]]]
    backwards, end = [], segments[-1][-1]
    for i in range(len(segments) - 1, 0, -1):
        start = segments[i - 1][-1]
        backwards.append([*segments[i][-2::-1], start])
    return [[end], *backwards]


def read_subpath(subpath, matrix):
    segments = []
    for segment in subpath:
        if isinstance(segment, CubicBezier):
            points = (segment.control1, segment.control2, segment.end)
        elif isinstance(segment, (Move, Line)):
            points = (segment.end,)
        elif isinstance(segment, Close):
            continue
        else:
            raise ValueError(f"unexpected {segment!r}")
        points = [matrix.point_in_matrix_space(point) for point in points]
        segments.append([(float(point.x), float(point.y)) for point in points])
    return segments


def read_path(d, matrix, is_evenodd):
    """Return the exact outlines of a path, turned the way a font needs them.

    Fonts always fill with the nonzero rule, and all outlines of a word are filled
    together. So the outside of every shape has to go one way around, and holes the
    other way.
    """
    subpaths = list(SvgPath(d).as_subpaths())
    points = np.array(
        [
            verify_text.sample_outline(verify_text.trace_outline(s, matrix))
            for s in subpaths
        ]
    )
    parents = verify_text.find_parents(points)
    outlines = []
    for i, subpath in enumerate(subpaths):
        outside, depth = i, 0
        while parents[outside] >= 0:
            outside, depth = parents[outside], depth + 1
        is_forward = signed_area(points[i]) > 0
        if is_evenodd:
            should_be = depth % 2 == 0
        else:
            should_be = is_forward == (signed_area(points[outside]) > 0)
        outline = read_subpath(subpath, matrix)
        outlines.append(outline if is_forward == should_be else reverse(outline))
    return outlines


def read_outlines(filepath):
    """Return the outlines of a page, in the order of verify_text.read_page."""
    outlines = []

    def visit(node, matrix):
        if node.get("transform"):
            matrix = Matrix(node.get("transform")) * matrix
        if node.tag == verify_text.SVG + "path":
            is_evenodd = node.get("fill-rule") == "evenodd"
            outlines.extend(read_path(node.get("d"), matrix, is_evenodd))
        for child in node:
            visit(child, matrix)

    visit(ElementTree.parse(str(filepath)).getroot(), Matrix())
    return outlines


# --- the fonts ---------------------------------------------------------------------


def make_glyphs(page_number):
    """Return {line: glyphs from right to left}."""
    filepath = render_words.OUTPUT_DIR / f"{page_number:03}" / "page.svg"
    page = verify_text.recognise_page(page_number)
    sampled = verify_text.read_page(filepath)[0]
    exact = read_outlines(filepath)
    owners, words = match_words.find_words(page_number, page)
    layout = render_words.page_layout(page_number)
    middle = layout.width / 2

    lines = {}
    for line in sorted({word.line for word in words}):
        chosen = [i for i, word in enumerate(words) if word.line == line]
        edges = []
        for i in chosen:
            # a bar over the words of sajda is wider than its word
            body = (owners == i) & (page["names"] != "sajda bar")
            body = sampled[body if body.any() else owners == i]
            edges.append((body[..., 0].min(), body[..., 0].max()))
        # lines are centered, so there has to be as much on both sides
        half = max(edges[0][1] - middle, middle - edges[-1][0]) + 1
        between = [(a[0] + b[1]) / 2 for a, b in zip(edges, edges[1:])]
        limits = np.round(np.array([middle + half, *between, middle - half]) * UNITS)
        if (np.diff(limits) >= 0).any():
            raise ValueError(f"{page_number}:{line} has words in another order")
        lines[line] = [
            Glyph(
                ord(words[i].character),
                [exact[k] for k in np.where(owners == i)[0]],
                int(left),
                int(right),
                layout.top + layout.line_height * (line - 1) + ASCENT,
            )
            for i, right, left in zip(chosen, limits, limits[1:])
        ]
    return lines


def shape_center(glyph):
    """Return the middle of a glyph on its page, from the ends of its curves."""
    ends = np.array([segment[-1] for outline in glyph.outlines for segment in outline])
    return (ends.min(axis=0) + ends.max(axis=0)) / 2


def move_to_place(glyph, place):
    """Return a glyph for the middle of the page, that is drawn at a place in its line."""
    x, y = shape_center(glyph) - place
    half = (glyph.right - glyph.left) / 2
    left, right = round(x * UNITS - half), round(x * UNITS + half)
    return glyph._replace(left=left, right=right, baseline=y + ASCENT)


def opening_title(page_number):
    """Return the title of one of the first two pages, from the Illustrator file."""
    [title] = optimize.read_page(page_number)[1]
    scale = optimize.SCALE
    matrix = Matrix(f"translate({title.x},{title.y})")
    matrix *= Matrix(f"matrix({scale},0,0,-{scale},0,0)")
    outlines = read_path(title.d, matrix, title.rule == "evenodd")
    ends = np.array([segment[-1] for outline in outlines for segment in outline])
    width = np.ptp(ends[:, 0]) * UNITS + 2 * UNITS
    line = render_words.load_words()[page_number]["lines"][0]
    glyph = Glyph(ord(line["code"]), outlines, 0, round(width), 0)
    return move_to_place(glyph, TITLE_PLACE)


def halve_lines(outline):
    """Return an outline with a point in the middle of its long lines."""
    segments = [outline[0]]
    for segment in outline[1:]:
        start, end = np.array(segments[-1][-1]), np.array(segment[-1])
        if len(segment) == 1 and np.abs(end - start).max() > 100:
            segments.append([tuple((start + end) / 2)])
        segments.append(segment)
    return segments


def title_frame():
    """Return the frame of the titles, in the middle of the height of a line."""
    # Its lines cross each other, so read_path can't tell what is a hole. The outlines
    # already go the right way around, but all of them the other way than in our fonts.
    subpaths = SvgPath(ornaments.draw_outlined_frame()).as_subpaths()
    outlines = [reverse(read_subpath(subpath, Matrix())) for subpath in subpaths]
    # closed here, so that the last line is there to be halved too
    outlines = [halve_lines([*outline, outline[0]]) for outline in outlines]
    width, height = ornaments.FRAME_BOX
    top = (height - render_words.page_layout(3).line_height) / 2
    left, right = FRAME_OVERHANG, round(width * UNITS) - FRAME_OVERHANG
    return Glyph(FRAME_CODE, outlines, left, right, top + ASCENT)


@cache
def ornament_outlines():
    return read_path(ornaments.draw_outlined(), Matrix(), is_evenodd=True)


def add_ornament(number, found):
    """Return the glyph of an ayah number with the ornament that is around it on the page."""
    middle = shape_center(number)
    [(x, y, box)] = [
        (x, y, box)
        for x, y, box in found
        if abs(middle[0] - x) < box[0] / 2 and abs(middle[1] - y) < box[1] / 2
    ]
    scale = box[0] / ornaments.BOX[0]
    # With the corner of its box on a whole unit they are all rounded in the same way, which
    # makes the fonts much smaller.
    size = np.array(ornaments.BOX) * scale
    corner = ((x, y) - size / 2 - (0, number.baseline)) * UNITS
    left, top = np.round(corner) / UNITS + (0, number.baseline)
    around = [
        [[(a * scale + left, b * scale + top) for a, b in segment] for segment in line]
        for line in ornament_outlines()
    ]
    return number._replace(outlines=[*around, *number.outlines])


def draw_glyph(glyph):
    pen = T2CharStringPen(glyph.right - glyph.left, None)
    for outline in glyph.outlines:
        points = [
            [
                (round(x * UNITS) - glyph.left, round((glyph.baseline - y) * UNITS))
                for x, y in segment
            ]
            for segment in outline
        ]
        if len({point for segment in points for point in segment}) < 3:
            continue  # a speck that is too small to draw
        pen.moveTo(points[0][0])
        for segment in points[1:]:
            (pen.lineTo if len(segment) == 1 else pen.curveTo)(*segment)
        pen.closePath()
    return pen.getCharString()


def write_font(name, glyphs):
    """Write glyphs to a font file. It has the same name as the font has in apps."""
    family = name.replace("QuranPages-", "Quran Pages ")
    glyphs = sorted(glyphs, key=lambda glyph: glyph.code)
    names = [f"u{glyph.code:X}" for glyph in glyphs]
    if len(set(names)) != len(names):
        raise ValueError(f"{name} uses a code twice")
    order = [".notdef", *names]
    empty = T2CharStringPen(UNITS_PER_EM // 2, None).getCharString()
    builder = FontBuilder(UNITS_PER_EM, isTTF=False)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({glyph.code: n for glyph, n in zip(glyphs, names)})
    builder.setupCFF(
        name,
        {"FullName": family, "FamilyName": family, "version": VERSION},
        dict(zip(order, [empty, *map(draw_glyph, glyphs)])),
        {},
    )
    lefts = {
        n: builder.font["CFF "].cff.topDictIndex[0].CharStrings[n].calcBounds(None)
        for n in names
    }
    builder.setupHorizontalMetrics(
        {".notdef": (UNITS_PER_EM // 2, 0)}
        | {
            n: (glyph.right - glyph.left, round(lefts[n][0]))
            for glyph, n in zip(glyphs, names)
        }
    )
    line_height = round(render_words.page_layout(3).line_height * UNITS)
    ascent = ASCENT * UNITS
    builder.setupHorizontalHeader(ascent=ascent, descent=ascent - line_height)
    builder.setupNameTable(
        {
            "familyName": family,
            "styleName": "Regular",
            "uniqueFontIdentifier": f"{VERSION};{name}",
            "fullName": family,
            "version": f"Version {VERSION}",
            "psName": name,
        }
    )
    builder.setupOS2(
        version=4,
        sTypoAscender=ascent,
        sTypoDescender=ascent - line_height,
        sTypoLineGap=0,
        usWinAscent=ascent,
        usWinDescent=line_height - ascent,
        fsSelection=1 << 7 | 1 << 6,
        fsType=0,  # it can be embedded and installed
    )
    builder.setupPost()
    head = builder.font["head"]
    head.fontRevision = float(VERSION)
    head.created = head.modified = CREATED
    builder.font.recalcTimestamp = False
    builder.font.flavor = "woff2"
    file = FONTS_DIR / f"{name}.woff2"
    with new_file(file) as unfinished:
        builder.save(unfinished)
    font = TTFont(file, recalcTimestamp=False)
    font.flavor = None
    with new_file(APP_FONTS_DIR / f"{name}.otf") as unfinished:
        font.save(unfinished)


def glyphs_by_font(page_number):
    """Return [(font, glyph)] for a page."""
    page = render_words.load_words()[page_number]
    found = []
    if page_number in read_text.OPENING_PAGES:
        found.append((page["lines"][0]["font"], opening_title(page_number)))
    words = match_words.read_words(page_number)
    around = ornaments.find_ornaments(page_number)
    for line, glyphs in make_glyphs(page_number).items():
        on_line = [word for word in words if word.line == line]
        if on_line[0].kind == "basmala":
            [glyph] = glyphs
            if BASMALA_SOURCES[glyph.code] != (page_number, line):
                continue
            if page_number not in read_text.OPENING_PAGES:
                glyph = move_to_place(glyph, BASMALA_PLACE)
            glyphs = [glyph]
        for word, glyph in zip(on_line, glyphs):
            if word.number:
                found.append((word.font, glyph._replace(code=ord(word.number))))
                glyph = add_ornament(glyph, around)
            found.append((word.font, glyph))
    return found


def build_fonts():
    read_ai.check_file()  # before anything is written
    fonts = defaultdict(list)
    with Pool() as pool:
        pages = range(1, verify_text.PAGE_COUNT + 1)
        for found in pool.imap(glyphs_by_font, pages, 2):
            for name, glyph in found:
                fonts[name].append(glyph)
        fonts[build_words.HEADINGS].append(title_frame())
        pool.starmap(write_font, fonts.items(), 1)
    return sorted(fonts)


if __name__ == "__main__":
    print(f"Made {len(build_fonts())} fonts")
