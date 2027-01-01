# Generating the files

This is how the files described in the [README](../README.md) are made. They are already in the repository, so this is only needed to change something. [Verifying the files](verifying.md) explains how they are checked.

The scripts are in `scripts/`, with what they start from in `sources/` and `data/`, what the checks know in `checks/`, and the tests in `tests/`.

```sh
python3 -m venv venv
source venv/bin/activate
pip install -r scripts/requirements.txt

python scripts/get_sources.py     # download the original files, 450 MB
python scripts/render.py          # make everything again, in about 10 minutes
python scripts/render.py lines    # or only pages, lines, fonts, words or data
```

It runs these steps, which also work by themselves:

```sh
python scripts/optimize.py        # make the pages from the Illustrator files
python scripts/line_split.py 3    # split page 3 into lines, or every page without a number
python scripts/build_words.py     # make scripts/data/words.json
python scripts/build_fonts.py     # make the fonts
python scripts/render_words.py 3  # make output/003/page.html, or every page without a number
python scripts/build_pages.py     # save what is on every page and where, e.g. output/003/page.json
python scripts/build_db.py        # make output/quran.db
```

A file is only replaced when the new one is complete, so a run can be stopped at any time. Some files are then new and others old, so run it again before using them.

After a change, run `python scripts/verify.py` and commit `output/`, `fonts/` and `scripts/data/` together with it. `output/SHA256SUMS` lists the files that passed, and the website is only published when they are exactly the ones in the repository. With `--without-browser` the list stays as it was, because not everything was checked.


## Getting the original files

`get_sources.py` downloads the two files that everything is made from into `scripts/sources/`. It gets them from the King Fahd Complex, or from the releases of this repository if that doesn't work. Either way they have to match the fingerprints that the Complex publishes, on its pages for [the mushaf](https://qurancomplex.gov.sa/mushaf-printing) and [the text](https://qurancomplex.gov.sa/quran-developer-platform). Anything else stops with an error.

The text is small enough to be in the repository. The Illustrator files are 444 MB, which is more than GitHub allows there.

The English names, translations and juz of the surahs are in `scripts/data/surah.json`. They are from batoulapps/quran-svg.


## Reading the Illustrator files

An Illustrator file is also a PDF. `read_ai.py` opens the zip and reads the drawing commands of each page directly, without converting it to another format first. The files only use a few different commands, and an unknown one stops with an error, so nothing is skipped quietly.

The files keep the ornaments, the ayah numbers and the text on separate layers. `optimize.py` takes the text and the ayah numbers, crops the page to them and makes the file smaller. Everything else is left out: the green border, the shape behind each ayah number, and the juz and surah names along the top. On page 86 an ayah number is on the layer of the text instead, so it is found by the ornament around it.

Numbers in the finished file are rounded. That moves shapes by at most 0.016% of the width of the page, far too little to see. It also saves the position of each surah title and ayah number.


## Finding the ayahs

`positions.py` sorts the ayah numbers on each page from top to bottom and right to left, which is the order they are read in. It then counts through the surahs to work out which ayah each one belongs to. If the total isn't the expected 6,236 it stops, because one missing number would make every ayah after it wrong.


## Splitting the lines

A page is a collection of separate shapes: joined letters, dots and marks. The hard part is the marks between two lines, which could belong to either. The closest line is often the wrong one.

The original files give a better clue, because the shapes are stored almost entirely one line at a time. `line_split.py` goes through them in that order, and a mark between two lines goes with the line being drawn at that point. A few shapes are stored out of order. Those go with the nearest letter.

The shapes themselves are copied, never redrawn. `line_split.py --debug` also saves `output/003/debug.svg`, which shows each line in a different color.


## Finding the words

`build_words.py` makes `scripts/data/words.json`, which says what is on every line. The words are those of the Complex's text. The text also says on which line an ayah starts and ends, but not where the lines break in between. That comes from the page itself: each line gets the words that have the letters, dots and marks that are drawn on it.

Every word then gets a character. A font has 13 pages, and its words, signs and ayah numbers are numbered from `U+E000` in reading order. Those characters are set aside for private use, so they don't mean anything else.


## Making the fonts

The fonts have the outlines of the original pages, not new ones. First `match_words.py` finds out which word every shape belongs to. The text says how many groups of joined letters, dots and marks each word has, so the shapes of a line are shared out from right to left. If the first word has two groups of letters, it gets the first two. This only works when a line has exactly the shapes of its text, and anything else is an error.

`build_fonts.py` then puts the shapes of each word in one character, and makes that character as wide as the word's place on the line. The font gets the name of its first and last page, such as `QuranPages-040-052`.

Every font is saved twice: as WOFF2 for websites in `fonts/woff2/`, and as OTF for apps in `fonts/otf/`. WOFF2 is an OTF font that is packed smaller, so nothing in the font changes. There are no TTF files, because those have another kind of curves, and the letters would only be almost the same.

There are 47 fonts for the text, and one for the surah titles and basmalas. Two things are placed a little differently than on the original pages:

- **The basmala** is always in the same place on its line. On the original pages it is up to 1.2% of the page's width away from there. It is the same character for every surah, apart from surah 2, where it is written narrower to fit page 2, and 95 and 97, where it starts with a shadda.
- **The titles of pages 1 and 2** are part of the frame on the original pages, so in the HTML they are on a line above the text.

In the SVGs, ayah numbers are only digits. In the fonts each number is one character together with its ornament, and the number alone is another character, numbered from `U+F000`. The ornament is the one of the font that the Complex publishes with its text. The Illustrator files have a filled green shape instead, which only works with a color of its own. The outlined one has the same middle as that shape and the same width, about 5% of the page. On 19 of the original pages the shape is a little narrower, by up to 7%, and there we use the usual size.

For the SVGs, `build_pages.py` saves both ornaments in `output/ornaments/`, using `ornaments.py`. They are drawn in a box of the same size, and the page files have the place and size of that box for every ayah, so either one fits.

The frames around the surah titles are made in the same way, from the same two sources. The filled one is a green shape on the original pages, with an opening for the title. The outlined one is a character of the text font. It is as wide as the filled one and a little less high. All frames have the same size on the original pages, apart from the one on page 564, which is 0.6% narrower and gets the usual size. The outlined one is also in the font of the surah titles. Its lines cross each other, so there the scripts keep the outlines exactly as they are in the text font.


## Saving the data

`build_pages.py` puts everything about a page in one file, such as `output/050/page.json`: the words and characters of `scripts/data/words.json`, and the positions of the lines, words, ayah numbers, ornaments and frames. `scripts/data/words.json` itself is only for these scripts, because it has the whole Quran in one file.

The box of a word is the space that it has in the font. An ornament is a little wider than the space of its number, so it takes some from the boxes next to it. That way boxes never overlap.

`build_db.py` makes the database from those files. It is arranged for apps: every word, sign and ayah number is a row of one table with its ayah, its character and its whole box, so drawing, highlighting and tapping only need that table. What is the same everywhere is left out, such as the names of the files. It adds the text of whole ayahs, and the plain text that the Complex publishes with it, for searching.


## The website

[The website](https://batoulapps.github.io/QuranPages/) has examples of what can be made with the files, documentation, a viewer for all pages, a page that shows how the checks work, and one with the places that needed manual review. To see it on your computer:

```sh
python scripts/build_site.py
python -m http.server --directory _site
```

Its pages are in `website/`. `build_site.py` puts them in `_site/` with links to `output/` and `fonts/woff2/`, so the viewer always shows the finished files themselves. The text on it is set in the font that comes with the Complex's text. It stops if the finished files aren't exactly the ones that were verified. To look at a change before that, add `--without-check`. After every push to `main`, GitHub runs the tests, and publishes the same folder if they pass.

The documentation shows the code of the examples in `website/examples/` and runs them, so a change there also changes the page.

Some files of the website are made by scripts, which use the checks themselves:

```sh
python scripts/build_demo.py      # website/demo.json and website/original.svg, for page 50
python scripts/build_review.py    # website/review.html, after a change to scripts/checks/look_check/
```
