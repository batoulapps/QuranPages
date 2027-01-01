"""Make the finished pages in output/ from the Illustrator files.

The text and the ayah numbers are on layers of their own in those files. Everything else,
such as the border and the page number, is left out.

output/surah.json has the names of the surahs and where they start. It also gets the page of every
ayah, so that a page can be found without the page files.
"""

import json
import re
from decimal import Decimal
from functools import partial
from multiprocessing import Pool
from optparse import Values
from xml.dom import NotFoundErr, Node, minidom

from scour import scour
from svgelements import Path as SvgPath

import read_ai
import read_text
from paths import DATA_DIR, OUTPUT_DIR
from saving import save_text

SURAHS_FILE = DATA_DIR / "surah.json"

SVG_NAMESPACE = "http://www.w3.org/2000/svg"
AYAH_NAMESPACE = "https://quranapp.com/svg"

# the first two pages have a shorter, decorated layout
OPENING_PAGES = (1, 2)
OPENING_WIDTH, OPENING_HEIGHT = 235, 235
STANDARD_WIDTH, STANDARD_HEIGHT = 345, 550
# from the units of the files to those of a finished page
SCALE = "1.3333333"
OPENING_OFFSET, EVEN_OFFSET, ODD_OFFSET = (-136, 482), (-115, 640), (-55, 640)

# the sizes of the ornaments around surah titles and ayah numbers, in the original units
TITLE_WIDTHS, TITLE_HEIGHTS = range(245, 250), range(25, 30)
# of numbers, which are smaller on the first two pages and narrower on 18 others
NUMBER_SIZES = ((13, 17), (12, 17), (10, 14))


def is_path(node):
    return (
        node.nodeType == Node.ELEMENT_NODE
        and node.tagName == "path"
        and node.hasAttribute("d")
    )


def bounds(shape, d=None):
    """Return the left, bottom, right and top of a shape."""
    left, bottom, right, top = SvgPath(d or shape.d).bbox()
    x, y = float(shape.x), float(shape.y)
    return left + x, bottom + y, right + x, top + y


def page_offset(page_number):
    if page_number in OPENING_PAGES:
        return OPENING_OFFSET
    return ODD_OFFSET if page_number % 2 else EVEN_OFFSET


def read_page(page_number):
    """Return the ornaments, title, ayah numbers and text of a page."""
    layers = {read_ai.ORNAMENTS: [], read_ai.NUMBERS: [], read_ai.TEXT: []}
    for shape in read_ai.read_page(page_number):
        # two pages have a white shape behind their text
        if shape.layer in layers and shape.fill != read_ai.WHITE:
            layers[shape.layer].append(shape)
    ornaments, numbers, text = layers.values()
    if any((s.fill, s.rule) != (read_ai.BLACK, "evenodd") for s in numbers + text):
        raise ValueError(f"page {page_number} has text in another color")
    title = []
    if page_number in OPENING_PAGES:
        title, text = text[:1], text[1:]
    else:
        text, numbers = find_missing_numbers(ornaments, numbers, text)
    if not numbers or not text:
        raise ValueError(f"page {page_number} has no text or no ayah numbers")
    return ornaments, title, numbers, text


def is_around_number(ornament):
    """Return whether an ornament is the one of an ayah."""
    left, bottom, right, top = bounds(ornament)
    return (round(right - left), round(top - bottom)) in NUMBER_SIZES


def find_missing_numbers(ornaments, numbers, text):
    """Take ayah numbers that were left on the layer of the text out of it.

    Those are the outlines inside the ornament of an ayah that has no number. This is
    only so on page 86.
    """
    for ornament in filter(is_around_number, ornaments):
        left, bottom, right, top = bounds(ornament)

        def is_inside(shape, d=None):
            box = bounds(shape, d)
            x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
            return left < x < right and bottom < y < top

        if any(map(is_inside, numbers)):
            continue
        for i, shape in enumerate(text):
            outlines = re.findall(r"M[^M]*", shape.d)
            inside = [d for d in outlines if is_inside(shape, d)]
            if inside:
                rest = [d for d in outlines if d not in inside]
                text = [*text[:i], shape._replace(d="".join(rest)), *text[i + 1 :]]
                numbers = [*numbers, start_at_first_point(shape, inside)]
                break
        else:
            raise ValueError("an ayah has no number")
    return text, numbers


def start_at_first_point(shape, outlines):
    """Return a shape with some of the outlines of another, that starts from 0,0."""
    x, y = re.match(r"M([^,]+),([-\d.]+)", outlines[0]).groups()

    def move(match):
        return (
            f"{read_ai.add(match[1], opposite(x))},{read_ai.add(match[2], opposite(y))}"
        )

    d = re.sub(r"([-\d.]+)[ ,]([-\d.]+)", move, "".join(outlines))
    return shape._replace(x=read_ai.add(shape.x, x), y=read_ai.add(shape.y, y), d=d)


def opposite(number):
    return number[1:] if number.startswith("-") else f"-{number}"


def simplify(d):
    """Leave out the points of a path that don't change what is drawn.

    Those are the ones on the way of a horizontal or vertical line, and starting points
    without anything after them.
    """
    kept = []
    for command in re.findall(r"[MLCZ][^MLCZ]*", d):
        if command[0] == "M" and kept and kept[-1][0] == "M":
            kept.pop()
        elif command[0] == "L" and len(kept) > 1 and kept[-1][0] == "L":
            ends = [re.split("[ ,]", c[1:])[-2:] for c in (*kept[-2:], command)]
            if any(len(set(numbers)) == 1 for numbers in zip(*ends)):
                kept.pop()
        kept.append(command)
    return "".join(kept)


def draw_page(page_number, numbers, text):
    """Return a page as an SVG."""
    is_opening = page_number in OPENING_PAGES
    width = OPENING_WIDTH if is_opening else STANDARD_WIDTH
    height = OPENING_HEIGHT if is_opening else STANDARD_HEIGHT
    x, y = page_offset(page_number)
    groups = "".join(
        f'<g id="{name}">'
        + "".join(
            f'<g transform="translate({shape.x},{shape.y})">'
            f'<path d="{simplify(shape.d)}" fill="{shape.fill}" fill-rule="{shape.rule}"/></g>'
            for shape in shapes
        )
        + "</g>"
        for name, shapes in (("ayah_markers", numbers), ("content", text))
    )
    return (
        f'<svg xmlns="{SVG_NAMESPACE}" version="1.1" viewBox="0 0 {width} {height}" '
        f'xml:space="preserve"><g transform="matrix({SCALE},0,0,-{SCALE},{x},{y})">'
        f"{groups}</g></svg>"
    )


def is_around_title(ornament):
    """Return whether an ornament is the frame of a surah title."""
    left, bottom, right, top = bounds(ornament)
    return round(right - left) in TITLE_WIDTHS and round(top - bottom) in TITLE_HEIGHTS


def find_titles(page_number, ornaments):
    """Return the height of each surah title on a page, from top to bottom."""
    heights = []
    for ornament in filter(is_around_title, ornaments):
        _, bottom, _, top = bounds(ornament)
        middle = page_offset(page_number)[1] - float(SCALE) * (bottom + top) / 2
        heights.append(round(middle, 2))
    return sorted(heights)


def set_ayah_numbers(doc):
    ayah_marker_group = doc.getElementById("ayah_markers")
    ayah_markers = ayah_marker_group.childNodes

    for node in ayah_markers:
        # print ayah offset
        x, y = get_offset(node)

        node.setAttribute("ayah:x", str(round(x, 2)))
        node.setAttribute("ayah:y", str(round(y, 2)))


def get_offset(node, x=0, y=0):
    if node.firstChild is not None and is_path(node.firstChild):
        path_definition = node.firstChild.getAttribute("d")
        xmin, ymin, xmax, ymax = SvgPath(path_definition).bbox()
        # use path's bounding box to get the center of the ayah marker
        x += Decimal(xmin + ((xmax - xmin) / 2))
        y += Decimal(ymin + ((ymax - ymin) / 2))

    try:
        transform = scour.svg_transform_parser.parse(node.getAttribute("transform"))
        while len(transform) > 0:
            tr, vals = transform.pop()
            if tr == "translate":
                x += vals[0]
                y += vals[1]
            if tr == "matrix":
                x, y = (
                    vals[0] * x + vals[2] * y + vals[4],
                    vals[1] * x + vals[3] * y + vals[5],
                )
    except NotFoundErr:
        pass
    except AttributeError:
        pass

    if node.parentNode is not None:
        return get_offset(node.parentNode, x, y)

    return x, y


def scour_svg(svg):
    """Make an SVG smaller by rounding its numbers and leaving out what isn't needed."""
    options = scour.sanitizeOptions(
        Values(
            {
                "remove_descriptive_elements": True,
                "enable_viewboxing": True,
                "strip_ids": True,
                "protect_ids_list": "ayah_markers,content",
            }
        )
    )
    doc = minidom.parseString(scour.scourString(svg, options).encode("utf-8"))

    # since minidom does not seem to parse DTDs properly
    # manually declare all attributes with name "id" to be of type ID
    # (otherwise things like doc.getElementById() won't work)
    for node in doc.getElementsByTagName("*"):
        try:
            node.setIdAttribute("id")
        except NotFoundErr:
            pass

    return doc


def process_page(page_number, surahs):
    """Save a finished page, and return the surahs that start on it."""
    ornaments, _, numbers, text = read_page(page_number)

    doc = scour_svg(draw_page(page_number, numbers, text))
    doc.firstChild.setAttribute("xmlns:ayah", AYAH_NAMESPACE)
    set_ayah_numbers(doc)
    out_string = doc.toxml()
    doc.unlink()
    save_text(OUTPUT_DIR / f"{page_number:03}" / "page.svg", out_string)

    if page_number in OPENING_PAGES:
        return []
    starting = [surah for surah in surahs if surah["page"] == page_number]
    heights = find_titles(page_number, ornaments)
    if len(heights) != len(starting):
        raise ValueError(
            f"found {len(heights)} surah titles on page {page_number}, "
            f"expected {len(starting)}"
        )
    return [surah | {"title_y": height} for surah, height in zip(starting, heights)]


def write_surahs(surahs):
    texts = read_text.read_text()
    for surah in surahs:
        surah.setdefault("title_y", None)  # the first two aren't in the SVGs
        surah["ayah_pages"] = [
            texts[f"{surah['number']}:{ayah}"].page
            for ayah in range(1, surah["ayah_count"] + 1)
        ]
    rows = ",\n".join(f"  {json.dumps(surah, ensure_ascii=False)}" for surah in surahs)
    save_text(OUTPUT_DIR / "surah.json", f"[\n{rows}\n]\n")


def optimize_pages():
    read_ai.check_file()
    with SURAHS_FILE.open(encoding="utf-8") as fp:
        surahs = json.load(fp)

    with Pool() as pool:
        found = pool.map(
            partial(process_page, surahs=surahs), range(1, read_ai.PAGE_COUNT + 1)
        )

    for surah in [surah for page_surahs in found for surah in page_surahs]:
        surahs[surah["number"] - 1] = surah

    write_surahs(surahs)
    print(f"Made {read_ai.PAGE_COUNT} pages")


if __name__ == "__main__":
    optimize_pages()
