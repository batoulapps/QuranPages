"""Make the pages, lines, fonts, web pages and data from the two original downloads.

The fonts and the words in them take a few minutes, and need requirements.txt.
"""

import argparse

import build_db
import build_pages
import line_split
import optimize
import positions
import read_ai
import render_words


def make_missing_pages():
    surahs_file = positions.OUTPUT_DIR / "surah.json"
    try:
        positions.find_page_files(positions.OUTPUT_DIR)
    except FileNotFoundError:
        optimize.optimize_pages()
    # it is made after the pages, so it is missing if the first run was stopped
    if not surahs_file.is_file():
        optimize.optimize_pages()


def render_lines():
    make_missing_pages()
    line_split.split_pages()


def render_fonts():
    # these need more packages than the other formats
    import build_words  # before numpy, because it limits numpy's threads
    import build_fonts

    read_ai.check_file()
    build_words.write_file()
    build_fonts.build_fonts()


def render_data():
    build_pages.build_pages()
    build_db.build_database()


FORMATS = {
    "pages": optimize.optimize_pages,
    "lines": render_lines,
    "fonts": render_fonts,
    "words": render_words.render_pages,
    "data": render_data,
}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "formats",
        nargs="*",
        metavar="format",
        help=f"{', '.join(FORMATS)}, defaults to all of them",
    )
    formats = parser.parse_args().formats
    unknown = set(formats) - set(FORMATS)
    if unknown:
        parser.error(f"unknown format {', '.join(sorted(unknown))}")
    for name, render in FORMATS.items():
        if not formats or name in formats:
            render()
            print(f"Rendered {name}")
