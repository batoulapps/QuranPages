"""Make mistakes on purpose, and see that the checks notice them."""

import hashlib
import io
import copy
import json
import re
import shutil
import sqlite3

import get_sources
import line_split
import numpy as np
import optimize
import pypdf
import pytest
import read_ai
import read_text
import render_words
import verify
import verify_browser
import verify_fonts
import verify_letters
import verify_lines
import verify_ornaments
import verify_outputs
import verify_pages
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
)

WORDS = render_words.load_words()


@pytest.fixture(scope="module")
def page_50():
    """A page with a title and a basmala, and white shapes behind the title."""
    folder = verify_pages.OUTPUT_DIR
    if not (folder / "050" / "page.svg").is_file():
        optimize.optimize_pages()
    if not (folder / "050" / "1.svg").is_file():
        line_split.split_pages([50])
    return verify_pages.read_page(50)


def compare(original, cleaned, lines):
    return verify_pages.compare_page(50, original, cleaned, lines)[0]


def shift(shape, distance):
    return shape._replace(points=shape.points + distance, curve=shape.curve + distance)


def test_page_matches_its_original(page_50):
    assert compare(*page_50) == []


@pytest.mark.parametrize("index", range(0, 1300, 100))
def test_page_check_notices_changed_shapes(page_50, index):
    original, cleaned, lines = page_50
    shape, others = cleaned[index], cleaned[:index] + cleaned[index + 1 :]

    assert "isn't in the cleaned page" in compare(original, others, lines)[0]
    assert compare(original, [*others, shift(shape, 0.1)], lines)
    assert "1 shapes aren't in the original" in compare(
        original, [*cleaned, shift(shape, 0.1)], lines
    )


def test_page_check_notices_hidden_text(page_50):
    original, cleaned, lines = page_50
    text = [i for i, (s, _) in enumerate(original) if s.fill == verify_pages.BLACK][-1]
    shape, rule = original[text]

    # something white that is drawn on top
    cover = shape._replace(fill=verify_pages.WHITE, path=shape.path + 1)
    problems = compare([*original, (cover, rule)], cleaned, lines)
    assert problems == ["something is drawn over the text of the original"]

    # a clip path that cuts off a part
    low, high = shape.curve.min(axis=0), shape.curve.max(axis=0)
    changed = original.copy()
    changed[text] = (shape._replace(clips=((low + 0.5, high),)), rule)
    assert compare(changed, cleaned, lines) == ["the original cuts off 0.50 of a shape"]


def test_page_check_notices_filled_holes(page_50):
    original, cleaned, lines = page_50
    # every shape is a path of its own, so none of them can be a hole
    apart = [shape._replace(path=i) for i, shape in enumerate(cleaned)]
    problems = compare(original, apart, lines)
    assert "a different part is filled in the cleaned page" in problems

    apart = [[shape._replace(path=i) for i, shape in enumerate(x)] for x in lines]
    problems = compare(original, cleaned, apart)
    assert problems == ["a different part is filled in the lines"]


def test_page_check_notices_joined_and_split_paths(page_50):
    original, cleaned, lines = page_50
    # a hole is over the shape that it is in, so they have to be in the same path
    around = verify_pages.edges(cleaned)
    over = verify_pages.overlap(around, around) & ~np.eye(len(cleaned), dtype=bool)
    k = int(np.where(over.any(axis=1))[0][0])
    split = [s._replace(path=99) if i == k else s for i, s in enumerate(cleaned)]
    assert "paths are joined or split" in compare(original, split, lines)

    # but it doesn't matter for shapes that are apart, as the ayah number of page 86 is
    k = int(np.where(~over.any(axis=1))[0][0])
    split = [s._replace(path=99) if i == k else s for i, s in enumerate(cleaned)]
    assert compare(original, split, lines) == []


SQUARE = "0 0 0 1 k 1 0 0 1 10 20 cm 0 0 m 3 0 l 3 3 l 0 3 l h f*"


def make_original(drawing=SQUARE, opacity=1, layer="/ON", height=547.086):
    """Return a PDF like the Illustrator files, with a small drawing."""
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(382.677, height)
    stream = DecodedStreamObject()
    stream.set_data(drawing.encode())
    page[NameObject("/Contents")] = writer._add_object(stream)
    state = DictionaryObject({NameObject("/ca"): FloatObject(opacity)})
    states = DictionaryObject({NameObject("/GS0"): state})
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/ExtGState"): states}
    )
    shown = DictionaryObject(
        {NameObject(layer): ArrayObject([writer._add_object(DictionaryObject())])}
    )
    writer.root_object[NameObject("/OCProperties")] = DictionaryObject(
        {NameObject("/D"): shown}
    )
    file = io.BytesIO()
    writer.write(file)
    return file.getvalue()


def test_originals_are_read_in_page_units():
    [(shape, rule)] = verify_pages.read_original(make_original())

    assert (shape.fill, rule, shape.clips) == (verify_pages.BLACK, "evenodd", ())
    corners = (np.array([(10, 20), (13, 20), (13, 23), (10, 23)]) * (1, -1)) + (
        0,
        547.086,
    )
    np.testing.assert_allclose(shape.points, corners * 4 / 3)


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"drawing": SQUARE.replace("0 0 0 1 k", "0 1 1 0 k")}, "unexpected color"),
        ({"drawing": SQUARE.replace("0 0 0 1 k", "")}, "has no color"),
        ({"drawing": SQUARE.replace("f*", "S")}, "unexpected S"),
        ({"drawing": SQUARE.replace("f*", "")}, "isn't complete"),
        ({"drawing": f"/GS0 gs {SQUARE}", "opacity": 0.5}, "isn't opaque"),
        ({"drawing": f"0 0 m 9 0 l 5 9 l W n {SQUARE}"}, "isn't a rectangle"),
        ({"layer": "/OFF"}, "hidden layer"),
        ({"height": 500}, "another size"),
    ],
)
def test_page_check_rejects_what_it_does_not_know(changes, message):
    with pytest.raises(ValueError, match=message):
        verify_pages.read_original(make_original(**changes))


@pytest.mark.parametrize("page_number", [1, 2])
def test_title_check_notices_mistakes(page_number):
    original = verify_pages.read_original(read_ai.read_file(page_number))
    title = verify_pages.read_title(page_number)

    def compare_title(outlines):
        return verify_pages.compare_title(outlines, original, page_number)

    assert compare_title(title) == []
    assert compare_title(title[1:])
    moved = tuple(points + 0.1 for points in title[3])
    assert compare_title([*title[:3], moved, *title[4:]])
    assert compare_title(verify_pages.read_title(3 - page_number))


@pytest.fixture(scope="module")
def html(tmp_path_factory):
    folder = tmp_path_factory.mktemp("html")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(render_words, "OUTPUT_DIR", folder)
        render_words.render_page(50)
    return (folder / "050" / "page.html").read_text(encoding="utf-8")


def test_html_check_notices_mistakes(html):
    def check(content):
        return verify_outputs.check_html(50, WORDS[50], content)

    assert check(html) == []
    codes = re.findall('<span class="word">(&#x[0-9a-f]+;)', html)
    swapped = html.replace(codes[5], "x").replace(codes[6], codes[5])
    assert check(swapped.replace("x</span>", f"{codes[6]}</span>"))
    assert check(html.replace(f'<span class="word">{codes[9]}</span>', ""))
    assert check(html.replace('data-ayah="3:2"', 'data-ayah="3:3"'))
    # a number without its ornament
    assert check(re.sub('marker">&#x[0-9a-f]+;', 'marker">&#xf000;', html, count=1))
    assert check(html.replace("QuranPages-040-052", "QuranPages-053-065"))
    assert check(html.replace("direction: rtl; ", ""))
    assert check(html.replace("</body>", "word</body>"))
    assert check(re.sub(r"height: [\d.]+em", "height: 1.8em", html))


def change(content, path, value):
    """Return a copy of what is in a JSON file, with another value in one place."""
    content = copy.deepcopy(content)
    *path, last = path
    inside = content
    for key in path:
        inside = inside[key]
    inside[last] = value
    return content


def test_page_file_check_notices_mistakes():
    file = verify_outputs.OUTPUT_DIR / "050" / "page.json"
    saved = json.loads(file.read_text(encoding="utf-8"))
    texts, numbers = read_text.read_text(), verify_outputs.read_numbers(50)

    def check(*path, value):
        found = change(saved, path, value)
        page = verify_outputs.expected_page(50, WORDS[50], numbers, found, texts)
        return verify_outputs.find_differences(page, found)

    ayah = ("lines", 2, "ayahs", 1)
    word = (*ayah, "words", 3)
    assert check("width", value=345) == []
    for path, value in (
        (("font",), "QuranPages-053-065"),
        (("lines", 0, "code"), "\ue000"),
        (("lines", 2, "svg"), "050/4.svg"),
        (("lines", 2, "svg_y"), 80),
        (("lines", 2, "y"), 77.8),
        ((*ayah, "juz"), 4),
        ((*ayah, "width"), 170.0),
        ((*word, "text"), "x"),
        ((*word, "code"), "\ue530"),
        ((*word, "position"), 5),
        ((*word, "x"), 222.7),
        ((*ayah, "marker", "plain_code"), "\uf000"),
        ((*ayah, "marker", "x"), 126.5),
        # Python takes these for the same number
        (("number",), 50.0),
        (("lines", 0, "number"), True),
        (("lines", 2, "y"), None),
    ):
        assert check(*path, value=value) == [path]
    # the boxes next to an ornament end where it starts
    assert check(*ayah, "marker", "ornament_x", value=118.1)
    assert check("lines", value=saved["lines"][1:]) == [("lines",)]


@pytest.mark.parametrize(
    "content, message",
    [
        ('{"number": 1, "number": 1}', "has a name twice"),
        ('[{"lines": [{"number": true}]}]', "has true or false"),
        ('{"x": NaN}', "has NaN as a number"),
        ('{"x": -Infinity}', "has -Infinity as a number"),
    ],
)
def test_json_is_read_strictly(tmp_path, content, message):
    file = tmp_path / "page.json"
    file.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError, match=message):
        verify_outputs.read_json(file)


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), "1.0"])
def test_positions_are_numbers(value):
    assert verify_outputs.find_differences({"x": 1.0}, {"x": 1}) == []
    assert verify_outputs.find_differences({"x": 1.0}, {"x": value}) == [("x",)]


def test_box_check_notices_words_outside_of_their_box():
    file = verify_outputs.OUTPUT_DIR / "050" / "page.json"
    saved = json.loads(file.read_text(encoding="utf-8"))
    assert verify_outputs.check_boxes(50, saved) == []
    word = ("lines", 2, "ayahs", 1, "words", 3)
    assert verify_outputs.check_boxes(50, change(saved, (*word, "x"), 242.0))
    assert verify_outputs.check_boxes(50, change(saved, ("lines", 2, "y"), 113.6))


def test_database_check_notices_mistakes():
    texts = read_text.read_text()
    folder = verify_outputs.OUTPUT_DIR
    pages = {
        n: json.loads((folder / f"{n:03}" / "page.json").read_text("utf-8"))
        for n in range(1, 605)
    }
    surahs = json.loads((folder / "surah.json").read_text(encoding="utf-8"))
    tables = verify_outputs.read_database(verify_outputs.DATABASE_FILE)

    def check(table, row, **changes):
        rows = list(tables[table])
        rows[row] = rows[row] | changes
        changed = tables | {table: rows}
        return " ".join(verify_outputs.check_database(changed, pages, surahs, texts))

    assert verify_outputs.check_database(tables, pages, surahs, texts) == []
    assert "another page 1" in check("word", 3, text="x")
    assert "another page 1" in check("word", 1, x=0.0)
    assert "another page 1" in check("line", 2, svg_y=1)
    assert "isn't a title has a frame" in check("line", 2, frame_x=5.0)
    title = next(i for i, x in enumerate(tables["line"]) if x["type"] == "title" and i)
    assert "another page 2" in check("line", title, frame_y=5.0)
    assert "another page 1" in check("ayah", 1, ornament_x=20.1)
    assert "another page 1" in check("ayah", 1, plain_code=0xF0FF)
    assert "another page 1" in check("word", 4, code=0xE001)
    assert "another page 2" in check("page", 1, height=345)
    assert "other surahs" in check("surah", 1, ayah_count=285)
    assert "another ayah 1:2" in check("ayah", 1, text="x")
    assert "another ayah 1:2" in check("ayah", 1, plain_text="x")
    assert "isn't as high as its line" in check("word", 3, y=0.0)
    number = next(i for i, w in enumerate(tables["word"]) if w["type"] == "number")
    assert "is another number" in check("word", number, text="٢")
    assert "has another width" in check("word", number, width=1.0)
    assert "a number in another place" in check("ayah", 0, line=2)
    # the digit looks the same and has the same value, but is the one of Persian
    assert "is another number" in check("word", number, text="\u06f1")
    assert "aren't numbered in order" in check("word", -1, id=100000)
    # the number at the end of a line and the first word of the next one
    rows = list(tables["word"])
    first, second = rows[number], rows[number + 1]
    assert first["line"] != second["line"]
    rows[number : number + 2] = [
        second | {"id": first["id"]},
        first | {"id": second["id"]},
    ]
    swapped = tables | {"word": rows}
    assert verify_outputs.check_database(swapped, pages, surahs, texts) == [
        f"2 words aren't in order, from word {first['id']}"
    ]
    fewer = tables | {"word": tables["word"][:-1]}
    assert verify_outputs.check_database(fewer, pages, surahs, texts)


def test_plain_text_has_the_letters_of_the_ayahs():
    ayahs = read_text.read_text()
    text = ayahs["2:255"].plain_text
    marked = " ".join(ayahs["2:255"].words)
    assert text.startswith("الله لا إله إلا هو الحي القيوم")
    assert verify_outputs.consonants(text) == verify_outputs.consonants(marked)
    other = text.replace("الحي", "الخي")
    assert verify_outputs.consonants(other) != verify_outputs.consonants(marked)
    assert not any(set(a.plain_text) & set("\u0640\u200e") for a in ayahs.values())


def test_typo_of_the_plain_text_is_corrected():
    ayah = read_text.read_text()["24:33"]
    plain, marked = ayah.plain_text, " ".join(ayah.words)
    assert "ومن يكرههن فإن" in plain
    assert verify_outputs.consonants(plain) == verify_outputs.consonants(marked)
    typo = plain.replace("يكرههن", "يكرهن")
    assert verify_outputs.consonants(typo) != verify_outputs.consonants(marked)
    # the correction has to go when the download doesn't have the typo anymore
    with pytest.raises(ValueError, match="24:33"):
        read_text.correct("24:33", plain.split())


def test_line_check_notices_mistakes(page_50):
    folder = verify_lines.OUTPUT_DIR
    page = verify_lines.read_outlines(folder / "050" / "page.svg")
    files = {n: folder / "050" / f"{n}.svg" for n in range(1, 16)}
    lines = {n: verify_lines.read_outlines(file) for n, file in files.items()}
    numbers = verify_lines.match_lines(page, lines)
    assert set(numbers) == set(files)

    def match(shapes):
        return verify_lines.match_lines(page, {**lines, 3: shapes})

    assert match(lines[3][1:]) is None
    assert match([*lines[3], lines[3][0]]) is None
    assert match([[x + 0.001 for x in lines[3][0]], *lines[3][1:]]) is None

    # on another line, which the record of the checked split shows
    moved = {**lines, 3: lines[3][1:], 4: [*lines[4], lines[3][0]]}
    assert verify_lines.match_lines(page, moved) != numbers


def test_ornament_svg_check_notices_mistakes(monkeypatch):
    drawn, stretched = verify_ornaments.read_drawn(50)
    assert not stretched
    [first, *others] = verify_ornaments.read_ayahs(50)

    def check(ayah=first, **changes):
        changed = ayah | {"ornament": ayah["ornament"] | changes}
        return verify_ornaments.check_boxes([changed, *others], drawn)[0]

    assert check() == []
    assert check(x=first["ornament"]["x"] + 0.1)
    assert check(width=13.93, height=18.45)
    assert "is cut off" in check(first | {"line": "050/4.svg"})[0]
    assert "around its number" in check(first | {"x": first["x"] + 1})[0]
    assert "missing" in verify_ornaments.check_boxes(others, drawn)[0][0]

    assert verify_ornaments.check_outlined() < verify_ornaments.TOLERANCE
    size, contours = verify_ornaments.read_svg("ayah")
    monkeypatch.setattr(
        verify_ornaments, "read_svg", lambda name: (size, contours[:-1])
    )
    with pytest.raises(ValueError, match="isn't the ornament of the text font"):
        verify_ornaments.check_outlined()


def test_narrower_ornaments_are_compared_in_the_usual_size():
    assert verify_ornaments.check_page(445)[0] == []
    assert verify_ornaments.check_page(445)[2:4] == (13, 13)


def test_frame_check_notices_mistakes(monkeypatch):
    titles = verify_ornaments.read_titles(604)
    drawn = verify_ornaments.read_drawn_frames(604)
    assert len(titles) == len(drawn) == 3

    def check(**changes):
        changed = [titles[0] | changes, *titles[1:]]
        return " ".join(verify_ornaments.check_frames(changed, drawn)[0])

    assert check() == ""
    assert "isn't in the original" in check(frame_x=titles[0]["frame_x"] + 0.1)
    assert "missing" in verify_ornaments.check_frames(titles[1:], drawn)[0][0]
    file = verify_outputs.OUTPUT_DIR / titles[0]["svg"]
    title = [shape.curve for shape in verify_pages.read_rendered(file)[1]]
    corner = titles[0]["frame_x"], titles[0]["frame_y"]
    for name in ("surah-filled", "surah"):
        frame = [c + corner for c in verify_ornaments.read_svg(name)[1]]
        assert not verify_ornaments.touches(title, frame)
        assert verify_ornaments.touches([c + (40, 0) for c in title], frame)
    # the one that is a little smaller
    [title], frames = (
        verify_ornaments.read_titles(564),
        verify_ornaments.read_drawn_frames(564),
    )
    assert verify_ornaments.check_frames([title], frames)[0] == []

    in_font = verify_ornaments.read_font_frame()
    assert verify_ornaments.check_outlined_frame(in_font) < verify_ornaments.TOLERANCE
    with pytest.raises(ValueError, match="another frame"):
        verify_ornaments.check_outlined_frame([c + 0.1 for c in in_font])
    smallest = min(range(len(in_font)), key=lambda i: np.ptp(in_font[i][:, 0]))
    turned = [c[::-1] if i == smallest else c for i, c in enumerate(in_font)]
    with pytest.raises(ValueError, match="other holes"):
        verify_ornaments.check_outlined_frame(turned)
    size, contours = verify_ornaments.read_svg("surah")
    svgs = {"surah-filled": verify_ornaments.read_svg("surah-filled")}
    svgs["surah"] = size, contours[:-1]
    monkeypatch.setattr(verify_ornaments, "read_svg", svgs.get)
    with pytest.raises(ValueError, match="isn't the frame of the text font"):
        verify_ornaments.check_outlined_frame(in_font)


def test_ornament_check_notices_mistakes():
    font = verify_fonts.open_font(WORDS[50]["font"])
    numbers = verify_ornaments.set_numbers(50, font)
    drawn = verify_ornaments.read_drawn(50)[0]
    assert len(numbers) == 9
    assert verify_ornaments.compare_numbers(numbers, drawn)[0] == []

    line, widths, contours, plain = numbers[0]

    def check(widths=widths, contours=contours, plain=plain):
        changed = [(line, widths, contours, plain), *numbers[1:]]
        return " ".join(verify_ornaments.compare_numbers(changed, drawn)[0])

    [*around, digit] = contours
    assert "another width" in check(widths=(widths[0], widths[1] + 0.01))
    assert "another number" in check(contours=around)
    assert "no ornament" in check(contours=[digit])
    assert "another number" in check(plain=numbers[1][3])
    assert "another place" in check(contours=[c + 0.1 for c in around] + [digit])
    assert "another outline" in check(contours=[*around[:-1], digit])
    assert "isn't open" in check(contours=[around[0], around[1][::-1], *contours[2:]])
    aside = digit + (6, 0)
    assert "touches" in check(contours=[*around, aside], plain=[aside])
    assert verify_ornaments.compare_numbers(numbers[1:], drawn)[0]
    assert verify_ornaments.compare_numbers(numbers, drawn[1:])[0]


def test_browser_check_notices_mistakes():
    ours = np.zeros((200, 200), np.float32)
    ours[50:60, 50:58] = 1  # a dot
    ours[100:110, 40:160] = 1

    assert verify_browser.compare(ours, ours)[0] == 0
    # browsers can move a whole page by a pixel or two, but not a part of it
    assert verify_browser.align(ours, verify_browser.move(ours, 1, -2)) == (-1, 2)
    missing, moved, thick = ours.copy(), ours.copy(), ours.copy()
    missing[50:60, 50:58] = 0
    moved[50:60, 50:58], moved[53:63, 50:58] = 0, 1
    thick[99:111, 40:160] = 1
    assert verify_browser.compare(ours, missing)[0]
    assert verify_browser.compare(ours, moved)[0]
    assert abs(verify_browser.compare(ours, thick)[1]) > verify_browser.INK


def replace(file, old, new):
    text = file.read_text(encoding="utf-8")
    assert re.search(old, text)
    file.write_text(re.sub(old, new, text, count=1), encoding="utf-8")


# (file, what is in it, what to change that to, what the check has to say)
WORD = '<span class="word">[^<]*</span>'
BROWSER_MISTAKES = {
    "nothing": (None, "", "", None),
    "number without its ornament": (
        "050/page.html",
        'marker">&#x[0-9a-f]+;',
        'marker">&#xf0b4;',
        "pixels unlike",
    ),
    "moved ornament": (
        "050/page.json",
        '"ornament_x": 298.04',
        '"ornament_x": 296',
        "pixels unlike",
    ),
    "missing word": ("050/page.html", WORD, "", "050/page.html has .* pixels unlike"),
    "swapped words": ("050/page.html", f"({WORD})({WORD})", r"\2\1", "pixels unlike"),
    "thick strokes": (
        "050/page.html",
        "</style>",
        ".page { -webkit-text-stroke: 0.3px; }</style>",
        "% blacker",
    ),
    "moved basmala": (
        "050/page.html",
        "</style>",
        ".basmala { position: relative; left: 0.4em; }</style>",
        "a basmala in another place",
    ),
    "missing basmala": (
        "050/page.html",
        '(basmala"[^>]*>).*?</div>',
        r"\1</div>",
        "no basmala",
    ),
    "shape missing from a page": (
        "050/page.svg",
        "<path[^>]*/>(?!.*<path)",
        "",
        "unlike",
    ),
    "shape missing from a line": ("050/5.svg", "M[^M]*(?=M)", "", "lines of 050"),
    "cropped line": (
        "050/5.svg",
        '(viewBox="0 [0-9]+ 345) [0-9]+',
        r"\1 25",
        "lines of 050",
    ),
}


@pytest.mark.skipif(not verify_browser.find_browser(), reason="needs Google Chrome")
@pytest.mark.parametrize("name", BROWSER_MISTAKES)
def test_browser_check_notices_mistakes_in_files(page_50, name, tmp_path, monkeypatch):
    file, old, new, expected = BROWSER_MISTAKES[name]
    output = tmp_path / "output"
    if not (verify_browser.OUTPUT_DIR / "050" / "page.html").is_file():
        render_words.render_page(50)
    shutil.copytree(verify_browser.OUTPUT_DIR / "050", output / "050")
    shutil.copytree(verify_browser.OUTPUT_DIR / "ornaments", output / "ornaments")
    (tmp_path / "fonts").symlink_to(render_words.FONTS_DIR.parent)
    if file:
        replace(output / file, old, new)

    monkeypatch.setattr(verify_browser, "OUTPUT_DIR", output)
    browser = verify_browser.find_browser()
    [(_, problems, *_)] = verify_browser.check_pages(browser, tmp_path, [50])
    if expected is None:
        assert problems == []
    else:
        assert re.search(expected, " ".join(problems))


def test_damaged_references_are_noticed(tmp_path):
    file = tmp_path / "quran.db"
    shutil.copyfile(verify_outputs.DATABASE_FILE, file)
    database = sqlite3.connect(file)
    database.execute("UPDATE word SET line = 99 WHERE id = 5")
    database.commit()
    database.close()
    with pytest.raises(ValueError, match="rows that don't exist"):
        verify_outputs.read_database(file)


def test_name_check_notices_another_spelling(monkeypatch):
    surahs = json.loads(verify_outputs.SURAHS_FILE.read_text(encoding="utf-8"))
    assert verify_outputs.check_names(WORDS, surahs) == []

    def check(number, name):
        changed = copy.deepcopy(surahs)
        changed[number - 1]["name_arabic"] = name
        return verify_outputs.check_names(WORDS, changed)

    for number, name in ((14, "ابراهيم"), (82, "الإنفطار")):
        assert check(number, name) == [
            f"surah {number} has another name in the text",
            f"the name of surah {number} isn't as it is drawn",
        ]
    # the same letters in another order have the same dots
    assert check(2, "البرقة") == ["surah 2 has another name in the text"]
    # only the spelling that was chosen is right
    assert check(55, "الرحمٰن")[0] == "surah 55 has another name in the text"
    assert verify_outputs.check_names(WORDS, surahs[1:])

    # a difference that isn't there, or isn't there anymore
    for other in ({}, {55: ("الرحمان", "الرحمن")}, {2: ("البقره", "البقرة")}):
        monkeypatch.setattr(verify_outputs, "OTHER_NAMES", other)
        assert verify_outputs.check_names(WORDS, surahs)


def test_letters_have_the_same_shape_without_dots():
    shapes = [verify_letters.shape_of(group) for group in ("يبتث", "ننىٮ", "تتبن")]
    assert shapes == ["ٮٮٮٮ", "ٮٮٮٮ", "ٮٮٮن"]
    assert verify_letters.shape_of("خـلق") == verify_letters.shape_of("جلق")


def test_letter_check_notices_other_words():
    words = [w for n in (600, 601, 602, 603, 604) for w in verify_letters.read_page(n)]
    assert not any(word.problem for word in words)
    unread, read, total = verify_letters.find_unread(words)
    assert read > total / 2

    # give words the text of another one with as many groups of letters
    def groups(word):
        return [
            verify_letters.shape_of(group)
            for group in verify_letters.verify_text.joined_letters(word.text)
        ]

    # not the same mistake twice, because then the two would look alike and agree
    changed, keys, done = words.copy(), set(), []
    for i in range(0, len(words), 10):
        others = [
            other
            for other in words
            if len(groups(other)) == len(groups(words[i]))
            and set(groups(other)) != set(groups(words[i]))
        ]
        if words[i].key not in unread and others and groups(words[i]) not in done:
            done.append(groups(words[i]))
            changed[i] = words[i]._replace(text=others[0].text)
            keys.add(words[i].key)
    assert len(keys) > 10
    assert keys <= set(verify_letters.find_unread(changed)[0])


def test_letter_check_notices_dots_and_strokes_on_the_wrong_side():
    letter = np.array([[0, 0], [10, 0], [10, 2], [0, 2]], float)
    dot = np.array([[4, 0], [6, 0], [6, 1], [4, 1]], float)

    def check(text, kind, y):
        outlines = [letter, dot + (0, y)]
        return verify_letters.check_sides(
            text, outlines, ["letters", kind], [letter], 1
        )

    assert check("ب", "dot", 5) == ""
    assert check("ب", "dot", -5) == "has 1 dots above instead of 0"
    assert check("ن", "dot", -5) == ""
    assert check("ن", "dot", 5) == "has 0 dots above instead of 1"
    assert check("سَ", "stroke", -5) == ""
    assert check("سِ", "stroke", -5) == "has 1 strokes above instead of 0"
    # as in 2:245 and 52:37, where only the place of the small seen is different
    assert check("ص\u06dc", "small seen", -5) == ""
    assert check("ص\u06e3", "small seen", 5) == ""
    assert check("ص\u06dc", "small seen", 5) == "has 0 small seens above instead of 1"
    assert check("ص\u06e3", "small seen", -5) == "has 1 small seens above instead of 0"


def test_only_the_published_files_are_kept(tmp_path):
    right, wrong = tmp_path / "right", tmp_path / "wrong"
    right.write_bytes(b"right")
    wrong.write_bytes(b"wrong")
    missing = tmp_path / "missing"
    target = tmp_path / "sources" / "pages.zip"
    checksum = hashlib.sha256(b"right").hexdigest()

    # the next address is used when a file isn't there or is another one
    urls = [file.as_uri() for file in (missing, wrong, right)]
    get_sources.get_file(target, urls, checksum)
    assert target.read_bytes() == b"right"
    target.unlink()
    with pytest.raises(SystemExit):
        get_sources.get_file(target, urls[:2], checksum)
    assert list(target.parent.iterdir()) == []


def test_results_are_put_in_their_place(tmp_path, monkeypatch):
    before, after = verify.split_report()
    report = tmp_path / "verification.md"
    monkeypatch.setattr(verify, "REPORT_FILE", report)
    results = {script: f"{script} is right" for script in verify.CHECKS}

    # what was there before is replaced, and everything around it is kept
    for text in ("", "older results"):
        report.write_text(f"{before}\n{text}\n{after}", encoding="utf-8")
        verify.write_report(results, 10)
        written = report.read_text(encoding="utf-8")
        assert written.startswith(before) and written.endswith(after)
        assert "older results" not in written
        assert all(result in written for result in results.values())

    report.write_text("no place for them", encoding="utf-8")
    with pytest.raises(SystemExit):
        verify.write_report(results, 10)


def test_all_finished_files_are_expected():
    rows = verify.CHECKSUMS_FILE.read_text(encoding="utf-8").splitlines()
    assert [row.partition("  ")[2] for row in rows] == verify.expected_outputs()


@pytest.fixture
def finished(tmp_path, monkeypatch):
    """A folder with a few finished files, and the list of their checksums."""
    names = ["fonts/otf/a.otf", "output/001/1.svg", "output/001/page.svg"]
    monkeypatch.setattr(verify, "ROOT_DIR", tmp_path)
    monkeypatch.setattr(verify, "CHECKSUMS_FILE", tmp_path / "output" / "SHA256SUMS")
    monkeypatch.setattr(verify, "expected_outputs", lambda: names)
    rows = []
    for name in names:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(name, encoding="utf-8")
        rows.append(f"{verify.checksum(tmp_path / name)}  {name}\n")
    verify.CHECKSUMS_FILE.write_text("".join(rows), encoding="utf-8")
    return tmp_path


def test_only_verified_files_pass(finished):
    verify.check_outputs()
    # these are only there to look at
    for name in ("letters.html", "001.png", "001/debug.svg", ".DS_Store"):
        (finished / "output" / name).touch()
    verify.check_outputs()


@pytest.mark.parametrize(
    "name", ["output/001/page.html", "output/002/1.svg", "fonts/a.otf", "fonts/x/.a"]
)
def test_file_check_notices_added_files(finished, name):
    (finished / name).parent.mkdir(exist_ok=True)
    (finished / name).touch()
    with pytest.raises(SystemExit, match=f"{name} isn't one of the finished files"):
        verify.check_outputs()


def test_file_check_notices_missing_and_changed_files(finished):
    file = finished / "output" / "001" / "1.svg"
    file.write_text("placeholder", encoding="utf-8")
    with pytest.raises(SystemExit, match="1.svg isn't the file that was verified"):
        verify.check_outputs()
    file.unlink()
    with pytest.raises(SystemExit, match="1.svg is missing"):
        verify.check_outputs()


def test_file_check_notices_another_list(finished):
    rows = verify.CHECKSUMS_FILE.read_text(encoding="utf-8").splitlines(True)
    # as if the file was replaced, and its checksum left out
    (finished / "output" / "001" / "1.svg").write_text("placeholder", "utf-8")
    for changed, message in (
        (rows[:1] + rows[2:], "1.svg was never verified"),
        (rows + [f"{'0' * 64}  output/other.svg\n"], "other.svg is in SHA256SUMS"),
        (rows + rows[:1], "more than once"),
        ([], "was never verified"),
    ):
        verify.CHECKSUMS_FILE.write_text("".join(changed), encoding="utf-8")
        with pytest.raises(SystemExit, match=message):
            verify.check_outputs()


@pytest.mark.parametrize("skips", [True, False])
def test_files_are_only_listed_after_all_checks(
    finished, skips, tmp_path, monkeypatch, capsys
):
    report = tmp_path / "verification.md"
    report.write_text(f"{verify.RESULTS_START}\n{verify.RESULTS_END}", "utf-8")
    monkeypatch.setattr(verify, "REPORT_FILE", report)
    monkeypatch.setattr(verify.get_sources, "get_sources", lambda: None)
    ran = []
    monkeypatch.setattr(verify, "run", lambda script: ran.append(script) or "right")
    option = ["--without-browser"] if skips else []
    monkeypatch.setattr("sys.argv", ["verify.py", *option])
    verify.CHECKSUMS_FILE.write_text("older list", encoding="utf-8")
    before = report.read_text(encoding="utf-8")

    verify.main()

    printed = capsys.readouterr().out
    assert (verify.BROWSER_CHECK in ran) != skips
    if skips:
        assert verify.CHECKSUMS_FILE.read_text(encoding="utf-8") == "older list"
        assert report.read_text(encoding="utf-8") == before
        assert "Not everything is verified" in printed
        assert verify.BROWSER_CHECK in printed
    else:
        verify.check_outputs()
        assert "All checks passed" in report.read_text(encoding="utf-8")
        assert "Everything is verified" in printed
