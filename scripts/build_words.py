"""Make data/words.json, with the words of every line and the character of each.

The words are those of the text that the King Fahd Complex publishes. Which line they are on
is worked out by verify_text.py, from the letters, dots and marks that are drawn on it.

A font has the words of 13 pages, and is named after them. They are numbered in reading order, together with the
ayah numbers, and so are the surah titles and the basmalas, in a font of their own. The
ayah numbers are in the fonts twice, with an ornament around them and without it. Those
without it are numbered separately.

Run build_fonts.py afterwards, because the fonts have the same characters.
"""

import json
from collections import Counter
from multiprocessing import Pool

import verify_text  # before numpy, because it limits numpy's threads
import read_text
import render_words
from saving import save_text

PAGES_PER_FONT = 13
FIRST_CODE = 0xE000  # the start of the characters that have no meaning of their own
FIRST_NUMBER = 0xF000  # the ayah numbers without their ornament
FIRST_BASMALA = 0xE100
HEADINGS = "QuranPages-Headings"  # the titles and basmalas


def font_of_page(page_number):
    """Return the name of the font of a page, which has its first and last page."""
    first = page_number - (page_number - 1) % PAGES_PER_FONT
    last = min(first + PAGES_PER_FONT - 1, verify_text.PAGE_COUNT)
    return f"QuranPages-{first:03}-{last:03}"


def basmala_kind(surah):
    """Return which of the three drawings of the basmala a surah has."""
    if surah in verify_text.SHADDA_BASMALAS:
        return "with a shadda"
    return "on page 2" if surah == 2 else "usual"


def list_words(ayahs):
    """Return {page: [(surah, ayah, word, whether it is the last of the ayah)]}."""
    pages = {}
    for key, ayah in ayahs.items():
        surah, number = map(int, key.split(":"))
        words = pages.setdefault(ayah.page, [])
        for i, word in enumerate(ayah.words, 1):
            words.append((surah, number, word, i == len(ayah.words)))
    return pages


def find_spans(page_number, words, headings):
    """Return {line: (first word, end word)} for the lines of text on a page."""
    page = verify_text.recognise_page(page_number)
    texts = [text for _, _, text, _ in words]
    return verify_text.compare_counts(page_number, page, texts, headings)[1]


def make_pages(words, spans, headings):
    """Return the content of data/words.json, for pages that start with a font.

    The words are those of list_words, the spans those of find_spans for each page, and
    the headings those of verify_text.heading_lines.
    """
    used, numbers = Counter(), Counter()
    basmalas = {}

    def next_code(font):
        used[font] += 1
        return chr(FIRST_CODE + used[font] - 1)

    def next_number(font):
        numbers[font] += 1
        return chr(FIRST_NUMBER + numbers[font] - 1)

    def make_heading(kind, surah):
        if kind == "title":
            code = chr(FIRST_CODE + surah - 1)
        else:
            place = basmalas.setdefault(basmala_kind(surah), len(basmalas))
            code = chr(FIRST_BASMALA + place)
        return {"type": kind, "surah": surah, "font": HEADINGS, "code": code}

    pages = {}
    surah = 0
    for number, on_page in sorted(spans.items()):
        font, lines = font_of_page(number), []
        if number in read_text.OPENING_PAGES:
            # the title is part of the frame, and isn't on a line of the drawing
            surah += 1
            lines.append(make_heading("title", surah))
        for line in range(1, verify_text.page_grid(number)[2] + 1):
            if (number, line) in headings:
                is_title = headings[number, line] is None
                surah += is_title
                lines.append(make_heading("title" if is_title else "basmala", surah))
                continue
            ayahs = []
            for in_surah, ayah, text, is_last in words[number][slice(*on_page[line])]:
                key = {"surah": in_surah, "ayah": ayah}
                if not ayahs or not key.items() <= ayahs[-1].items():
                    ayahs.append(key | {"words": []})
                ayahs[-1]["words"].append([next_code(font), text])
                if is_last:
                    ayahs[-1]["marker"] = next_code(font)
                    ayahs[-1]["number"] = next_number(font)
                surah = in_surah
            lines.append({"type": "text", "ayahs": ayahs})
        pages[number] = {"font": font, "lines": lines}
    return pages


def write_words(pages):
    """Return the pages as JSON with one line of the mushaf on every line."""

    def dump(value):
        content = json.dumps(value, ensure_ascii=False)
        # these characters don't look like anything, so they are easier to read as codes
        return "".join(
            f"\\u{ord(c):04x}" if "\ue000" <= c <= "\uf8ff" else c for c in content
        )

    parts = []
    for number, page in pages.items():
        lines = ",\n".join(f"  {dump(line)}" for line in page["lines"])
        parts.append(
            f' "{number}": {{"font": "{page["font"]}", "lines": [\n{lines}\n ]}}'
        )
    return "{\n" + ",\n".join(parts) + "\n}\n"


def make_words(page_numbers):
    words = list_words(read_text.read_text())
    surahs = json.loads(verify_text.SURAHS_FILE.read_text(encoding="utf-8"))
    headings = verify_text.heading_lines(surahs)
    jobs = [(number, words[number], headings) for number in page_numbers]
    with Pool() as pool:
        spans = dict(zip(page_numbers, pool.starmap(find_spans, jobs, 2)))
    return make_pages(words, spans, headings)


def write_file():
    pages = make_words(range(1, verify_text.PAGE_COUNT + 1))
    save_text(render_words.WORDS_FILE, write_words(pages))
    render_words.load_words.cache_clear()  # what was there before


if __name__ == "__main__":
    write_file()
    print(f"Wrote {render_words.WORDS_FILE.name}")
