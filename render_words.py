import argparse
import json
from functools import lru_cache
from multiprocessing import Pool
from pathlib import Path
from typing import NamedTuple

import optimize
import positions
from line_split import ALL_PAGES, page_number_argument

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "output"
FONTS_DIR = ROOT_DIR / "fonts" / "woff2"
APP_FONTS_DIR = ROOT_DIR / "fonts" / "otf"
WORDS_FILE = ROOT_DIR / "data" / "words.json"

# The size of the fonts, in the units of the drawings, where a page is 345 wide
EM = 20.48
# from the top of a line to its writing
ASCENT = 26


class Layout(NamedTuple):
    width: float
    height: float
    top: float  # of the first line
    line_height: float


# Sizes are in em, so changing the font size of .page scales the whole page. Every line
# is centered and as wide as in the drawings, because the fonts have the spaces in them.
TEMPLATE = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{page}</title>
<style>
{fonts}
body {{ margin: 0; }}
.page {{ width: {width:.6f}em; padding: {top:.6f}em 0; margin: 0 auto; }}
.page {{ font: min(36px, {fit:.4f}vw) / {line_height:.6f} page; }}
/* browsers would put the words from left to right without this */
.page {{ direction: rtl; unicode-bidi: bidi-override; }}
.ayah, .word, .marker {{ unicode-bidi: inherit; }}
/* browsers on macOS would draw the strokes thicker than they are without this */
.page {{ -webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }}
.line {{ height: {line_height:.6f}em; text-align: center; white-space: nowrap; }}
.title, .basmala {{ font-family: heading; }}
.title {{ margin-bottom: {title_gap}em; }}
</style>
</head>
<body>
<div class="page" id="page-{page}">
{lines}
</div>
</body>
</html>
"""
FONT_TEMPLATE = """@font-face {{
  font-family: {family}; src: url("../../fonts/woff2/{name}.woff2");
  font-display: block;
}}"""


@lru_cache(maxsize=None)
def load_words():
    with WORDS_FILE.open(encoding="utf-8") as fp:
        return {int(number): page for number, page in json.load(fp).items()}


def page_layout(page_number):
    """Return the sizes of a page in the drawings."""
    if page_number in positions.OPENING_PAGES:
        width, height = optimize.OPENING_WIDTH, optimize.OPENING_HEIGHT
        lines, top = positions.OPENING_LINES, positions.OPENING_OFFSET
    else:
        width, height = optimize.STANDARD_WIDTH, optimize.STANDARD_HEIGHT
        lines, top = positions.STANDARD_LINES, positions.STANDARD_OFFSET
    return Layout(width, height, top, (height - 2 * top) / lines)


def text_top(page_number):
    """Return where the first line of text starts.

    The fonts are as high as a standard line. So on the opening pages, where the lines are
    closer together, the text is lower in its line than on the others.
    """
    layout, standard = page_layout(page_number), page_layout(ALL_PAGES[-1])
    return layout.top + (standard.line_height - layout.line_height) / 2


def fonts_of_page(page_number):
    """Return {name of a font: what it is for}."""
    page = load_words()[page_number]
    names = {page["font"]: "page"}
    names.update((x["font"], "heading") for x in page["lines"] if "font" in x)
    return names


def render_code(code):
    # escaped, because the codes don't look like anything in other fonts
    return f'<span class="word">&#x{ord(code):x};</span>'


def render_line(line):
    if line["type"] != "text":
        surah, code = line["surah"], render_code(line["code"])
        return f'<div class="line {line["type"]}" data-surah="{surah}">{code}</div>'
    ayahs = []
    for part in line["ayahs"]:
        codes = [render_code(code) for code, _ in part["words"]]
        if "marker" in part:
            codes.append(f'<span class="marker">&#x{ord(part["marker"]):x};</span>')
        key = f'{part["surah"]}:{part["ayah"]}'
        ayahs.append(f'<span class="ayah" data-ayah="{key}">{"".join(codes)}</span>')
    return f'<div class="line">{"".join(ayahs)}</div>'


def render_page(page_number):
    layout = page_layout(page_number)
    html = TEMPLATE.format(
        page=page_number,
        fonts="\n".join(
            FONT_TEMPLATE.format(family=family, name=name)
            for name, family in fonts_of_page(page_number).items()
        ),
        width=layout.width / EM,
        top=text_top(page_number) / EM,
        line_height=layout.line_height / EM,
        # the lines of the opening pages are too close together for a title
        title_gap=0.6 if page_number in positions.OPENING_PAGES else 0,
        fit=100 * EM / layout.width,
        lines="\n".join(
            render_line(line) for line in load_words()[page_number]["lines"]
        ),
    )
    page_dir = OUTPUT_DIR / f"{page_number:03}"
    page_dir.mkdir(exist_ok=True)
    (page_dir / "page.html").write_text(html, encoding="utf-8")


def render_pages(pages=ALL_PAGES):
    with Pool() as pool:
        pool.map(render_page, pages, chunksize=20)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Render pages with the word fonts.")
    parser.add_argument(
        "pages", nargs="*", type=page_number_argument, help="defaults to every page"
    )
    pages = parser.parse_args().pages or ALL_PAGES
    render_pages(pages)
    print(f"Rendered {len(pages)} pages")
