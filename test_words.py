import json
import sqlite3
from itertools import groupby

import build_db
import build_pages
import build_words
import line_split
import optimize
import pytest
import render_words
import verify_fonts
from fontTools.ttLib import TTFont
from pixels import signed_area

WORDS = render_words.load_words()
LINES = [line for number in sorted(WORDS) for line in WORDS[number]["lines"]]
PARTS = [part for line in LINES for part in line.get("ayahs", [])]


def test_every_ayah_is_there_in_order():
    surahs = json.loads((render_words.ROOT_DIR / "data/surah.json").read_text("utf-8"))
    expected = [(s["number"], n + 1) for s in surahs for n in range(s["ayah_count"])]

    keys = [key for key, _ in groupby((p["surah"], p["ayah"]) for p in PARTS)]
    assert keys == expected
    assert [(p["surah"], p["ayah"]) for p in PARTS if "marker" in p] == expected


def test_pages_have_every_line_title_and_basmala():
    line_counts = [len(WORDS[n]["lines"]) for n in range(1, 605)]
    assert line_counts == [8, 8] + [15] * 602
    titles = [line["surah"] for line in LINES if line["type"] == "title"]
    basmalas = [line["surah"] for line in LINES if line["type"] == "basmala"]
    assert titles == list(range(1, 115))
    # the basmala is an ayah of surah 1, and surah 9 doesn't have one
    assert basmalas == [n for n in titles if n not in (1, 9)]


def test_codes_are_used_once_and_drawn():
    used = {}
    for page in WORDS.values():
        for line in page["lines"]:
            if line["type"] != "text":
                # the same basmala is used for many surahs
                used.setdefault(line["font"], set()).add(line["code"])
                continue
            for part in line["ayahs"]:
                codes = [code for code, _ in part["words"]]
                assert ("marker" in part) == ("number" in part)
                codes += [part[k] for k in ("marker", "number") if k in part]
                for code in codes:
                    assert code not in used.setdefault(page["font"], set())
                    used[page["font"]].add(code)

    # the frame around the titles isn't on a line of its own
    used[build_words.HEADINGS].add("\ue200")
    assert {f"{name}.woff2" for name in used} == {
        file.name for file in render_words.FONTS_DIR.iterdir()
    }
    for name, codes in used.items():
        font = TTFont(render_words.FONTS_DIR / f"{name}.woff2")
        characters = font.getBestCmap()
        shapes = font["CFF "].cff.topDictIndex[0].CharStrings
        assert set(characters) == {ord(code) for code in codes}
        assert all(shapes[name].calcBounds(None) for name in characters.values())


def test_fonts_have_their_names():
    folders = render_words.FONTS_DIR, render_words.APP_FONTS_DIR
    files = [file for folder in folders for file in folder.iterdir()]
    assert len(files) == 2 * 48
    for file in files:
        font = TTFont(file)
        family = file.stem.replace("QuranPages-", "Quran Pages ")
        names = [font["name"].getDebugName(i) for i in (1, 2, 4, 6)]
        assert names == [family, "Regular", family, file.stem]
        assert font["CFF "].cff.fontNames == [file.stem]
        assert font["OS/2"].fsType == 0  # no limits on where it can be used


def test_formats_have_the_same_fonts(tmp_path, monkeypatch):
    name = f"{build_words.HEADINGS}.otf"
    file = render_words.APP_FONTS_DIR / name
    web_font = render_words.FONTS_DIR / f"{build_words.HEADINGS}.woff2"
    (tmp_path / "web").mkdir()
    (tmp_path / "web" / web_font.name).symlink_to(web_font)
    (tmp_path / "app").mkdir()
    monkeypatch.setattr(verify_fonts, "FONTS_DIR", tmp_path / "web")
    monkeypatch.setattr(verify_fonts, "APP_FONTS_DIR", tmp_path / "app")
    assert "only there in one format" in verify_fonts.compare_formats()[0]

    (tmp_path / "app" / name).write_bytes(file.read_bytes())
    assert verify_fonts.compare_formats() == []
    font = TTFont(file)
    glyph = font.getBestCmap()[0xE000]
    width, left = font["hmtx"][glyph]
    font["hmtx"][glyph] = width + 1, left
    font.save(tmp_path / "app" / name)
    assert "isn't the same font" in verify_fonts.compare_formats()[0]


def test_codes_are_in_reading_order_without_gaps():
    codes, numbers = {}, {}
    for number, page in WORDS.items():
        first, last = map(int, page["font"].removeprefix("QuranPages-").split("-"))
        assert first <= number <= last and (last - first == 12 or last == 604)
        for part in (p for line in page["lines"] for p in line.get("ayahs", [])):
            on_page = codes.setdefault(page["font"], [])
            on_page += [code for code, _ in part["words"]]
            on_page += [part["marker"]] if "marker" in part else []
            plain = numbers.setdefault(page["font"], [])
            plain += [part["number"]] if "number" in part else []
    assert len(codes) == 47
    for used in codes.values():
        assert [ord(code) for code in used] == list(range(0xE000, 0xE000 + len(used)))
    for used in numbers.values():
        assert [ord(code) for code in used] == list(range(0xF000, 0xF000 + len(used)))

    titles = [line for line in LINES if line["type"] == "title"]
    assert [ord(t["code"]) for t in titles] == list(range(0xE000, 0xE000 + 114))
    basmalas = [line for line in LINES if line["type"] == "basmala"]
    others = {b["surah"]: ord(b["code"]) for b in basmalas if b["code"] != "\ue101"}
    assert others == {2: 0xE100, 95: 0xE102, 97: 0xE102}


def test_words_are_made_from_the_text_and_the_drawings(drawings):
    # the first font, which has both kinds of pages. Run build_words.py if this fails
    pages = build_words.make_words(range(1, 14))
    made = build_words.write_words(pages).removesuffix("\n}\n")
    assert render_words.WORDS_FILE.read_text(encoding="utf-8").startswith(made)


def test_line_keeps_ayahs_and_markers_apart():
    line = {
        "type": "text",
        "ayahs": [
            {
                "surah": 2,
                "ayah": 6,
                "words": [["\uf101", "a"]],
                "marker": "\uf102",
                "number": "\uf001",
            },
            {"surah": 2, "ayah": 7, "words": [["\uf103", "b"]]},
        ],
    }

    assert render_words.render_line(line) == (
        '<div class="line">'
        '<span class="ayah" data-ayah="2:6"><span class="word">&#xf101;</span>'
        '<span class="marker">&#xf102;</span></span>'
        '<span class="ayah" data-ayah="2:7"><span class="word">&#xf103;</span></span>'
        "</div>"
    )


@pytest.fixture(scope="module")
def drawings():
    """Make the pages and lines if they aren't there yet."""
    try:
        build_db.positions.find_page_files(build_db.OUTPUT_DIR)
    except FileNotFoundError:
        optimize.optimize_pages()
    if not (build_db.OUTPUT_DIR / "003" / "1.svg").is_file():
        line_split.split_pages()
    if not (build_db.OUTPUT_DIR / "003" / "page.json").is_file():
        build_pages.build_pages()


def test_boxes_next_to_an_ornament_make_room_for_it():
    # a word, a number that is narrower than its ornament, a word and another number
    widths, around = [30, 10, 20, 10], {1: (50, 72), 3: (25, 47)}
    edges = build_pages.find_edges(widths, around, 130)
    # the line is from 100 to 30, and the ornament at its end is over that
    assert edges == [100.0, 72, 50, 47, 25]


def test_words_are_numbered_without_the_signs():
    parts = [{"surah": 2, "ayah": 26, "words": [["a", "۞"], ["b", "x"], ["c", "y"]]}]
    lines = [{"ayahs": parts}, {"ayahs": [{**parts[0], "words": [["d", "z"]]}]}]
    assert build_pages.number_words({"lines": lines}) == {(2, 26): [None, 1, 2, 3]}


def test_database_can_be_asked_for_what_apps_need(drawings, tmp_path, monkeypatch):
    monkeypatch.setattr(build_db, "DATABASE_FILE", tmp_path / "quran.db")
    build_db.build_database()
    database = sqlite3.connect(tmp_path / "quran.db")

    # which ayah and word was tapped, on page 50
    tapped = """
        SELECT surah, ayah, position, text FROM word WHERE page = 50
        AND 250 BETWEEN x AND x + width AND 90 BETWEEN y AND y + height"""
    assert database.execute(tapped).fetchall() == [(3, 2, 3, "إِلَٰهَ")]

    # where an ayah is
    boxes = """
        SELECT min(x), y, max(x + width) - min(x), height FROM word
        WHERE surah = 2 AND ayah = 255 GROUP BY line"""
    found = database.execute(boxes).fetchall()
    assert len(found) == 6
    assert all(0 < x < x + width < 345 for x, _, width, _ in found)

    search = "SELECT count(*) FROM ayah WHERE plain_text LIKE '%الله%'"
    assert database.execute(search).fetchone()[0] > 1700


@pytest.fixture(scope="module")
def page_3(drawings):
    fonts = {
        name: verify_fonts.open_font(name) for name in render_words.fonts_of_page(3)
    }
    return verify_fonts.set_page(3, fonts), verify_fonts.read_drawing(3)


def test_fonts_match_the_drawing(page_3):
    words, drawing = page_3
    problems, different, furthest = verify_fonts.compare_page(3, words, *drawing)
    assert (problems, different) == ([], {})
    assert furthest < verify_fonts.TOLERANCE


def test_font_check_notices_mistakes(page_3):
    words, drawing = page_3

    def compare(index, contours):
        changed = words.copy()
        changed[index] = words[index]._replace(contours=contours)
        return verify_fonts.compare_page(3, changed, *drawing)

    contours = words[0].contours
    moved = [(points + 0.05, curve + 0.05) for points, curve in contours]
    assert compare(0, moved)[0]
    assert compare(0, contours[1:])[0]

    # a mark that is in the character of the next word
    changed = words.copy()
    changed[0] = words[0]._replace(contours=contours[1:])
    changed[1] = words[1]._replace(contours=[*words[1].contours, contours[0]])
    problems, different, _ = verify_fonts.compare_page(3, changed, *drawing)
    assert not problems and different

    # a hole that is filled because it goes the wrong way around
    turned = [
        (points, curve if signed_area(curve) > 0 else curve[::-1])
        for word in words
        for points, curve in word.contours
    ]
    filled = [words[0]._replace(contours=turned)]
    problems = verify_fonts.compare_page(3, filled, *drawing)[0]
    assert "3:1: a hole is filled" in problems
    assert "3: a different part is filled" in problems
