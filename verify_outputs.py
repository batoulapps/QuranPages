"""Read the web pages, the page files and the database back, and check them.

They are made from data/words.json, the fonts and the finished pages, which have checks of
their own. This checks that nothing changed on the way:

- every web page has the words of data/words.json, on the same lines and in their fonts
- every page file has those too, with the sizes and positions that are worked out here again
- every ayah number is at its saved position, and is read there digit by digit
- every word is drawn in the box that is saved for it
- the page files can be made again from the database, and only the middle of the ayah
  numbers isn't in it
- the words, signs and ayah numbers of the database are in the order they are read in
- the plain text of every ayah has the same consonants as the text with all of the marks
- surah pages, titles and juz numbers are those in the original drawings, and each
  original is the page that its printed number says
- the names of the surahs are those of the King Fahd Complex, and have as many dots and
  hamzas as the drawn titles
"""

import argparse
import json
import re
import sqlite3
from functools import cache
from html.parser import HTMLParser
from multiprocessing import Pool
from pathlib import Path

import read_ai
import read_text
import verify_fonts
import verify_letters
import verify_pages
import verify_text
from pixels import signed_area

import numpy as np
from fontTools.pens.recordingPen import RecordingPen

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "output"
DATABASE_FILE = OUTPUT_DIR / "quran.db"
SURAHS_FILE = ROOT_DIR / "data" / "surah.json"
PAGES = range(1, 605)
OPENING_PAGES = (1, 2)
AYAH_COUNT = 6236
SIGNS = {"۞": "quarter", "۩": "sajda"}

# how far the middle of an ayah number can be from its saved position, which has 2 decimals
POSITION_TOLERANCE = 0.03
# how far any other size or position can be from what is worked out here, for the same reason
ROUNDING = 0.011
# the sign for a line that is drawn above a word of sajda, and over the words next to it
SAJDA_LINE = "\u06e4"
# letters that are often written in another way in the mushaf, or only as a mark
OTHER_SPELLINGS = "اأإآٱىئيوؤء"
# where the plain text has other letters as well, with those of the marked text
OTHER_LETTERS = {
    "2:245": ("قبضبسط", "قبضبصط"),
    "7:69": ("خلقبسطت", "خلقبصطت"),
    "21:88": ("كننجل", "كنجل"),  # one of them is only a mark
}
# {surah: (its name in the text of the Complex, ours)}. This is the only name there that has
# a mark, and ours are all without
OTHER_NAMES = {55: ("الرحمٰن", "الرحمن")}
# how much larger the page number in the margin is than the ayah numbers
PAGE_NUMBER_SIZE = 1.4
# the smallest and largest a single dot of a title is, across and down
TITLE_DOT = (1.9, 2.4)
# the names of two juz are the same when no shape differs by more than this in size
SAME_NAME = 0.6


def read_json(file):
    """Return what is in a JSON file, without what Python would quietly let through."""

    def make_record(pairs):
        record = dict(pairs)
        if len(record) != len(pairs):
            raise ValueError(f"{file} has a name twice in {sorted(record)}")
        # none of the files have these, and Python takes true for 1
        if any(isinstance(value, bool) for value in record.values()):
            raise ValueError(f"{file} has true or false in {record}")
        return record

    def stop(name):
        raise ValueError(f"{file} has {name} as a number")

    content = file.read_text(encoding="utf-8")
    return json.loads(content, object_pairs_hook=make_record, parse_constant=stop)


@cache
def load_words():
    words = read_json(ROOT_DIR / "data" / "words.json")
    return {int(number): page for number, page in words.items()}


def check_text(words):
    """Return the ayahs whose words aren't those of the King Fahd Complex text."""
    ours = {}
    for _, page in sorted(words.items()):
        for line in page["lines"]:
            for ayah in line.get("ayahs", []):
                key = f"{ayah['surah']}:{ayah['ayah']}"
                ours.setdefault(key, []).extend(text for _, text in ayah["words"])
    return [
        key
        for key, ayah in read_text.read_text().items()
        if ayah.words != ours.pop(key, [])
    ] + list(ours)


# --- the HTML pages ----------------------------------------------------------------


class PageParser(HTMLParser):
    """Collect [classes of a line, surah, [(ayah, class, character)]] from a page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lines, self.open, self.css, self.stray = [], [], "", ""

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag != "meta":
            self.open.append((tag, attrs))
        if tag == "div" and "line" in attrs.get("class", "").split():
            surah = attrs.get("data-surah")
            self.lines.append((attrs["class"], surah and int(surah), []))

    def handle_endtag(self, tag):
        if self.open.pop()[0] != tag:
            raise ValueError(f"a {tag} is closed too early")

    def handle_data(self, data):
        tag, attrs = self.open[-1] if self.open else ("", {})
        if tag == "style":
            self.css += data
        elif tag == "span":
            ayahs = [a["data-ayah"] for _, a in self.open if "data-ayah" in a]
            self.lines[-1][2].append((*ayahs, attrs["class"], data))
        elif tag != "title":
            self.stray += data.strip()


def expected_lines(page):
    lines = []
    for line in page["lines"]:
        if line["type"] != "text":
            words = [("word", line["code"])]
            lines.append((f"line {line['type']}", line["surah"], words))
            continue
        words = []
        for part in line["ayahs"]:
            key = f"{part['surah']}:{part['ayah']}"
            words += [(key, "word", code) for code, _ in part["words"]]
            if "marker" in part:
                words.append((key, "marker", part["marker"]))
        lines.append(("line", None, words))
    return lines


def check_html(page_number, page, html):
    """Return what is wrong with an HTML page."""
    parser = PageParser()
    parser.feed(html)
    problems = []
    if parser.open or parser.stray:
        problems.append("has something else in it")
    if parser.lines != expected_lines(page):
        problems.append("doesn't have the words of data/words.json")

    fonts = dict(
        re.findall(
            r'font-family: (\w+); src: url\("\.\./\.\./fonts/woff2/([\w-]+)\.woff2"\)',
            html,
        )
    )
    expected = {"heading": line["font"] for line in page["lines"] if "font" in line}
    if fonts != {"page": page["font"], **expected}:
        problems.append("uses other fonts")
    css = re.sub(r"/\*.*?\*/", "", parser.css)
    rules = [
        "direction: rtl; unicode-bidi: bidi-override;",
        "text-align: center; white-space: nowrap;",
        ".title, .basmala { font-family: heading; }",
    ]
    if (
        any(rule not in css for rule in rules)
        or css.count("font-family") != len(fonts) + 1
    ):
        problems.append("sets its lines in another way")
    # a page has to be as wide and as high as in the drawings, where 1em is 20.48
    width, height = (235, 235) if page_number in OPENING_PAGES else (345, 550)
    [page_width] = re.findall(r"\.page \{ width: ([\d.]+)em", css)
    [padding] = re.findall(r"padding: ([\d.]+)em 0;", css)
    [line_height] = re.findall(r"\.line \{ height: ([\d.]+)em", css)
    [spacing] = re.findall(r"vw\) / ([\d.]+) page;", css)
    line_count = 7 if page_number in OPENING_PAGES else 15
    sizes = [float(page_width) * 20.48 - width]
    if page_number not in OPENING_PAGES:  # those have an extra line for the title
        whole = 2 * float(padding) + line_count * float(line_height)
        sizes.append(whole * 20.48 - height)
    if spacing != line_height or np.abs(sizes).max() > 0.001:
        problems.append("has another size")
    return problems


# --- the drawings ------------------------------------------------------------------


def read_numbers(page_number):
    """Return [(digits, x, y, line)] for the ayah numbers on a cleaned page."""
    page = verify_text.recognise_page(page_number)
    # exact edges, because the points of recognise_page are only samples
    file = OUTPUT_DIR / f"{page_number:03}" / "page.svg"
    around = verify_pages.edges(verify_pages.read_rendered(file)[1])
    numbers = []
    for marker in range(page["markers"].max() + 1):
        here = page["markers"] == marker
        outside = np.where(here & (page["parents"] < 0))[0]
        middles = (page["low"][outside, 0] + page["high"][outside, 0]) / 2
        digits = "".join(page["names"][outside[np.argsort(middles)]])
        low, high = around[here][:, :2].min(axis=0), around[here][:, 2:].max(axis=0)
        [line] = set(page["lines"][here].tolist())
        numbers.append((digits, *((low + high) / 2).tolist(), line))
    return numbers


def read_margins(page_number):
    """Return the points of every black outline in the margins of an original page."""
    size, corner = verify_pages.text_area(page_number)
    outlines = []
    for shape, _ in verify_pages.read_original(read_ai.read_file(page_number)):
        if shape.fill != verify_pages.BLACK:
            continue
        closed = np.vstack([shape.curve, shape.curve[:1]])
        outline = verify_text.sample_outline(closed) - corner
        if (outline.max(axis=0) < 0).any() or (outline.min(axis=0) > size).any():
            outlines.append(outline)
    return np.array(outlines)


def read_page_numbers(margins):
    """Return {page: the number printed under it}."""
    numbers = {}
    under = {
        n: outlines[outlines[..., 1].min(axis=1) > verify_pages.STANDARD_SIZE[1]]
        for n, outlines in margins.items()
    }
    names = verify_text.recognise(
        np.concatenate(list(under.values())), "digits", PAGE_NUMBER_SIZE
    )
    start = 0
    for number, outlines in under.items():
        on_page = names[start : start + len(outlines)]
        start += len(outlines)
        order = np.argsort(outlines[..., 0].mean(axis=1))
        parents = verify_text.find_parents(outlines)
        numbers[number] = "".join(on_page[i] for i in order if parents[i] < 0)
    return numbers


def read_juz(margins):
    """Return {page: its juz}, counting how often the name above the page changes."""
    juz, previous, found = 1, None, {}
    for number, outlines in sorted(margins.items()):
        middles = outlines.mean(axis=1)
        above = (middles[:, 1] < 0) & (
            middles[:, 0] > 0.7 * verify_pages.STANDARD_SIZE[0]
        )
        name = np.sort(np.ptp(outlines[above], axis=1), axis=0)
        if previous is not None and (
            name.shape != previous.shape or np.abs(name - previous).max() > SAME_NAME
        ):
            juz += 1
        previous, found[number] = name, juz
    return found


# --- the page files ----------------------------------------------------------------


def find_boxes(page_number, page, corners):
    """Return {line: [(left, right)]} for its words and ayah numbers, as the fonts set them.

    corners has the left side of the ornament of every ayah on the page.
    """
    font = verify_fonts.open_font(page["font"])[0]
    names, size = font.getBestCmap(), 20.48 / font["head"].unitsPerEm
    is_opening = page_number in OPENING_PAGES
    page_width, ornament = (235, 13.93) if is_opening else (345, 17.2)
    boxes = {}
    for number, line in enumerate(page["lines"], 0 if is_opening else 1):
        placed, x = [], 0
        for part in line.get("ayahs", []):
            codes = [(code, None) for code, _ in part["words"]]
            if "marker" in part:
                codes.append((part["marker"], corners[part["surah"], part["ayah"]]))
            for code, corner in codes:
                width = font["hmtx"][names[ord(code)]][0] * size
                placed.append([x - width, x, corner])
                x -= width
        for box in placed:
            box[:2] = [side + (page_width - x) / 2 for side in box[:2]]
        # an ornament takes the space that it needs from the words next to it
        for i, (left, right, corner) in enumerate(placed):
            if corner is None:
                continue
            is_last = i == len(placed) - 1
            placed[i][0] = corner if is_last else min(left, corner)
            placed[i][1] = max(right, corner + ornament)
            if i:
                placed[i - 1][0] = placed[i][1]
            if not is_last:
                placed[i + 1][1] = placed[i][0]
        boxes[number] = [(left, right) for left, right, _ in placed]
    return boxes


def expected_page(page_number, page, numbers, saved, texts):
    """Return what has to be in the file of a page.

    Only the places of the ornaments and frames are taken from it, because verify_ornaments.py
    compares those with the original pages.
    """
    is_opening = page_number in OPENING_PAGES
    width, height, top, count = (235, 235, 20, 7) if is_opening else (345, 550, 6, 15)
    pitch = (height - 2 * top) / count
    corners = {
        (ayah["surah"], ayah["number"]): ayah["marker"]
        for line in saved["lines"]
        for ayah in line.get("ayahs", [])
        if "marker" in ayah
    }
    left = {key: marker["ornament_x"] for key, marker in corners.items()}
    boxes = find_boxes(page_number, page, left)
    counts, lines = {}, []
    for number, line in enumerate(page["lines"], 0 if is_opening else 1):
        svg = f"{page_number:03}/{number}.svg" if number else None
        _, svg_y, _, svg_height = (
            verify_pages.read_rendered(OUTPUT_DIR / svg)[0] if svg else [None] * 4
        )
        record = {
            "number": number,
            "type": line["type"],
            # lower on the first two pages, by as much as their lines are closer together
            "y": top + (538 / 15 - pitch) / 2 + pitch * (number - 1) if svg else None,
            "height": pitch if svg else None,
            "svg": svg,
            "svg_y": svg_y,
            "svg_height": svg_height,
        }
        lines.append(record)
        if line["type"] != "text":
            record |= {name: line[name] for name in ("surah", "font", "code")}
            if line["type"] == "title":
                places = ("frame_x", "frame_y")
                found = saved["lines"][len(lines) - 1]
                record |= {k: found.get(k) for k in places}
                if not svg and any(record[k] is not None for k in places):
                    raise ValueError(f"page {page_number} has a frame in its border")
            continue
        on_line, record["ayahs"] = iter(boxes[number]), []
        for part in line["ayahs"]:
            key, words, used = (part["surah"], part["ayah"]), [], []
            for code, text in part["words"]:
                kind = SIGNS.get(text, "word")
                position = None
                if kind == "word":
                    position = counts[key] = counts.get(key, 0) + 1
                used.append(next(on_line))
                word = {"position": position, "type": kind, "text": text, "code": code}
                word |= {"x": used[-1][0], "width": used[-1][1] - used[-1][0]}
                words.append(word)
            ayah = {"surah": key[0], "number": key[1], "words": words}
            ayah["juz"] = texts[f"{key[0]}:{key[1]}"].juz
            if "marker" in part:
                used.append(next(on_line))
                # the number that is drawn on this line and reads as this ayah
                [(x, y)] = [
                    (x, y)
                    for digits, x, y, line_number in numbers
                    if (digits, line_number) == (str(key[1]), number)
                ]
                place = {k: corners[key][k] for k in ("ornament_x", "ornament_y")}
                codes = {"code": part["marker"], "plain_code": part["number"]}
                ayah["marker"] = codes | place | {"x": x, "y": y}
            ayah["x"], ayah["width"] = used[-1][0], used[0][1] - used[-1][0]
            record["ayahs"].append(ayah)
    return {
        "number": page_number,
        "width": width,
        "height": height,
        "svg": f"{page_number:03}/page.svg",
        "font": page["font"],
        "ornament_width": 13.93 if is_opening else 17.2,
        "ornament_height": 18.45 if is_opening else 22.78,
        "lines": lines,
    }


def find_differences(expected, found, path=()):
    """Return the paths to what is different in two values from JSON files."""
    if isinstance(expected, dict) and isinstance(found, dict):
        if set(expected) != set(found):
            return [path]
        pairs = [(key, expected[key], found[key]) for key in expected]
    elif isinstance(expected, list) and isinstance(found, list):
        if len(expected) != len(found):
            return [path]
        pairs = [(i, *pair) for i, pair in enumerate(zip(expected, found))]
    # true is an int as well, and 1.0 is equal to 1
    elif type(expected) is float and type(found) in (int, float):
        is_number = path[-2:] in (("marker", "x"), ("marker", "y"))
        limit = POSITION_TOLERANCE if is_number else ROUNDING
        return [] if abs(expected - found) <= limit else [path]
    else:
        is_same = type(expected) is type(found) and expected == found
        return [] if is_same else [path]
    return [p for key, *pair in pairs for p in find_differences(*pair, (*path, key))]


def check_boxes(page_number, saved):
    """Return the words that aren't drawn in the box that is saved for them."""
    names = {line["font"] for line in saved["lines"] if "font" in line} | {
        saved["font"]
    }
    fonts = {name: verify_fonts.open_font(name) for name in names}
    # verify_fonts.py compares the letters of each word with the finished page
    drawn = [w for w in verify_fonts.set_page(page_number, fonts) if w.text]
    boxes = [
        (line, word)
        for line in saved["lines"]
        for ayah in line.get("ayahs", [])
        for word in ayah["words"]
    ]
    if len(drawn) != len(boxes):
        return ["other words"]
    problems = []
    for word, (line, box) in zip(drawn, boxes):
        points = np.vstack([curve for _, curve in word.contours])
        x, y = (points.min(axis=0) + points.max(axis=0)) / 2
        is_inside = (
            box["x"] < x < box["x"] + box["width"]
            and line["y"] < y < line["y"] + line["height"]
        )
        if (word.line, word.text) != (line["number"], box["text"]) or not (
            is_inside or SAJDA_LINE in word.text
        ):
            problems.append(f"{word.text} outside of its box on line {word.line}")
    return problems


def check_page_file(page_number):
    """Return (the page file, what is wrong with it)."""
    file = OUTPUT_DIR / f"{page_number:03}" / "page.json"
    saved = read_json(file)
    page, numbers = load_words()[page_number], read_numbers(page_number)
    expected = expected_page(page_number, page, numbers, saved, read_text.read_text())
    problems = [
        f"another {'.'.join(map(str, path)) or 'content'}"
        for path in find_differences(expected, saved)
    ]
    return saved, problems or check_boxes(page_number, saved)


# --- the database ------------------------------------------------------------------


def read_database(file):
    """Return {table: [{column: value}]}."""
    database = sqlite3.connect(f"file:{file}?mode=ro", uri=True)
    database.row_factory = sqlite3.Row
    try:
        if [tuple(row) for row in database.execute("PRAGMA integrity_check")] != [
            ("ok",)
        ]:
            raise ValueError("the database is damaged")
        if database.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("the database refers to rows that don't exist")
        names = database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            name: [dict(row) for row in database.execute(f"SELECT * FROM {name}")]
            for (name,) in names.fetchall()
        }
    finally:
        database.close()


def pages_of_database(tables):
    """Return {page: what is in its file}, made from the rows of the database.

    What is the same everywhere isn't in the database, such as the names of the files.
    """
    pages, lines, parts = {}, {}, {}
    for row in tables["page"]:
        svg = f"{row['number']:03}/page.svg"
        pages[row["number"]] = row | {"svg": svg, "lines": []}
    ayahs = {(row["surah"], row["number"]): row for row in tables["ayah"]}
    for row in sorted(tables["line"], key=lambda row: (row["page"], row["number"])):
        line = {k: v for k, v in row.items() if k != "page"}
        has_svg = row["number"] > 0
        line["svg"] = f"{row['page']:03}/{row['number']}.svg" if has_svg else None
        line["svg_height"] = 50 if has_svg else None
        if line["type"] == "text":
            if any(line.pop(name) is not None for name in ("surah", "code")):
                raise ValueError("a line of text has a character for all of it")
            line["ayahs"] = []
        else:
            line |= {"code": chr(line["code"]), "font": "QuranPages-Headings"}
        if line["type"] != "title":
            if any(line.pop(name) is not None for name in ("frame_x", "frame_y")):
                raise ValueError("a line that isn't a title has a frame")
        lines[row["page"], row["number"]] = line
        pages[row["page"]]["lines"].append(line)
    numbers = set()
    for row in sorted(tables["word"], key=lambda row: row["id"]):
        place, key = (row["page"], row["line"]), (row["surah"], row["ayah"])
        line, ayah = lines[place], ayahs[key]
        if (row["y"], row["height"]) != (line["y"], line["height"]):
            raise ValueError(f"word {row['id']} isn't as high as its line")
        if (key, place) not in parts:
            part = {"surah": key[0], "number": key[1], "juz": ayah["juz"], "words": []}
            parts[key, place] = part | {"right": row["x"] + row["width"]}
            line["ayahs"].append(parts[key, place])
        part = parts[key, place]
        if "marker" in part:
            raise ValueError(f"word {row['id']} is after the number of its ayah")
        # the last one is the furthest to the left
        part |= {"x": row["x"], "width": round(part["right"] - row["x"], 2)}
        if row["type"] != "number":
            word = {k: row[k] for k in ("position", "type", "text", "x", "width")}
            part["words"].append(word | {"code": chr(row["code"])})
            continue
        if key in numbers or place != (ayah["page"], ayah["line"]):
            raise ValueError(f"word {row['id']} is a number in another place")
        if row["text"] != arabic_number(key[1]):
            raise ValueError(f"word {row['id']} is another number")
        if round(part["words"][-1]["x"] - row["x"], 2) != row["width"]:
            raise ValueError(f"word {row['id']} has another width")
        numbers.add(key)
        part["marker"] = {
            "code": chr(row["code"]),
            "plain_code": chr(ayah["plain_code"]),
            "ornament_x": ayah["ornament_x"],
            "ornament_y": ayah["ornament_y"],
        }
    for part in parts.values():
        del part["right"]
    return pages


def arabic_number(number):
    """Return a number in the digits of the mushaf, which aren't those of Persian."""
    return "".join(chr(ord("٠") + int(digit)) for digit in str(number))


def read_in_order(pages):
    """Return (page, line, surah, ayah, text) of all words, signs and numbers, as read."""
    found = []
    for page_number, page in sorted(pages.items()):
        for line in page["lines"]:
            for ayah in line.get("ayahs", []):
                place = page_number, line["number"], ayah["surah"], ayah["number"]
                found += [(*place, word["text"]) for word in ayah["words"]]
                if "marker" in ayah:
                    found.append((*place, arabic_number(ayah["number"])))
    return found


def check_order(rows, pages):
    """Check that the words have the order of the pages, also from one line to the next."""
    names = "page", "line", "surah", "ayah", "text"
    found = [
        tuple(row[name] for name in names)
        for row in sorted(rows, key=lambda row: row["id"])
    ]
    expected = read_in_order(pages)
    if len(found) != len(expected):
        return [f"the database has {len(found):,} words instead of {len(expected):,}"]
    wrong = [i for i, pair in enumerate(zip(found, expected), 1) if pair[0] != pair[1]]
    if wrong:
        return [f"{len(wrong):,} words aren't in order, from word {wrong[0]}"]
    return []


def without_middles(page):
    """Return what is in a page file without the middles of the ayah numbers."""

    def change(ayah):
        if "marker" not in ayah:
            return ayah
        marker = {k: v for k, v in ayah["marker"].items() if k not in ("x", "y")}
        return ayah | {"marker": marker}

    lines = [
        line | {"ayahs": list(map(change, line["ayahs"]))} if "ayahs" in line else line
        for line in page["lines"]
    ]
    return page | {"lines": lines}


def consonants(text):
    """Return the letters of a text that are written in the same way in every spelling."""
    letters = re.sub(rf"[^\u0621-\u063a\u0641-\u064a]|[{OTHER_SPELLINGS}]", "", text)
    # such as in the word for night, which the mushaf writes with one of these
    return re.sub("ل+", "ل", letters.replace("ة", "ت"))


def check_database(tables, pages, surahs, texts):
    """Compare the rows of the database with the page files, the surahs and the text."""
    names = {"surah", "page", "line", "ayah", "word"}
    if set(tables) != names or len(tables["ayah"]) != len(texts):
        return ["the database has other tables or ayahs"]
    try:
        made = pages_of_database(tables)
    except (KeyError, TypeError, ValueError) as error:
        return [f"the database doesn't have whole pages: {error!r}"]
    problems = [
        f"the database has another page {number}"
        for number in sorted(set(made) | set(pages))
        if number not in made
        or number not in pages
        or made[number] != without_middles(pages[number])
    ]
    left_out = "ayah_pages", "title_y"
    saved = [{k: v for k, v in s.items() if k not in left_out} for s in surahs]
    if tables["surah"] != saved:
        problems.append("the database has other surahs")
    if [row["id"] for row in tables["word"]] != [
        i + 1 for i in range(len(tables["word"]))
    ]:
        problems.append("the words of the database aren't numbered in order")
    problems += check_order(tables["word"], pages)
    for row, (key, ayah) in zip(tables["ayah"], texts.items()):
        expected = (*map(int, key.split(":")), " ".join(ayah.words))
        expected += (ayah.plain_text, ayah.juz, ayah.page, ayah.last_line)
        columns = "surah", "number", "text", "plain_text", "juz", "page", "line"
        if tuple(row[name] for name in columns) != expected:
            problems.append(f"the database has another ayah {key}")
        plain, marked = consonants(ayah.plain_text), consonants(expected[2])
        if plain.replace(*OTHER_LETTERS.get(key, ("", ""))) != marked:
            problems.append(f"the plain text of {key} has other letters")
    return problems


def check_surahs(words, surahs, rendered_surahs, juz):
    """Check the surahs against the drawn pages.

    verify_looks.py checks that the titles are drawn on these lines, and verify_text.py that the text after each is that of the surah.
    """
    problems = []
    titles, ayah_pages = {}, {}
    for n, page in words.items():
        for i, line in enumerate(page["lines"], 1):
            if line["type"] == "title":
                titles[line["surah"]] = (n, i)
            for part in line.get("ayahs", []):
                if "marker" in part:
                    ayah_pages.setdefault(part["surah"], []).append(n)
    for surah, rendered in zip(surahs, rendered_surahs):
        number = surah["number"]
        page, line = titles[number]
        if (surah["page"], surah["ayah_count"]) != (
            page,
            len(ayah_pages[number]),
        ):
            problems.append(f"surah {number} has another page or number of ayahs")
        if page not in OPENING_PAGES:
            top = 6 + (line - 1) * 538 / 15
            if not top < rendered["title_y"] < top + 538 / 15:
                problems.append(f"the title of surah {number} is somewhere else")
        elif rendered["title_y"] is not None:
            problems.append(f"the title of surah {number} isn't in the SVGs")
        if surah["juz"] != juz.get(page, 1):
            problems.append(f"surah {number} is in another juz")
        added = {"title_y": rendered.get("title_y"), "ayah_pages": ayah_pages[number]}
        if find_differences(surah | added, rendered):
            problems.append(f"output/surah.json has another surah {number}")
    if [s["number"] for s in surahs] != sorted(titles) or len(rendered_surahs) != 114:
        problems.append("the surahs aren't complete")
    return problems


def read_title_marks(title):
    """Return how many (dots, hamzas) are drawn in a title."""
    font, glyphs, characters = verify_fonts.open_font(title["font"])
    pen = RecordingPen()
    glyphs[characters[ord(title["code"])]].draw(pen)
    is_opening = title["surah"] in OPENING_PAGES
    size = 20.48 / font["head"].unitsPerEm
    size /= verify_text.OPENING_SCALE if is_opening else 1
    curves = [curve * (size, -size) for _, curve in verify_fonts.flatten(pen.value)]
    outlines = np.array([verify_letters.sample(curve) for curve in curves])
    names = verify_text.recognise(outlines)
    # holes go the other way around from the letters they are in
    areas = np.array([signed_area(outline) for outline in outlines])
    is_solid = np.sign(areas) == np.sign(areas[np.abs(areas).argmax()])
    sizes = np.ptp(outlines, axis=1)
    low, high = TITLE_DOT
    is_dot = ((sizes > low) & (sizes < high)).all(axis=1) & is_solid
    dots = is_dot.sum() + 2 * (names[is_solid] == "two dots").sum()
    return int(dots), int((names[is_solid] == "hamza").sum())


def check_names(words, surahs):
    """Check the names of the surahs against the text of the Complex and the titles."""
    titles = {
        line["surah"]: line
        for page in words.values()
        for line in page["lines"]
        if line["type"] == "title"
    }
    problems = []
    official = read_text.read_names()
    if [surah["number"] for surah in surahs] != sorted(official):
        problems.append("the text has names for other surahs")
    for surah in surahs:
        number, name = surah["number"], official.get(surah["number"])
        # a difference that isn't there anymore has to go from the list
        theirs, ours = OTHER_NAMES.get(number, (name, name))
        if (theirs, ours) != (name, surah["name_arabic"]):
            problems.append(f"surah {number} has another name in the text")
        expected = verify_text.expected_shapes(
            "سورة" + surah["name_arabic"].replace(" ", "")
        )
        drawn = read_title_marks(titles[surah["number"]])
        if drawn != (expected["dots"], expected["hamza"]):
            problems.append(f"the name of surah {surah['number']} isn't as it is drawn")
    return problems


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    read_ai.check_file()
    words = load_words()
    surahs, rendered = read_json(SURAHS_FILE), read_json(OUTPUT_DIR / "surah.json")
    problems = []
    for n in PAGES:
        html = (OUTPUT_DIR / f"{n:03}" / "page.html").read_text(encoding="utf-8")
        problems += [f"{n:03}/page.html {p}" for p in check_html(n, words[n], html)]

    standard = [n for n in PAGES if n not in OPENING_PAGES]
    with Pool() as pool:
        files = dict(zip(PAGES, pool.map(check_page_file, PAGES, 4)))
        margins = dict(zip(standard, pool.map(read_margins, standard, 4)))
    problems += [f"{n:03}/page.json has {p}" for n in PAGES for p in files[n][1]]
    pages = {n: page for n, (page, _) in files.items()}
    for n, printed in read_page_numbers(margins).items():
        if printed != str(n):
            problems.append(f"the original of page {n} has {printed} printed under it")
    juz, texts = read_juz(margins), read_text.read_text()
    if max(juz.values()) != 30:
        problems.append(f"found {max(juz.values())} juz")
    # a few pages have the end of one juz and the start of the next
    on_pages = {}
    for ayah in texts.values():
        on_pages.setdefault(ayah.page, set()).add(ayah.juz)
    problems += [
        f"page {n} is in another juz" for n in juz if juz[n] not in on_pages[n]
    ]

    tables = read_database(DATABASE_FILE)
    problems += check_database(tables, pages, rendered, texts)
    problems += [f"{key} doesn't have its text" for key in check_text(words)]
    problems += check_surahs(words, surahs, rendered, juz)
    problems += check_names(words, surahs)
    for problem in problems:
        print(problem)
    if problems:
        raise SystemExit(1)
    words_found = sum(row["type"] != "number" for row in tables["word"])
    print(
        f"All {len(PAGES)} web pages and page files are right, and so are the "
        f"{words_found:,} words, {len(tables['ayah']):,} ayahs, "
        f"{len(tables['line']):,} lines and {len(tables['surah'])} surahs of the database. "
        "The page numbers printed on the originals are too"
    )


if __name__ == "__main__":
    main()
