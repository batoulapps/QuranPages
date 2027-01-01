"""Save an ayah as an SVG, highlighted on its lines of the page: python ayah.py 2 255"""

import sqlite3
import sys
from pathlib import Path

OUTPUT = Path("output")
SPACE = 6  # above and below the ayah

surah, number = map(int, sys.argv[1:])
database = sqlite3.connect(OUTPUT / "quran.db")
database.row_factory = sqlite3.Row

page = database.execute(
    """
    SELECT page.* FROM page JOIN ayah ON ayah.page = page.number
    WHERE ayah.surah = ? AND ayah.number = ?""",
    (surah, number),
).fetchone()
boxes = database.execute(
    """
    SELECT min(x) AS x, y, max(x + width) - min(x) AS width, height
    FROM word WHERE surah = ? AND ayah = ?
    GROUP BY line ORDER BY line""",
    (surah, number),
).fetchall()

top = boxes[0]["y"] - SPACE
height = boxes[-1]["y"] + boxes[-1]["height"] + SPACE - top
highlights = "".join(
    '<rect x="{x}" y="{y}" width="{width}" height="{height}"/>'.format(**box)
    for box in boxes
)
# only what is inside of the viewBox is shown of the page
content = (OUTPUT / f"{page['number']:03}" / "page.svg").read_text(encoding="utf-8")
content = content[content.index("<svg") :].replace(
    "<svg", f'<svg width="{page["width"]}" height="{page["height"]}"', 1
)
Path(f"{surah}-{number}.svg").write_text(
    f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 {top} {page["width"]} {height}">'
    f'<g fill="#e0f3e1">{highlights}</g>{content}</svg>',
    encoding="utf-8",
)
