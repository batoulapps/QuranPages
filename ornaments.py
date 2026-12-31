"""Find the ornaments around the ayah numbers and the surah titles, and save them as SVGs.

The finished pages don't have them. Their places come from the Illustrator files, and there
are two drawings to choose from in output/ornaments/:

- ayah-filled.svg is the one of the Illustrator files
- ayah.svg is the one of the font that the King Fahd Complex publishes with its text.
  The word fonts have it too, in one character with the number

Both are drawn in a box of the same size. So build_pages.py saves one box for every ayah, and
either of them fits in it. The boxes of the first two pages are smaller.

The frames around the surah titles are surah-filled.svg and surah.svg, from the same
two sources and in the same way. The titles of the first two pages don't have one, because
they are part of the border of the page.
"""

import io
import re
import zipfile
from functools import cache

import optimize
import read_ai
import read_text

from fontTools.pens.basePen import BasePen
from fontTools.pens.boundsPen import BoundsPen
from fontTools.ttLib import TTFont

ORNAMENTS_DIR = optimize.OUTPUT_DIR / "ornaments"

# the width and height of the boxes, in the units of a page
BOX = (17.2, 22.78)
OPENING_BOX = (13.93, 18.45)
# how large the ornaments are in the Illustrator files, and the box that they get. On 19
# pages they are a little narrower, and those get the usual box
SIZES = {
    (17.2, 22.78): BOX,
    (16.01, 22.1): BOX,  # on 18 pages
    (17.07, 22.78): BOX,  # on page 567
    (13.93, 18.45): OPENING_BOX,
}
SIZE_TOLERANCE = 0.05
STANDARD_PAGE = 3  # where the filled one is taken from

# the box of the frames. The one on page 564 is a little smaller, and gets the usual box
FRAME_BOX = (331.89, 37.09)
FRAME_PAGE = 50  # where the filled one is taken from
FRAME = "\u0600"  # its character in the text font

COLORS = {
    "ayah": "#231f20",
    "ayah-filled": "#bfe8c1",
    "surah": "#231f20",
    "surah-filled": "#bfe8c1",
}  # as printed, and that of the text
# the drawing is in an SVG of its own, so that <use> can give it another size and color
SVG = (
    '<svg xmlns="{namespace}" viewBox="0 0 {width} {height}" fill="{color}">'
    '<svg id="{part}" viewBox="0 0 {width} {height}"><path d="{d}"/></svg></svg>'
)


def find_ornaments(page_number):
    """Return [(x, y, box)] for the ornaments of a page, with their middle."""
    scale = float(optimize.SCALE)
    offset_x, offset_y = optimize.page_offset(page_number)
    found = []
    for shape in filter(optimize.is_around_number, optimize.read_page(page_number)[0]):
        left, bottom, right, top = optimize.bounds(shape)
        width, height = (right - left) * scale, (top - bottom) * scale
        [box] = [
            box
            for size, box in SIZES.items()
            if abs(size[0] - width) < SIZE_TOLERANCE
            and abs(size[1] - height) < SIZE_TOLERANCE
        ]
        x, y = (left + right) / 2, (bottom + top) / 2
        found.append((x * scale + offset_x, offset_y - y * scale, box))
    return found


def find_frames(page_number):
    """Return [(x, y)] for the frames of the surah titles, with their middle."""
    scale = float(optimize.SCALE)
    offset_x, offset_y = optimize.page_offset(page_number)
    found = []
    for shape in filter(optimize.is_around_title, optimize.read_page(page_number)[0]):
        left, bottom, right, top = optimize.bounds(shape)
        x, y = (left + right) / 2, (bottom + top) / 2
        found.append((x * scale + offset_x, offset_y - y * scale))
    return sorted(found, key=lambda place: place[1])


def draw_filled():
    """Return the path of the ornament of the Illustrator files, in its box."""
    shapes = filter(optimize.is_around_number, optimize.read_page(STANDARD_PAGE)[0])
    # some have the number cut out of them
    shape = next(shape for shape in shapes if shape.d.count("M") == 1)
    return place_shape(shape, BOX)


def draw_filled_frame():
    """Return the path of the frame of the Illustrator files, in its box."""
    shapes = filter(optimize.is_around_title, optimize.read_page(FRAME_PAGE)[0])
    return place_shape(next(shapes), FRAME_BOX)


def place_shape(shape, box):
    """Return the path of a shape of the Illustrator files, in the middle of a box."""
    left, bottom, right, top = optimize.bounds(shape)
    x, y = (left + right) / 2, (bottom + top) / 2
    scale = float(optimize.SCALE)

    def move(match):
        across = (float(match[1]) + float(shape.x) - x) * scale + box[0] / 2
        down = (y - float(match[2]) - float(shape.y)) * scale + box[1] / 2
        return f"{across:.3f},{down:.3f}"

    # closed, so that it can have a line around it too
    outlines = [d.removesuffix("Z") + "Z" for d in re.findall(r"M[^M]*", shape.d)]
    return re.sub(r"([-\d.]+)[ ,]([-\d.]+)", move, "".join(outlines))


class PathPen(BasePen):
    """Write a glyph as the path of an SVG, as wide as a box and in the middle of it."""

    def __init__(self, glyphs, bounds, box):
        super().__init__(glyphs)
        left, bottom, right, top = bounds
        self.scale = box[0] / (right - left)
        self.x = box[0] / 2 - (left + right) / 2 * self.scale
        self.y = box[1] / 2 + (bottom + top) / 2 * self.scale
        self.d = ""

    def add(self, command, *points):
        places = (
            f"{x * self.scale + self.x:.3f},{self.y - y * self.scale:.3f}"
            for x, y in points
        )
        self.d += command + " ".join(places)

    def _moveTo(self, point):
        self.add("M", point)

    def _lineTo(self, point):
        self.add("L", point)

    def _curveToOne(self, *points):
        self.add("C", *points)

    def _closePath(self):
        self.d += "Z"


def draw_outlined():
    """Return the path of the ornament of the text font, in its box."""
    return draw_character(read_text.AYAH_END, BOX)


def draw_outlined_frame():
    """Return the path of the frame of the text font. It is less high than its box."""
    return draw_character(FRAME, FRAME_BOX)


@cache
def draw_character(character, box):
    """Return the path of a character of the text font, as wide as a box."""
    read_ai.check_file(read_text.TEXT_FILE, read_text.TEXT_CHECKSUM)
    with zipfile.ZipFile(read_text.TEXT_FILE) as file:
        font = TTFont(io.BytesIO(file.read(read_text.FONT_NAME)))
    glyphs = font.getGlyphSet()
    glyph = glyphs[font.getBestCmap()[ord(character)]]
    bounds = BoundsPen(glyphs)
    glyph.draw(bounds)
    pen = PathPen(glyphs, bounds.bounds, box)
    glyph.draw(pen)
    return pen.d


def write_files():
    ORNAMENTS_DIR.mkdir(exist_ok=True)
    drawings = {
        "ayah-filled": ("ornament", BOX, draw_filled()),
        "ayah": ("ornament", BOX, draw_outlined()),
        "surah-filled": ("frame", FRAME_BOX, draw_filled_frame()),
        "surah": ("frame", FRAME_BOX, draw_outlined_frame()),
    }
    for name, (part, box, d) in drawings.items():
        svg = SVG.format(
            namespace=optimize.SVG_NAMESPACE,
            width=box[0],
            height=box[1],
            color=COLORS[name],
            part=part,
            d=d,
        )
        (ORNAMENTS_DIR / f"{name}.svg").write_text(svg, encoding="utf-8")
