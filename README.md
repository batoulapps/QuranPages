# <a href="https://batoulapps.github.io/QuranPages/"><img src="website/icon.svg" alt="" width="25" height="32"></a> Quran Pages

The 604 pages of Mushaf Al-Madinah for apps, websites and print. You can use them as whole pages, as separate lines, or as text in which every word can be selected and styled. The calligraphy and line breaks are always those of the printed mushaf.

- **[About the Project](https://batoulapps.github.io/QuranPages/)**<br>What the files are for, with examples of what you can build and their code.
- **[Viewer](https://batoulapps.github.io/QuranPages/viewer.html)**<br>Browse all 604 pages in each format, and find any surah or ayah.
- **[Documentation](https://batoulapps.github.io/QuranPages/documentation.html)**<br>Choose a format, and learn how to use every file on websites and in apps.

<table>
<tr>
<td align="center" valign="top" width="33%">
<a href="https://batoulapps.github.io/QuranPages/viewer.html#562/page"><img src="docs/pictures/page.png" alt="Page 562 of the mushaf, the start of Surah Al-Mulk" width="200"></a><br>
<b>Pages</b><br>
One SVG for each page
</td>
<td align="center" valign="top" width="33%">
<a href="https://batoulapps.github.io/QuranPages/viewer.html#562/lines"><img src="docs/pictures/line.png" alt="The same page with all lines faded except one" width="200"></a><br>
<b>Lines</b><br>
One SVG for each line
</td>
<td align="center" valign="top" width="33%">
<a href="https://batoulapps.github.io/QuranPages/viewer.html#562/words/67:5"><img src="docs/pictures/ayah.png" alt="The same page with all words faded except those of ayah 67:5, which is on three lines" width="200"></a><br>
<b>Words</b><br>
Fonts with each word as a character
</td>
</tr>
</table>


## What you get

All finished files are in this repository. Every page has its own folder, such as `output/050/` for page 50:

| | Files | Use it for |
| --- | --- | --- |
| **Pages** | `output/050/page.svg` | showing or printing whole pages |
| **Lines** | `output/050/1.svg` to `15.svg` | showing single lines, or fitting a page to a tall screen |
| **Words** | `fonts/woff2/` for websites, `fonts/otf/` for apps | coloring, hiding or selecting words, with fonts in which every word is one character |
| **Web pages** | `output/050/page.html` | a page as HTML, made with the fonts |
| **Data** | `output/050/page.json`, `output/surah.json`, `output/quran.db` | finding, highlighting and searching ayahs and words |
| **Ornaments** | `output/ornaments/` | the ornament around ayah numbers and the frame around surah titles, in any color |

The [documentation](https://batoulapps.github.io/QuranPages/documentation.html) helps you choose a format and describes every file, with complete examples for websites and apps.


## Getting started

There is nothing to install or build. Download everything, which is about 320 MB:

```sh
git clone --depth 1 https://github.com/batoulapps/QuranPages.git
```

Or only the files you need, for example one page:

```sh
curl -O https://raw.githubusercontent.com/batoulapps/QuranPages/main/output/050/page.svg
```

This shows a page with one word highlighted. The position of the word is in `output/050/page.json`:

```html
<svg viewBox="0 0 345 550">
  <rect x="242.38" y="77.73" width="18.51" height="35.87" fill="#bfe8c1"/>
  <image href="output/050/page.svg" width="345" height="550"/>
</svg>
```

The documentation continues from here with [ornaments and colors](https://batoulapps.github.io/QuranPages/documentation.html#pages), [lines](https://batoulapps.github.io/QuranPages/documentation.html#lines), [fonts on websites](https://batoulapps.github.io/QuranPages/documentation.html#fonts) and [in apps](https://batoulapps.github.io/QuranPages/documentation.html#apps), and the [database](https://batoulapps.github.io/QuranPages/documentation.html#database).


## Where it comes from

Everything is made from two official downloads of the King Fahd Complex: its [Illustrator files of the mushaf](https://qurancomplex.gov.sa/mushaf-printing) and its [text of the Quran](https://qurancomplex.gov.sa/quran-developer-platform). The finished files are checked against both, on all 604 pages. The few places that the scripts couldn't check were [reviewed by hand](https://batoulapps.github.io/QuranPages/review.html).

- [Generating the files](docs/generating.md): how the scripts make everything, and how to run them
- [Verifying the files](docs/verifying.md): the latest results, how each check works, and what isn't covered


## License

The pages and the text are the work of the King Fahd Complex, and the fonts in `fonts/` are made from those pages. The scripts and the word data have the [MIT license](LICENSE).
