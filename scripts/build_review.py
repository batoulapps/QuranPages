"""Make website/review.html, with the places on the pages that needed manual review.

The pictures are those of verify_looks.py, which checks that they are still right.
"""

import json
from html import escape

import verify_looks  # before numpy, because it limits numpy's threads
import read_text
import verify_text
from paths import WEBSITE_DIR

PAGE_FILE = WEBSITE_DIR / "review.html"

START = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Review - Quran Pages</title>
<meta name="description" content="The marks, surah titles and lines that needed manual review, with pictures from the original files.">
<link rel="icon" href="icon.svg">
<link rel="stylesheet" href="site.css">
<link rel="stylesheet" href="review.css">
</head>
<body>
<header class="site">
<a class="name" href="./"><img src="icon.svg" alt="" width="22" height="28">Quran Pages</a>
<nav aria-label="Site">
<a href="./">About</a>
<a href="documentation.html">Docs</a>
<a href="viewer.html">Viewer</a>
<a href="verification.html">Verification</a>
<a href="review.html" aria-current="page">Review</a>
<a href="https://github.com/batoulapps/QuranPages">GitHub</a>
</nav>
</header>
<main>
<div class="opening">
<h1>Manual review</h1>
<p>The <a href="verification.html">verification scripts</a> couldn't check these parts of the pages. They required manual review and are presented here for further verification:</p>
<ul>
<li><a href="#pairs">{pairs} pairs of marks</a> that are close together between two lines</li>
<li><a href="#titles">{titles} surah titles</a>, which aren't part of the text data</li>
<li><a href="#lines">{lines} lines</a> where a word is drawn differently than it is written</li>
</ul>
<p>Mistakes can be <a href="https://github.com/batoulapps/QuranPages/issues">reported on GitHub</a>.</p>
</div>
"""

PAIRS = """<section id="pairs">
<h2>Pairs of marks</h2>
<p>Kasra and fatha are drawn as the same stroke. Where two lines are close together, the scripts can't always tell a kasra of the upper line from a fatha of the lower line. The pictures are from the Illustrator files, with the two marks colored.</p>
<p class="key"><span><i class="kasra"></i>kasra, of a word on the upper line</span><span><i class="fatha"></i>fatha, of a word on the lower line</span></p>
<div class="pictures">
"""

TITLES = """<section id="titles">
<h2>Surah titles</h2>
<p>The pictures are from the Illustrator files. The name under each picture is what was read in it, and is the same as the surah name in the Complex's text.</p>
<div class="pictures">
"""

LINES = """<section id="lines">
<h2>Lines that are drawn differently</h2>
<p>On each of these lines, one word is drawn with more or fewer parts than its text has. The words are the same. The pictures show the finished lines.</p>
<div class="lines">
"""

END = """</main>
<footer class="end">
<p>The pages and the text are the work of the King Fahd Complex. The scripts and word data have the <a href="https://github.com/batoulapps/QuranPages/blob/main/LICENSE">MIT license</a>.</p>
<p><a href="./">About</a> <a href="documentation.html">Docs</a> <a href="viewer.html">Viewer</a> <a href="verification.html">Verification</a> <a href="review.html">Review</a> <a href="https://github.com/batoulapps/QuranPages">GitHub</a></p>
</footer>
</body>
</html>
"""


def arabic(text):
    return f'<bdi lang="ar">{escape(text)}</bdi>'


def show(file, alt, caption, size):
    return (
        f'<figure><img src="{file}" alt="{escape(alt)}" loading="lazy" '
        f'width="{size[0]}" height="{size[1]}"><figcaption>{caption}</figcaption></figure>\n'
    )


def page_link(page, text):
    return f'<a href="viewer.html#{page}">{text}</a>'


def make_page(pairs, surahs, names):
    lines = json.loads(verify_text.EXCEPTIONS_FILE.read_text(encoding="utf-8"))["lines"]
    readings = json.loads(verify_looks.READINGS_FILE.read_text(encoding="utf-8"))
    counts = {"pairs": len(pairs), "titles": len(names), "lines": len(lines)}
    parts = [START.format(**counts), PAIRS]
    for name, pair in pairs.items():
        place = f"Page {pair.page}, lines {pair.line} and {pair.line + 1}"
        caption = (
            f"{page_link(pair.page, place)}"
            f'<span><i class="kasra"></i>{arabic(pair.kasra)}</span>'
            f'<span><i class="fatha"></i>{arabic(pair.fatha)}</span>'
        )
        file = f"look_check/pairs/{name}.svg"
        parts.append(show(file, place, caption, verify_looks.PAIR_SIZE))
    parts += ["</div>\n</section>\n", TITLES]
    for surah in surahs:
        number, page = surah["number"], surah["page"]
        place = f"{number}. {surah['name_english']}, page {page}"
        is_opening = page in read_text.OPENING_PAGES
        size = (
            verify_looks.OPENING_TITLE_SIZE if is_opening else verify_looks.TITLE_SIZE
        )
        caption = (
            f"{page_link(page, escape(place))}"
            f"<span>{arabic(readings['titles'][str(number)])}</span>"
        )
        file = f"look_check/titles/{number:03}.svg"
        parts.append(show(file, f"Title of surah {number}", caption, size))
    parts += ["</div>\n</section>\n", LINES]
    for key, line in lines.items():
        page, number = map(int, key.split(":"))
        place = f"Page {page}, line {number}"
        caption = f"{page_link(page, place)}<span>{escape(line['reason'])}</span>"
        parts.append(show(f"output/{page:03}/{number}.svg", place, caption, (345, 50)))
    parts += ["</div>\n</section>\n", END]
    return "".join(parts)


def main():
    surahs = json.loads(verify_text.SURAHS_FILE.read_text(encoding="utf-8"))
    found = verify_looks.find_all_pairs(surahs).values()
    pairs = verify_looks.name_pairs(pair for on_page in found for pair in on_page)
    content = make_page(pairs, surahs, read_text.read_names())
    PAGE_FILE.write_text(content, encoding="utf-8")
    print(f"Wrote website/{PAGE_FILE.name}")


if __name__ == "__main__":
    main()
