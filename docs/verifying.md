# Verifying the files

Everything in this repository is made from two downloads of the King Fahd Complex: the Illustrator files of the printed mushaf, and the text of the Quran. This page explains how the finished files are checked against them, step by step, on all 604 pages. [Generating the files](generating.md) explains how they are made. You can also [follow one page through the checks](https://batoulapps.github.io/QuranPages/verification.html) and try them on it.

- [Results](#results)
- [How everything is connected](#how-everything-is-connected)
- [The original files](#the-original-files)
- [Pages](#pages), [lines](#lines), [fonts](#fonts), [words](#words), [web pages and database](#web-pages-page-files-and-database)
- [Manual review](#manual-review)
- [How it looks in a browser](#how-it-looks-in-a-browser)
- [Known differences](#known-differences)
- [Testing the checks](#testing-the-checks)
- [What is left for a reader](#what-is-left-for-a-reader)


## Results

<!-- results: written by verify.py -->
All checks passed on 2027-01-01. 10,959 files were made from the two downloads of the King Fahd Complex and checked.

| Check | What it compares | Result |
| --- | --- | --- |
| `verify_pages.py` | Illustrator files → finished pages | All 805,536 black shapes in the text of the 604 original pages are in the finished pages, and nothing else is. None moved by more than 0.016% of the width of the page. 36,094 black shapes in the margins and 8,122 green and white ones were removed |
| `verify_lines.py` | finished pages → lines | All 604 pages match |
| `verify_text.py` | lines ↔ the text | All 604 pages match the text, apart from the 8 lines and 92 pairs of marks listed in scripts/checks/text_check/report.md |
| `verify_looks.py` | marks and titles ↔ what was reviewed by hand | All 92 pairs of marks and 114 surah titles are as they were read in the original drawings |
| `verify_fonts.py` | finished pages → fonts | The fonts match the drawings on all 604 pages. No point is off by more than 0.0053% of the width of the page. The OTF files have the same fonts as the WOFF2 files |
| `verify_ornaments.py` | Illustrator files → ornaments and frames, in the fonts and as SVGs | The ornaments of all 6,236 ayah numbers are in the places of the original pages, in the fonts and as SVGs. The filled one is that of the pages, and the outlined one that of the text font. The same is so for the frames of 112 surah titles, and every title fits in them. None is off by more than 0.0049% of the width of the page. 319 of them are a little narrower on the pages, and were stretched to the usual size to compare them |
| `verify_letters.py` | letters in the fonts ↔ the text | Read 154,319 of 156,798 groups of letters, and all have the letters in the text. 74,952 of 77,432 words were read completely, and the other 2,480 are in output/letters.html. The dots, fathas and kasras of all words are on the side they should be |
| `verify_outputs.py` | pages, fonts and words → web pages, page files and database | All 604 web pages and page files are right, and so are the 77,646 words, 6,236 ayahs, 9,046 lines and 114 surahs of the database. The page numbers printed on the originals are too |
| `verify_browser.py` | web pages, pages and lines, as Chrome shows them | Chrome shows all 604 web pages like the SVGs of the whole pages, with nothing more than a pixel away from the other. The black area is the same to within 0.5%. The SVGs of the lines look the same as those of the pages, apart from up to 19% of a pixel where Chrome smooths an edge |
<!-- end of results -->

To run it again:

```sh
pip install -r scripts/requirements.txt
python scripts/verify.py          # about 40 minutes, needs Google Chrome
```

It downloads the two original files if they aren't there, makes everything again from them, and stops at the first check that fails. The results above are only written when all of them pass.


## How everything is connected

```mermaid
flowchart TD
    P["Illustrator files<br>of the King Fahd Complex"] -->|verify_pages.py| C["Finished pages<br>output/003/page.svg"]
    T["Text<br>of the King Fahd Complex"] <-->|verify_text.py| L
    C -->|verify_lines.py| L["Lines<br>output/003/1.svg"]
    C -->|verify_fonts.py| F["Fonts<br>fonts/"]
    P -->|verify_ornaments.py| F
    P <-->|verify_looks.py| L
    T <-->|verify_letters.py| F
    F -->|verify_outputs.py| H["Web pages<br>output/003/page.html"]
    F -->|verify_outputs.py| J["Page files<br>output/003/page.json"]
    J -->|verify_outputs.py| D["Database<br>output/quran.db"]
    T -->|verify_outputs.py| D
    C <-->|verify_browser.py| H
    L <-->|verify_browser.py| C
```

An arrow one way is a copy, which has to be the same. An arrow both ways compares two things that were made separately and have to agree.

| Check | What it shows | How exact |
| --- | --- | --- |
| `verify_pages.py` | The finished pages have all of the text of the Illustrator files, and nothing else | every shape, to within 0.018% |
| `verify_lines.py` | The lines have every shape of the page once | every shape, to within 0.0000003% |
| `verify_text.py` | Every letter, dot and mark is on the right line | counted, with 8 known differences |
| `verify_looks.py` | The marks and titles that can't be counted are the ones that were reviewed by hand | 92 pairs of marks and 114 titles |
| `verify_fonts.py` | The fonts have the same shapes as the pages, in the same places | every point, to within 0.006% |
| `verify_ornaments.py` | The ornaments around the ayah numbers and the frames around the surah titles are in the places of the Illustrator files, in the fonts and as SVGs, and have the outlines of the Complex's files | every point, to within 0.006% |
| `verify_letters.py` | The words have the letters of their text | read by shape, apart from 2,480 words that are only counted |
| `verify_outputs.py` | The web pages, page files and database have the right words and places | every value |
| `verify_browser.py` | The web pages, pages and lines look the same in Chrome | to within a pixel, which is 0.08% |

All percents of a distance are of the width of a page, which is 345 in its `viewBox`. For comparison, a dot is about 0.7% wide.


## The original files

Both files are used exactly as the King Fahd Complex publishes them. The Complex also publishes a SHA-256 fingerprint of each, and every script that reads them stops if it doesn't match:

| File | Published on | Fingerprint |
| --- | --- | --- |
| `1441-mushaf-hafs-ai.zip` | [Printing the mushaf](https://qurancomplex.gov.sa/mushaf-printing) | `c2fa8d93a7c4f689b58eb32756e1ae56cd1b7ce4826f63e09723be8b092224fb` |
| `quran-data-hafs-3.0.zip` | [Platform for developers](https://qurancomplex.gov.sa/quran-developer-platform) | `6d4b6b2b6a290bda1d8e3179bc6aab7d49f6faedd3f2d31f7d589d5e6e99f8f4` |

To check them yourself, compare those pages with what this prints:

```sh
python scripts/get_sources.py
shasum -a 256 scripts/sources/*.zip
```

The first has an Illustrator file for each of the 604 pages, which are the drawings of the printed mushaf. The second has every ayah as text, with its page and the lines that it starts and ends on. One is drawn and the other is typed, so they can confirm each other.


## Pages

`optimize.py` makes the finished pages from the layers of the Illustrator files. `verify_pages.py` doesn't use any of that. It reads the same files with [pypdf](https://pypdf.readthedocs.io), a PDF reader that has nothing to do with this project, and goes by color and place instead of layers. All of the text is black, and the decoration is green or white.

- **Nothing is missing.** Every black shape in the area of the text has to be in the finished page, in the same place and with the same outline. There are 805,536.
- **Nothing is added.** Every shape in the finished page has to be one of those.
- **Nothing that was removed is text.** The 36,094 black shapes that were removed are all outside of that area. They are the page number, the names of the juz and surah, and the signs in the margin. On pages 1 and 2 they are the title, which has to be the one in the font.
- **Nothing was hidden.** No other shape is drawn over the text, and none of it is cut off by a clip path.
- **It looks the same.** The same places have to be filled in the original, in the finished page, and in its lines on top of each other.

No point moved by more than 0.016%, which is from rounding. Anything in a file that the check doesn't know, such as another color, makes it fail.


## Lines

`verify_lines.py` checks that every shape of the page is in its line files exactly once, in the same place. `verify_pages.py` checks that no line file cuts anything off.

A mark on the wrong line would change the text, so `verify_text.py` makes sure that each shape is on the right one. It doesn't use the code that splits the lines. It recognizes marks by their shape and counts everything on a line. If the text has 12 dots, 3 shaddas and 20 groups of joined letters, the page has to have the same. It also reads the ayah numbers digit by digit, and they have to come after the right ayah. Every ayah has to start and end on the page and line that the Complex gives for it.

Counting can't notice a kasra that was swapped with the fatha below it, because both are the same stroke. There are 23,638 places where that could have happened, and the letters around them settle all but 92. Those were [reviewed by hand](#manual-review).

The last split that passed is saved in `scripts/checks/line_checksums.json`. If `verify_lines.py` reports a page after a change to `line_split.py`, run `verify_text.py` and `verify_looks.py`, and look at the page with `line_split.py --debug`. Then `verify_lines.py --update` saves the new split.


## Fonts

`verify_fonts.py` sets every line the way a browser would, using only the widths in the font. Then every point has to be where it is on the page, and the other way around. The furthest is 0.0053% away, or up to 0.018% for a basmala. The same places have to be filled, so that no hole in a letter is closed, and the shapes of each word have to be the ones in its text.

This is done with the WOFF2 files. The OTF files for apps have to have exactly the same data in them, byte for byte, apart from a checksum that each file has of itself.

The basmala is in the same place on every page, which is up to 1.2% from where the original pages have it. It is compared after moving it back.

The finished pages don't have the ornaments around the ayah numbers, so `verify_ornaments.py` compares those with the Complex's files directly. It reads the Illustrator files with another PDF reader than the one the fonts are made with.

There are two ornaments. `ayah-filled.svg` has to have the outline of the original, in the same place, when it is set in the box that is saved for each ayah. `ayah.svg` has to have the outlines of the font that comes with the Complex's text. In the word fonts every ayah number has to consist of the number without an ornament, which `verify_fonts.py` compares with the page, and that same outlined ornament. The ornament has to have the size and middle of the original, and the number can't touch it.

All 6,236 have to be used once. In a few originals the number is cut out of the ornament, and there only the outside is compared. On 19 pages the original ornaments are a little narrower than ours, which have the same size everywhere. Those 319 are stretched to the usual size before they are compared.

The frames around the surah titles are compared in the same way: `surah-filled.svg` with all 112 on the original pages, in the box that is saved for each title, and `surah.svg` and the character in the font of the titles with the font that comes with the Complex's text. The outlines also have to go around in the same direction as there, because that decides what is a hole. No title can touch either frame. The one on page 564 is a little smaller than the others, and is stretched to the usual size first.


## Words

The page files and the database have the text of every word, so it has to be the word that is drawn:

- **The text is the King Fahd Complex text.** `verify_outputs.py` compares every ayah with it, word by word.
- **Each line has the shapes of its words.** `verify_text.py` counts them, and `verify_fonts.py` counts them again for each word.
- **The letters are read.** `verify_letters.py` compares every group of joined letters with all the others in the Quran, and the one that looks most like it has to have the same letters. Letters such as ب and ن only differ in their dots, so those have to be above or below as in the text, and so do fathas and kasras.

This reads 154,319 of the 156,798 groups of letters, and all but 2,480 words completely. Those 2,480 have letters that are only joined like that once in the Quran, or that look too much like others. They are confirmed by their order on the line, and by having the right number of letters, dots and marks. `verify_letters.py` also makes `output/letters.html`, which shows each one above its text.


## Manual review

Two things can't be settled by counting, so they needed manual review:

- **92 pairs of marks.** A kasra of one line and a fatha of the next are so close together that the letters around them don't show which is which.
- **The 114 surah titles.** They are drawn as part of the page, but aren't in the text.

All of them were reviewed on pictures of the Illustrator files, and they agree with the program and with the Complex's text. [They are all presented with their pictures](https://batoulapps.github.io/QuranPages/review.html) for further verification.

`verify_looks.py` makes the same pictures again from the Illustrator files, and nothing in them can have changed since they were reviewed. Every mark has to be with the word that it was read with.


## Web pages, page files and database

`verify_outputs.py` reads the finished files back:

- Every web page has to have the right words, in order, on the right lines and in the right fonts.
- Every page file has to have those too, and the sizes and positions that the check works out again from the fonts and SVGs.
- Every word has to be drawn in the middle of its box. The words of sajda are left out here, because the line above them continues over other words. The size and position of their boxes are still checked.
- The page files are made again from the database, and there can't be any difference. Only the middle of the ayah numbers isn't in the database, so that is left out of the comparison. The words, signs and ayah numbers of the database also have to be in the order they are read in.
- The plain text for searching has to have the same consonants as the marked text, for every ayah. Some letters are left out, such as alif and hamza, because the mushaf often writes them in another way. Three ayahs differ in one more letter, and those are listed in the script. In 24:33 a letter is missing in the plain text that the Complex publishes (يكرهن instead of يكرههن). `read_text.py` corrects that word, and the check compares the corrected text.
- Every ayah number has to be at the position that is saved for it, and is read there digit by digit.
- The page number printed under each original page has to be the number of the file. The page and juz of each surah have to be those on the pages.
- The Arabic names of the surahs have to be those in the Complex's text, and have as many dots and hamzas as the drawn titles. Surah 55 is the only one that is written differently: الرحمٰن there and الرحمن here, because the other names don't have marks either.


## How it looks in a browser

The checks above compare numbers. `verify_browser.py` compares what people see. Chrome opens the finished files as they are, and takes four pictures of every page:

1. The web page, which uses the fonts
2. The whole page as one SVG, `output/003/page.svg`
3. The same SVG with `ayah.svg` in the box that is saved for each ayah
4. The SVGs of the lines, each in the place on the page that its `viewBox` says

**The web page against the whole page with ornaments.** The numbers in the fonts have their ornament, so this is compared with the third picture. Nothing can be drawn more than a pixel away from the other picture, and the black area has to be the same to within 1%. Strokes that are too thick make it about 10% larger. A dot is 8 pixels wide.

**The lines against the whole page.** This compares the second and fourth pictures, and is stricter, because both have the same shapes. Nothing can be moved, and no patch of 3 by 3 pixels can differ by more than 25%. They aren't the same in every pixel, because Chrome smooths the edges of a small SVG a little differently from those of a large one. That is up to 19%.

A few things are allowed for:

- The basmala of the web page is moved to where it is on the original page before the comparison. It can't be further away than 1.3%, and its black area has to be within 1.5%.
- Browsers put text on whole pixels, so a web page can be up to 2 pixels off as a whole. A single pixel that has no other next to it is ignored.
- The text of the web pages is black and the SVGs are `#231f20`, so the pictures are compared as if both were black.
- The titles of pages 1 and 2 aren't in the SVGs. `verify_pages.py` compares those with the original pages.


## Known differences

Every difference is listed. One that isn't in these files makes its check fail, and so does one that is listed but no longer there.

| File | What is in it |
| --- | --- |
| [scripts/checks/text_check/report.md](../scripts/checks/text_check/report.md) | 8 lines where a word is drawn in another way than it is written, such as in two pieces. `scripts/checks/font_check/exceptions.json` has the same 8, and [you can see them](https://batoulapps.github.io/QuranPages/review.html#lines) |
| [scripts/checks/look_check/report.md](../scripts/checks/look_check/report.md) | the 92 pairs of marks and 114 titles that were reviewed by hand |
| `scripts/checks/letter_check/unread.json` | 2,480 words that are confirmed by their place and their number of letters, dots and marks, but not by reading their letters |

Specks smaller than about 0.00005% of the area of a page are left out of the counts. The pages have 46 of them, and they are too small to see.


## Testing the checks

The checks are tested with mistakes made on purpose. `pytest` does this for each check that compares shapes, for example by moving one by 0.03%, removing one, filling a hole or swapping two words. For `verify_browser.py` it damages finished files, such as by cropping a line or making the strokes thicker, and opens them in Chrome.

`verify_text.py --report` also does it with the whole Quran. It moved 24,160 shapes to another line and swapped 19,242 pairs of marks, and didn't miss any.


## What is left for a reader

- **The English surah names and translations** aren't on the pages, so they have nothing to be compared with.
- **Other browsers**, such as Safari and Firefox, haven't been compared. Only Chrome has.
