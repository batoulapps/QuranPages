"""Check what the program can't settle, against what was reviewed by hand.

Two things on the pages can't be settled by counting: pairs of a kasra and a fatha that are
close together on two lines, and the surah titles, which aren't in the text. They were read
from pictures of the original drawings, and look_check/readings.json has what was read.

This makes the same pictures again from the Illustrator files, and checks that:

- the pictures are still the ones that were read
- each mark is with the word that it was read with, and there is a reading for every pair
- each title was read as the name that the King Fahd Complex gives the surah
"""

import argparse
import json
import re
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import NamedTuple

import verify_text  # before numpy, because it limits numpy's threads

import match_words
import read_ai
import read_text
import verify_pages

import numpy as np

ROOT_DIR = Path(__file__).resolve().parent
CHECK_DIR = ROOT_DIR / "look_check"
READINGS_FILE = CHECK_DIR / "readings.json"
REPORT_FILE = CHECK_DIR / "report.md"

KASRA, FATHA = "#0060ff", "#e06000"
# the sizes of the pictures, in page units
PAIR_SIZE, TITLE_SIZE, OPENING_TITLE_SIZE = (84, 54), (190, 34), (104, 34)
# how far a mark in the finished page can be from the one in the original
SAME = 0.1


class Pair(NamedTuple):
    page: int
    line: int  # of the kasra. The fatha is on the next one
    kasra: str  # the word that it belongs to
    fatha: str
    boxes: tuple  # (left, top, right, bottom) of both marks


# --- pictures ----------------------------------------------------------------------


def read_drawing(page_number):
    """Return [(shape, matrix, [(outline, its points)])] of an original."""
    unit, (left, top) = verify_pages.UNIT, verify_pages.text_area(page_number)[1]
    drawing = []
    for shape in read_ai.read_page(page_number):
        if shape.fill == read_ai.WHITE:
            continue
        x = float(shape.x) * unit - left
        y = (verify_pages.PAGE_HEIGHT - float(shape.y)) * unit - top
        outlines = []
        for d in re.findall(r"M[^M]*", shape.d):
            if not re.search("[LC]", d):
                continue  # a starting point that nothing is drawn from
            matrix = verify_pages.Matrix(unit, 0, 0, -unit, x, y)
            [(_, curve)] = verify_pages.read_path(d, matrix)
            outlines.append((d, curve))
        drawing.append((shape, (unit, 0, 0, -unit, x, y), outlines))
    return drawing


def is_in(curve, box):
    """Return whether any part of an outline is in a box."""
    after = np.roll(curve, -1, axis=0)
    low, high = np.minimum(curve, after), np.maximum(curve, after)
    return ((low <= box[2:]) & (high >= box[:2])).all(axis=1).any()


def draw(drawing, title, box, marks=()):
    """Return a part of an original as an SVG, with some of its marks in a color."""
    left, top, right, bottom = box
    colors = (KASRA, FATHA)
    found, parts = [], []
    for shape, matrix, outlines in drawing:
        black, colored = [], []
        # an ornament needs all of its outlines, because they make holes in each other
        inside = [is_in(curve, box) for _, curve in outlines]
        if shape.fill != read_ai.BLACK:
            inside = [any(inside)] * len(outlines)
        for d, curve in [o for o, is_shown in zip(outlines, inside) if is_shown]:
            edges = (*curve.min(axis=0), *curve.max(axis=0))
            same = [np.abs(np.subtract(edges, mark)).max() < SAME for mark in marks]
            if shape.fill == read_ai.BLACK and any(same):
                found.append(same.index(True))
                colored.append((d, colors[found[-1]]))
            else:
                black.append(d)
        transform = " ".join(f"{n:.3f}".rstrip("0").rstrip(".") for n in matrix)
        for d, color in [("".join(black), shape.fill), *colored]:
            if d:
                parts.append(
                    f'<path transform="matrix({transform})" fill="{color}" '
                    f'fill-rule="{shape.rule}" d="{d}"/>'
                )
    if sorted(found) != list(range(len(marks))):
        raise ValueError(f"{title}: the marks aren't in the original")
    size = f"{left:.1f} {top:.1f} {right - left:.1f} {bottom - top:.1f}"
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{size}">'
        f"<title>{title}</title>"
        f'<rect x="{left:.1f}" y="{top:.1f}" width="100%" height="100%" fill="#fff"/>'
        f"{''.join(parts)}</svg>\n"
    )


def box_around(x, y, size):
    return x - size[0] / 2, y - size[1] / 2, x + size[0] / 2, y + size[1] / 2


def draw_pairs(page_number, pairs):
    drawing = read_drawing(page_number)
    pictures = []
    for pair in pairs:
        x, y = np.reshape(pair.boxes, (-1, 2)).mean(axis=0)
        title = f"Page {pair.page}, lines {pair.line} and {pair.line + 1}"
        box = box_around(x, y, PAIR_SIZE)
        pictures.append(draw(drawing, title, box, pair.boxes))
    return pictures


def draw_title(surah):
    page_number = surah["page"]
    drawing = read_drawing(page_number)
    title = f"Title of surah {surah['number']}, page {page_number}"
    if page_number in read_text.OPENING_PAGES:
        # this is the first thing on the layer of the text, above the text itself
        outlines = next(o for s, _, o in drawing if s.layer == read_ai.TEXT)
        points = np.concatenate([curve for _, curve in outlines])
        x, y = (points.min(axis=0) + points.max(axis=0)) / 2
        return draw(drawing, title, box_around(x, y, OPENING_TITLE_SIZE))
    middle = verify_pages.STANDARD_SIZE[0] / 2
    return draw(drawing, title, box_around(middle, surah["title_y"], TITLE_SIZE))


# --- what is in the pictures -------------------------------------------------------


def find_pairs(page_number, page, unsettled):
    """Return the pairs of a page that counting doesn't settle, with their words."""
    owners, words = match_words.find_words(page_number, page)
    return [
        Pair(
            page_number,
            int(page["lines"][i]),
            words[owners[i]].text,
            words[owners[j]].text,
            tuple(
                (*page["low"][k].tolist(), *page["high"][k].tolist()) for k in (i, j)
            ),
        )
        for i, j in unsettled
    ]


def find_all_pairs(surahs):
    pages = verify_text.recognise_pages()
    results = verify_text.check_pages(
        pages,
        verify_text.words_by_page(read_text.read_text()),
        verify_text.heading_lines(surahs),
        verify_text.reach(pages),
    )
    return {
        n: sorted(find_pairs(n, pages[n], result.unsettled))
        for n, result in results.items()
        if result.unsettled
    }


def name_pairs(pairs):
    """Return {name: pair}, where the name is that of its picture and reading."""
    lines = defaultdict(list)
    for pair in pairs:
        lines[f"{pair.page:03}-{pair.line:02}"].append(pair)
    return {
        name + ("" if len(on_line) == 1 else "ab"[i]): pair
        for name, on_line in lines.items()
        for i, pair in enumerate(on_line)
    }


def centers(pair):
    """Return the middle of the kasra and of the fatha, as [across, down]."""
    boxes = np.reshape(pair.boxes, (2, 2, 2))
    return np.round(boxes.mean(axis=1), 1).tolist()


def plain(word):
    """Return a word without its marks, which is how the words were read."""
    letters = "".join(c for c in word if c in verify_text.LETTERS)
    return letters.replace("ٱ", "ا").replace("ـ", "")


def compare(pairs, names, readings):
    """Return what is different from the readings.

    The pairs are {name: Pair} and the names are {number of the surah: its name}.
    """
    problems = []
    for name in sorted(set(pairs) | set(readings["pairs"])):
        pair, reading = pairs.get(name), readings["pairs"].get(name)
        if reading is None:
            problems.append(f"pair {name} has no reading")
            continue
        if pair is None:
            problems.append(f"pair {name} was read, but it isn't on the pages")
            continue
        found = zip(("kasra", "fatha"), (pair.kasra, pair.fatha), centers(pair))
        for kind, word, place in found:
            read_as, read_at = reading[kind]
            if plain(word) != read_as:
                problems.append(
                    f"the {kind} of {name} was read with {read_as}, not {word}"
                )
            if np.abs(np.subtract(place, read_at)).max() > SAME:
                problems.append(f"another mark was read as the {kind} of {name}")
    for number, name in names.items():
        reading = readings["titles"].get(str(number))
        if reading != name:
            problems.append(f"title {number} was read as {reading}, not {name}")
    return problems


# --- the whole check ---------------------------------------------------------------


def make_pictures(pairs, surahs):
    """Return {file name: SVG} of all pairs and titles."""
    by_page = defaultdict(dict)
    for name, pair in pairs.items():
        by_page[pair.page][name] = pair
    with Pool() as pool:
        drawn = pool.starmap(
            draw_pairs, [(n, list(named.values())) for n, named in by_page.items()], 1
        )
        titles = pool.map(draw_title, surahs, 2)
    pictures = {}
    for named, svgs in zip(by_page.values(), drawn):
        pictures.update({f"pairs/{name}.svg": svg for name, svg in zip(named, svgs)})
    for surah, svg in zip(surahs, titles):
        pictures[f"titles/{surah['number']:03}.svg"] = svg
    return pictures


def compare_pictures(pictures):
    """Return what is different from the pictures that were read."""
    saved = {
        file.relative_to(CHECK_DIR).as_posix(): file.read_text(encoding="utf-8")
        for file in CHECK_DIR.glob("*/*.svg")
    }
    return [
        f"{name} isn't the picture that was read"
        for name in sorted(set(saved) | set(pictures))
        if saved.get(name) != pictures.get(name)
    ]


def write_report(pairs, names, readings, surahs):
    text = [
        "# Manual review",
        "",
        "Made by `python verify_looks.py --update`. All pictures are parts of the "
        "Illustrator files of the King Fahd Complex.",
        "",
        f"The program can't settle {len(pairs)} pairs of marks by counting, and the "
        f"{len(names)} surah titles aren't in the text. {readings['read']}",
        "",
        "`verify_looks.py` makes the pictures again and checks that nothing in them has "
        "changed, that every mark is on the line and with the word that it was read with, "
        "and that every title was read as the name that the Complex gives.",
        "",
        f"## Pairs of marks ({len(pairs)})",
        "",
        "Every picture has two lines of a page. The **blue** mark is a kasra, and belongs "
        "to a word of the upper line. The **orange** mark is a fatha, and belongs to a "
        "word of the lower line. Both are the same stroke, so what tells them apart is "
        "which letter needs them.",
        "",
        "| Page and lines | In the original | Kasra (blue) of | Fatha (orange) of |",
        "| --- | --- | --- | --- |",
    ]
    for name, pair in pairs.items():
        text.append(
            f"| Page {pair.page}, lines {pair.line} and {pair.line + 1} "
            f'| <img src="pairs/{name}.svg" width="300" alt="{pair.kasra} above '
            f'{pair.fatha}"> | {pair.kasra} | {pair.fatha} |'
        )
    text += [
        "",
        f"## Surah titles ({len(names)})",
        "",
        "| Surah | Page | In the original | Read as |",
        "| --- | --- | --- | --- |",
    ]
    for surah in surahs:
        number = surah["number"]
        text.append(
            f"| {number}. {surah['name_english']} | {surah['page']} "
            f'| <img src="titles/{number:03}.svg" width="380" alt="سورة '
            f'{names[number]}"> | {readings["titles"][str(number)]} |'
        )
    REPORT_FILE.write_text("\n".join(text) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update",
        action="store_true",
        help="save the pictures and the report, only after reading all that changed",
    )
    args = parser.parse_args()

    read_ai.check_file()
    surahs = json.loads(verify_text.SURAHS_FILE.read_text(encoding="utf-8"))
    readings = json.loads(READINGS_FILE.read_text(encoding="utf-8"))
    names = read_text.read_names()
    pairs = name_pairs(
        p for on_page in find_all_pairs(surahs).values() for p in on_page
    )
    problems = compare(pairs, names, readings)
    pictures = make_pictures(pairs, surahs)
    if args.update and not problems:
        for file in CHECK_DIR.glob("*/*.svg"):
            file.unlink()
        for name, svg in pictures.items():
            (CHECK_DIR / name).parent.mkdir(exist_ok=True)
            (CHECK_DIR / name).write_text(svg, encoding="utf-8")
        write_report(pairs, names, readings, surahs)
    problems += compare_pictures(pictures)
    for problem in problems:
        print(problem)
    if problems:
        raise SystemExit(1)
    print(
        f"All {len(pairs)} pairs of marks and {len(names)} surah titles are as they were "
        "read in the original drawings"
    )


if __name__ == "__main__":
    main()
