# Quran Pages

The 604 pages of Mushaf Al-Madinah, ready to use in apps, websites and print. They come in three formats, all with the same words on every line:

| Format | What you get | Good for |
| --- | --- | --- |
| [Pages](#pages) | one SVG for each page | showing or printing whole pages |
| [Lines](#lines) | one SVG for each line | showing a page line by line, or fitting it to a screen |
| [Words](#words) | fonts in which every word is one character | selecting or highlighting words and ayahs, and small downloads |

The [data](#data) has every surah, ayah, line and word with its position, as JSON for each page and as one SQLite database.

**[See what you can build](https://batoulapps.github.io/QuranPages/)** with them, or [browse the pages](https://batoulapps.github.io/QuranPages/viewer.html) in all three formats. The [documentation](https://batoulapps.github.io/QuranPages/documentation.html) describes every file, and has complete examples for websites and apps.

Everything is made from two official downloads of the King Fahd Complex, its files for the printed mushaf and its text of the Quran, and [every step is verified](#verification).


## Getting started

All of the finished files are in this repository, so there is nothing to install or build. Download everything, which is about 320 MB:

```sh
git clone --depth 1 https://github.com/batoulapps/QuranPages.git
```

Or only the files you need, for example one page:

```sh
curl -O https://raw.githubusercontent.com/batoulapps/QuranPages/main/output/050/page.svg
```

Every page has its own folder. These are the files for page 50, and the ones for all pages:

| File | What it is |
| --- | --- |
| `output/050/page.svg` | the page |
| `output/050/1.svg` to `15.svg` | its lines, from top to bottom |
| `output/050/page.html` | the page as a web page, made with the word fonts |
| `output/050/page.json` | its lines, words and ayah numbers, with their characters in the fonts and their positions |
| `output/ornaments/` | the ornament around ayah numbers and the frame around surah titles, outlined and filled |
| `fonts/woff2/` | the word fonts for websites |
| `fonts/otf/` | the same fonts for mobile and desktop apps |
| `output/surah.json` | the names of the surahs, and the page of every ayah |
| `output/quran.db` | all of the data as a database |


## Pages

Each page is an SVG that stays sharp at any size. The border and margins are removed, so only the text and ayah numbers are left:

```html
<img src="output/050/page.svg" alt="Page 50">
```

The `viewBox` of a page is 345 × 550, apart from pages 1 and 2, where it is 235 × 235. The files are about 570 KB each, or 225 KB with gzip.

**Changing the color.** Put the SVG in the page itself instead of in an `<img>`, and set the color with CSS. This also works for lines:

```css
svg path { fill: currentColor; }
```

**Marking a word or an ayah.** `output/050/page.json` has a box for every word, and for the part of an ayah on each line. They are in the `viewBox` of the page, so they can be drawn behind it:

```html
<svg viewBox="0 0 345 550">
  <rect x="242.38" y="77.73" width="18.51" height="35.87" fill="#bfe8c1"/>
  <image href="output/050/page.svg" width="345" height="550"/>
</svg>
```

Boxes on a line touch each other, and those of all lines together cover the text. So they also tell which word or ayah was tapped. [Data](#data) describes the file.

**Adding the ornaments.** The pages and lines have the ayah numbers without the ornaments around them, so you can choose whether to show them and in what color. There are two in `output/ornaments/`:

- `ayah.svg` is from the font that the Complex publishes with its text. The word fonts have this one too.
- `ayah-filled.svg` is the one of the original pages. It is a single shape that goes behind the number, so give it a light color.

The same file has the top left corner of each one, as `ornament_x` and `ornament_y` of the ayah number, and their size, as `ornament_width` and `ornament_height` of the page. They are the same for both, and you can also use them for an ornament of your own:

```html
<svg viewBox="0 0 345 550">
  <use href="output/ornaments/ayah.svg#ornament"
       x="298.04" y="88.29" width="17.2" height="22.78" fill="#7a7a7a"/>
  <image href="output/050/page.svg" width="345" height="550"/>
</svg>
```

For a single line, use its `viewBox`, and only the ornaments of that line:

```html
<svg viewBox="0 79 345 50">
  <use href="output/ornaments/ayah.svg#ornament"
       x="298.04" y="88.29" width="17.2" height="22.78" fill="#7a7a7a"/>
  <image href="output/050/3.svg" y="79" width="345" height="50"/>
</svg>
```

Without a `fill` the outlined one has the color of the text, and the filled one is green, as it is printed. Browsers only load the `href` of a `<use>` from the same website, and not from a file that was opened from disk. An `<image>` works there too, but its color can't be changed.


**Adding the frames of the surah titles.** These come in the same two versions, as `surah.svg` and `surah-filled.svg`. A title has the top left corner of its frame as `frame_x` and `frame_y`, and all frames have the same size:

```html
<use href="output/ornaments/surah.svg#frame"
     x="5.17" y="5.77" width="331.89" height="37.09" fill="#7a7a7a"/>
```

The titles of pages 1 and 2 don't have one, because on the original pages they are part of the page border.


## Lines

Every page has 15 lines, apart from pages 1 and 2, which have 7. The surah titles and basmalas are lines too.

```html
<img src="output/050/3.svg" alt="Page 50, line 3">
```

The `viewBox` of a line says where it belongs on the page. Line 3 of page 50 has `0 79 345 50`, so on a page that is 550 high it starts 14.4% from the top. Each line has 9.1% of the height of the page, and they overlap a little, because marks can reach above or below them. To rebuild the page, place each line at its own position instead of stacking them.

On a screen that is taller than the page, you can add the same space between all lines until they fill it. The letters then keep their proportions, which they don't when the whole page is stretched.


## Words

In these fonts every word is a single character. A page is then ordinary text on a web page: words can be clicked, colored and highlighted, and an ayah can continue on the next line. All 48 fonts together are 29 MB, and a page needs one or two of them.

The files in `fonts/woff2/` are for websites. Mobile and desktop apps need the ones in `fonts/otf/`, which are 80 MB. They are the same fonts, and only the packaging is different.

Each font has the words of 13 pages and is named after them, so `QuranPages-040-052.woff2` has pages 40 to 52. The surah titles and the basmalas are in `QuranPages-Headings.woff2`. The PostScript name, which iOS and Mac apps use, is the file name without `.otf`. The [documentation](https://batoulapps.github.io/QuranPages/documentation.html#apps) shows how to add them to an app.

`output/050/page.html` is a complete example, with each ayah marked as `data-ayah="3:1"`. It loads its fonts from `fonts/woff2/`, so keep `output/` and `fonts/` next to each other.

This is all that is needed for one line:

```html
<style>
  @font-face { font-family: QuranPages-040-052; src: url("fonts/woff2/QuranPages-040-052.woff2"); }
  .line {
    font: 36px/1.7513 QuranPages-040-052;
    text-align: center;
    white-space: nowrap;
    direction: rtl;
    unicode-bidi: bidi-override;
    -webkit-font-smoothing: antialiased;
    -moz-osx-font-smoothing: grayscale;
  }
</style>
<div class="line">&#xe530;&#xe531;&#xe532;&#xe533;&#xe534;&#xe535;&#xe536;&#xe537;&#xe538;&#xe539;&#xe53a;&#xe53b;&#xe53c;</div>
```

- **Center every line, and don't put spaces between the words.** The fonts already have the right space in them.
- **Set the direction as above**, with both `direction` and `unicode-bidi`. Browsers would otherwise put the words in reverse order, even in a page marked `dir="rtl"`.
- **Turn off font smoothing on macOS**, as in the last two lines. Browsers there draw text thicker than it should be.
- **Use the line height of the page.** It is 1.7513, or 1.3602 on pages 1 and 2. A page is 16.846em wide.

**Highlighting words.** Letters reach into the lines above and below, so a `background` on a word would cover parts of its neighbors. Draw it behind the text of the whole page instead:

```css
.page { isolation: isolate; }
.chosen { position: relative; }
.chosen::before {
  content: ""; position: absolute; inset: 0; z-index: -1; background: #bfe8c1;
}
```

**Ayah numbers.** Each number is one character together with its ornament, so they have the same color. The fonts also have every number without the ornament, as wide as the other one. You can use that to leave the ornament out, or to [add one from an SVG](#pages) in another color. The ornament reaches a little past the sides of its character, by up to 0.3em, so for highlighting whole ayahs it is best to use [the boxes in the data](#data).

**Frames around surah titles.** The outlined frame is the character `U+E200` in `QuranPages-Headings`, so it can have another color than the title. Put it in the middle of the same box that the SVGs have.

**Which character is which word** is in the data of the page, together with its text. The words of a font are numbered in reading order from `U+E000`, and the ayah numbers without an ornament from `U+F000`. The same character is a different word in another font, so always use it with the font of its page. The characters don't mean anything to screen readers, search or copy and paste, so use the text for that.


## Data

The data comes in two forms:

- **JSON** has a file for each page, for websites that show one page at a time. They are about 4 KB each with gzip.
- **SQLite** has everything in one database of 12 MB, for apps, and for searching or counting in the whole Quran.

All sizes and positions are in the units of the `viewBox` of the SVGs. `x` and `y` are the top left corner of something, or the middle of an ayah number.

### JSON

`output/050/page.json` has the page and its lines from top to bottom. This is a part of line 3:

```json
{"number": 50, "width": 345, "height": 550, "svg": "050/page.svg", "font": "QuranPages-040-052",
 "ornament_width": 17.2, "ornament_height": 22.78, "lines": [
  {"number": 3, "type": "text", "y": 77.73, "height": 35.87,
   "svg": "050/3.svg", "svg_y": 79, "svg_height": 50, "ayahs": [
    {"surah": 3, "number": 1, "juz": 3, "x": 298.04, "width": 41.47,
     "words": [
      {"position": 1, "type": "word", "text": "الٓمٓ", "code": "\ue530", "x": 315.24, "width": 24.27}],
     "marker": {"code": "\ue531", "plain_code": "\uf029", "x": 306.64, "y": 100.63,
                "ornament_x": 298.04, "ornament_y": 88.29}}]}]}
```

- A word is as high as its line, so `y` and `height` are only there. Letters can reach out of their box.
- `svg_y` and `svg_height` are where the SVG of the line goes. It is higher than the line, so that it has all of its letters.
- `position` counts the words of an ayah from 1. The signs for a quarter (۞) and for sajda (۩) are in the same list with another `type`, and aren't counted.
- `marker` is the ayah number. If an ayah continues on the next line, only its last line has it. `code` has the ornament around it and `plain_code` doesn't.
- A surah title or basmala has its `surah`, and one character for the whole line, in the font `QuranPages-Headings`.
- `frame_x` and `frame_y` of a surah title are where the frame around it goes.
- The surah titles of pages 1 and 2 aren't in the SVGs. They are line 0, without a position.

`output/surah.json` has the names of the surahs, where each one starts, and `ayah_pages`, with the page of every ayah. So the page of 2:255 is number 255 in that list of surah 2.

### Database

`output/quran.db` has these tables. The [documentation](https://batoulapps.github.io/QuranPages/documentation.html#database) explains every column.

| Table | One row for each |
| --- | --- |
| `surah` | surah, with its names, first page and juz |
| `page` | page, with its size and font |
| `line` | line, with its position, and the character of a surah title or basmala, and the place of the frame |
| `ayah` | ayah, with its text, juz and page, and the place of its ornament |
| `word` | word, sign or ayah number, with its text, character and position |

What was tapped on page 50, at 250 across and 90 down:

```sql
SELECT surah, ayah, position, text FROM word
WHERE page = 50 AND x <= 250 AND 250 < round(x + width, 2)
  AND y <= 90 AND 90 < round(y + height, 2);
```

Boxes touch each other, so the left and top edges belong to a box, and the right and bottom ones to the next. The sums are rounded because they can be off by a tiny fraction.

The boxes to highlight an ayah:

```sql
SELECT page, line, min(x) AS x, y, max(x + width) - min(x) AS width, height
FROM word WHERE surah = 2 AND ayah = 255
GROUP BY line ORDER BY line;
```

Everything needed to show line 3 of page 50 with the fonts, where `char(code)` is the character:

```sql
SELECT code, text FROM word WHERE page = 50 AND line = 3 ORDER BY id;
```

Searching, in the usual spelling and without tashkeel:

```sql
SELECT surah, number, text FROM ayah WHERE plain_text LIKE '%الحي القيوم%';
```

`plain_text` is the plain text that the Complex publishes, without the lines that stretch some of its words. It is meant for searching, and `text` for showing. One word is corrected: in 24:33 the Complex's plain text has يكرهن, where a letter is missing, and the database has يكرههن, as in `text`.


## Sources

Everything starts from two downloads of the King Fahd Complex, exactly as the Complex publishes them:

| Download | What is made from it |
| --- | --- |
| [Illustrator files of the mushaf](https://qurancomplex.gov.sa/mushaf-printing), `1441-mushaf-hafs-ai.zip` | All letters and tashkeel: the pages, the lines and the fonts |
| [Text of the Quran](https://qurancomplex.gov.sa/quran-developer-platform), `quran-data-hafs-3.0.zip` | All words, in the JSON files and the database |

Both are also kept in [the releases of this repository](https://github.com/batoulapps/QuranPages/releases/tag/sources-1), unchanged. The Complex publishes a fingerprint of each file, and nothing is made here unless it matches.

The English names, translations and juz of the surahs, in `scripts/data/surah.json`, are from batoulapps/quran-svg.


## Verification

Everything here is checked against those two downloads, on all 604 pages:

- **Nothing is lost, added or changed.** Every letter, dot and mark is followed from the Illustrator files to the SVGs and fonts.
- **Every word is the right one, on the right line.** The letters, dots and marks drawn on each line have to be those of the Complex's text.
- **It looks right.** Every finished page and line is opened in Chrome and compared.

The files in this repository are the ones that passed. You can [try the checks on a page](https://batoulapps.github.io/QuranPages/verification.html), and [see the places that needed manual review](https://batoulapps.github.io/QuranPages/review.html), such as marks that sit close together between two lines.

[Full verification](docs/verifying.md) has the latest results, how each check works, and what isn't covered. [How it works](docs/generating.md) explains how the files are made.


## License

The pages and the text are the work of the King Fahd Complex, and the fonts in `fonts/` are made from those pages. The scripts and the word data have the [MIT license](LICENSE).
