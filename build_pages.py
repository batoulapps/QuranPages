"""Save what is on every page and where, in one JSON file for each page.

A file such as output/050/page.json has the lines of the page from top to bottom, with their words
and ayah numbers from right to left. It has everything that is needed to set the page with the
word fonts, and to find or mark a word or an ayah on the SVGs. All sizes and positions are in
the units of the SVGs, so in those of their viewBox.

The words of a line are next to each other in boxes, which have the width that they have in
the fonts. Those are as high as the line. Letters can reach out of them. The only boxes that
don't have the width of the fonts are next to an ornament, because it is wider than the space
of the ayah number that it is around.

output/surah.json gets the page of every ayah, so that a page can be found without the others.
"""

import json
import re
from functools import cache
from multiprocessing import Pool
from xml.etree import ElementTree

import ornaments
import positions
import read_ai
import read_text
import render_words

from fontTools.ttLib import TTFont

OUTPUT_DIR = positions.OUTPUT_DIR
SURAHS_FILE = OUTPUT_DIR / "surah.json"


@cache
def read_widths(font_name):
    """Return {character: its width} for a font."""
    font = TTFont(render_words.FONTS_DIR / f"{font_name}.woff2")
    size = render_words.EM / font["head"].unitsPerEm
    widths = font["hmtx"]
    return {
        chr(code): widths[name][0] * size for code, name in font.getBestCmap().items()
    }


def find_edges(widths, around, page_width):
    """Return the edges of the boxes on a line, from right to left.

    around has the left and right side of the ornaments, with the place of their number.
    """
    edges = [(page_width + sum(widths)) / 2]
    for width in widths:
        edges.append(edges[-1] - width)
    for i, (left, right) in around.items():
        edges[i] = max(edges[i], right)
        is_last = i == len(widths) - 1
        edges[i + 1] = left if is_last else min(edges[i + 1], left)
    # rounded before the widths are taken, so that the boxes keep touching each other
    return [round(edge, 2) for edge in edges]


def place_ayahs(line, page, found):
    """Return the ayahs on a line of text, with a box for each of them and their words."""
    layout, size = page["layout"], page["size"]
    texts = read_text.read_text()
    widths, around, characters = read_widths(page["font"]), {}, []
    for part in line["ayahs"]:
        characters += [code for code, _ in part["words"]]
        if "marker" in part:
            left = found[part["surah"], part["ayah"]]["ornament_x"]
            around[len(characters)] = left, left + size[0]
            characters.append(part["marker"])
    edges = find_edges([widths[c] for c in characters], around, layout.width)
    boxes = [
        {"x": left, "width": round(right - left, 2)}
        for right, left in zip(edges, edges[1:])
    ]

    ayahs, start = [], 0
    for part in line["ayahs"]:
        key = part["surah"], part["ayah"]
        words = [
            {
                "position": position,
                "type": read_text.SIGNS.get(text, "word"),
                "text": text,
                "code": code,
                **box,
            }
            for (code, text), position, box in zip(
                part["words"], page["positions"][key], boxes[start:]
            )
        ]
        del page["positions"][key][: len(words)]
        end = start + len(words) + ("marker" in part)
        ayah = {
            "surah": part["surah"],
            "number": part["ayah"],
            "juz": texts[f"{key[0]}:{key[1]}"].juz,
            "x": edges[end],
            "width": round(edges[start] - edges[end], 2),
            "words": words,
        }
        if "marker" in part:
            place = {k: found[key][k] for k in ("x", "y", "ornament_x", "ornament_y")}
            codes = {"code": part["marker"], "plain_code": part["number"]}
            ayah["marker"] = codes | place
        ayahs.append(ayah)
        start = end
    return ayahs


def number_words(page):
    """Return {ayah: [the number of each of its words, or None for a sign]}."""
    numbered = {}
    for line in page["lines"]:
        for part in line.get("ayahs", []):
            numbers = numbered.setdefault((part["surah"], part["ayah"]), [])
            for _, text in part["words"]:
                count = sum(number is not None for number in numbers)
                numbers.append(None if text in read_text.SIGNS else count + 1)
    return numbered


def make_page(page_number, found):
    """Return what is in the file of a page."""
    page = render_words.load_words()[page_number]
    layout = render_words.page_layout(page_number)
    is_opening = page_number in positions.OPENING_PAGES
    size = ornaments.OPENING_BOX if is_opening else ornaments.BOX
    context = {
        "font": page["font"],
        "layout": layout,
        "size": size,
        "positions": number_words(page),
    }
    found = {item["ayah"]: item for item in found}
    width, height = ornaments.FRAME_BOX
    frames = [
        (round(x - width / 2, 2), round(y - height / 2, 2))
        for x, y in ornaments.find_frames(page_number)
    ]
    top, lines = render_words.text_top(page_number), []
    # the titles of the first two pages are part of the frame, which isn't in the SVGs
    for number, line in enumerate(page["lines"], 0 if is_opening else 1):
        record = {"number": number, "type": line["type"]}
        places = dict.fromkeys(("y", "height", "svg", "svg_y", "svg_height"))
        if number:
            svg = f"{page_number:03}/{number}.svg"
            root = ElementTree.parse(OUTPUT_DIR / svg).getroot()
            _, svg_y, _, svg_height = map(int, root.get("viewBox").split())
            first, last = (
                round(top + layout.line_height * n, 2) for n in (number - 1, number)
            )
            height = round(last - first, 2)
            places = dict(zip(places, (first, height, svg, svg_y, svg_height)))
        record |= places
        if line["type"] == "text":
            record["ayahs"] = place_ayahs(line, context, found)
        else:
            record |= {k: line[k] for k in ("surah", "font", "code")}
        if line["type"] == "title":
            # the frame of the title, by its top left corner
            x, y = frames.pop(0) if number else (None, None)
            record |= {"frame_x": x, "frame_y": y}
        lines.append(record)
    if frames:
        raise ValueError(f"page {page_number} has a frame without a title")
    return {
        "number": page_number,
        "width": layout.width,
        "height": layout.height,
        "svg": f"{page_number:03}/page.svg",
        "font": page["font"],
        "ornament_width": size[0],
        "ornament_height": size[1],
        "lines": lines,
    }


def to_json(value):
    """Return JSON with the characters of the fonts escaped, because they can't be seen."""
    content = json.dumps(value, ensure_ascii=False)
    return re.sub("[\ue000-\uf8ff]", lambda code: f"\\u{ord(code[0]):04x}", content)


def write_page(page_number, found):
    page = make_page(page_number, found)
    lines = page.pop("lines")
    start = to_json(page).removesuffix("}")
    # every line of the page is on a line of its own
    rows = ",\n".join(f"  {to_json(line)}" for line in lines)
    file = OUTPUT_DIR / f"{page_number:03}" / "page.json"
    file.write_text(f'{start}, "lines": [\n{rows}\n]}}\n', encoding="utf-8")


def write_surahs():
    surahs = json.loads(SURAHS_FILE.read_text(encoding="utf-8"))
    texts = read_text.read_text()
    for surah in surahs:
        surah.setdefault("title_y", None)  # the first two aren't in the SVGs
        surah["ayah_pages"] = [
            texts[f"{surah['number']}:{ayah}"].page
            for ayah in range(1, surah["ayah_count"] + 1)
        ]
    rows = ",\n".join(f"  {to_json(surah)}" for surah in surahs)
    SURAHS_FILE.write_text(f"[\n{rows}\n]\n", encoding="utf-8")


def build_pages():
    read_ai.check_file()  # before anything is written
    ornaments.write_files()
    found = positions.find_positions()
    with Pool() as pool:
        pool.starmap(write_page, found.items(), 4)
    write_surahs()


if __name__ == "__main__":
    build_pages()
    print(f"Saved the data of {positions.PAGE_COUNT} pages")
