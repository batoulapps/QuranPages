"""Put the surahs, pages, lines, ayahs and words in one SQLite database.

They come from the files that build_pages.py saves. Words have everything that is needed to
draw them, to highlight an ayah or to find what was tapped, without asking other tables. The
text of whole ayahs is added, with a plain version of it to search in.
"""

import json
import sqlite3
from pathlib import Path

import positions
import read_text

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "output"
DATABASE_FILE = OUTPUT_DIR / "quran.db"

SCHEMA = """
-- Sizes and positions are in the units of the SVGs, and x and y are the top left corner of
-- something. Codes are code points in a font.

CREATE TABLE surah (
    number INTEGER PRIMARY KEY,
    name_arabic TEXT NOT NULL,
    name_english TEXT NOT NULL,
    name_translation TEXT NOT NULL,
    ayah_count INTEGER NOT NULL,
    page INTEGER NOT NULL REFERENCES page (number),  -- where it starts
    juz INTEGER NOT NULL
);

CREATE TABLE page (
    number INTEGER PRIMARY KEY,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    font TEXT NOT NULL,            -- fonts/woff2/<font>.woff2 and fonts/otf/<font>.otf
    ornament_width REAL NOT NULL,  -- of all ornaments on the page
    ornament_height REAL NOT NULL
);

CREATE TABLE line (
    page INTEGER NOT NULL REFERENCES page (number),
    number INTEGER NOT NULL,       -- from the top, or 0 for a title that isn't in the SVGs
    type TEXT NOT NULL CHECK (type IN ('text', 'title', 'basmala')),
    y REAL,
    height REAL,
    svg_y INTEGER,                 -- where the SVG of the line goes on the page
    surah INTEGER REFERENCES surah (number),  -- only for titles and basmalas, as is the
    code INTEGER,                  -- code of the whole line, in QuranPages-Headings
    frame_x REAL,                  -- where the frame goes, only for titles
    frame_y REAL,
    PRIMARY KEY (page, number),
    CHECK ((type = 'text') = (surah IS NULL) AND (type = 'text') = (code IS NULL))
) WITHOUT ROWID;

CREATE TABLE ayah (
    surah INTEGER NOT NULL REFERENCES surah (number),
    number INTEGER NOT NULL,
    juz INTEGER NOT NULL,
    page INTEGER NOT NULL,
    line INTEGER NOT NULL,         -- where its number is
    text TEXT NOT NULL,
    plain_text TEXT NOT NULL,      -- in usual spelling and without tashkeel, for searching
    plain_code INTEGER NOT NULL,   -- its number without the ornament
    ornament_x REAL NOT NULL,
    ornament_y REAL NOT NULL,
    PRIMARY KEY (surah, number),
    FOREIGN KEY (page, line) REFERENCES line (page, number)
);

CREATE TABLE word (
    id INTEGER PRIMARY KEY,        -- in reading order
    page INTEGER NOT NULL,
    line INTEGER NOT NULL,
    surah INTEGER NOT NULL,
    ayah INTEGER NOT NULL,
    position INTEGER,              -- in the ayah, starting at 1, or null if it isn't a word
    type TEXT NOT NULL CHECK (type IN ('word', 'quarter', 'sajda', 'number')),
    text TEXT NOT NULL,
    code INTEGER NOT NULL,         -- in the font of the page
    x REAL NOT NULL,
    y REAL NOT NULL,
    width REAL NOT NULL,
    height REAL NOT NULL,
    UNIQUE (surah, ayah, position),
    CHECK ((position IS NULL) = (type != 'word')),
    FOREIGN KEY (page, line) REFERENCES line (page, number),
    FOREIGN KEY (surah, ayah) REFERENCES ayah (surah, number)
);
CREATE INDEX word_line ON word (page, line);
"""

ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def load(name):
    return json.loads((OUTPUT_DIR / name).read_text(encoding="utf-8"))


def pick(record, *names):
    return {name: record[name] for name in names}


def read_words(part):
    """Return the words of an ayah on one line, and its number if it ends there."""
    names = "position", "type", "text", "x", "width"
    words = [pick(w, *names) | {"code": ord(w["code"])} for w in part["words"]]
    if "marker" in part:
        # the number has the rest of the box of the ayah
        width = min(word["x"] for word in words) - part["x"]
        number = {
            "position": None,
            "type": "number",
            "text": str(part["number"]).translate(ARABIC_DIGITS),
            "code": ord(part["marker"]["code"]),
            "x": part["x"],
            "width": round(width, 2),
        }
        words.append(number)
    return words


def read_rows():
    """Return {table: [{column: value}]}."""
    rows = {table: [] for table in ("surah", "page", "line", "ayah", "word")}
    names = "number", "name_arabic", "name_english", "name_translation"
    for surah in load("surah.json"):
        rows["surah"].append(pick(surah, *names, "ayah_count", "page", "juz"))

    texts = read_text.read_text()
    for page_number in range(1, positions.PAGE_COUNT + 1):
        page = load(f"{page_number:03}/page.json")
        names = "number", "width", "height", "font", "ornament_width", "ornament_height"
        rows["page"].append(pick(page, *names))
        for line in page["lines"]:
            record = pick(line, "number", "type", "y", "height", "svg_y")
            if "code" in line:
                record |= {"surah": line["surah"], "code": ord(line["code"])}
            if line["type"] == "title":
                record |= pick(line, "frame_x", "frame_y")
            rows["line"].append({"page": page_number} | record)
            place = {"page": page_number, "line": line["number"]}
            for part in line.get("ayahs", []):
                ayah = place | {"surah": part["surah"], "ayah": part["number"]}
                ayah |= pick(line, "y", "height")
                for word in read_words(part):
                    rows["word"].append({"id": len(rows["word"]) + 1} | ayah | word)
                if "marker" in part:
                    marker = part["marker"]
                    text = texts[f"{part['surah']}:{part['number']}"]
                    record = pick(part, "surah", "number", "juz") | place
                    record |= pick(marker, "ornament_x", "ornament_y")
                    record |= {
                        "text": " ".join(text.words),
                        "plain_text": text.plain_text,
                        "plain_code": ord(marker["plain_code"]),
                    }
                    rows["ayah"].append(record)
    return rows


def build_database():
    # written somewhere else first, so a failure doesn't leave half a database
    temporary_file = DATABASE_FILE.with_suffix(".tmp")
    temporary_file.unlink(missing_ok=True)
    database = sqlite3.connect(temporary_file)
    try:
        database.executescript(SCHEMA)
        for table, rows in read_rows().items():
            for row in rows:
                names = ", ".join(row)
                places = ", ".join(f":{name}" for name in row)
                database.execute(
                    f"INSERT INTO {table} ({names}) VALUES ({places})", row
                )
        database.commit()
        problems = database.execute("PRAGMA foreign_key_check").fetchall()
        if problems:
            raise ValueError(f"{len(problems)} rows refer to rows that don't exist")
        database.execute("VACUUM")
    finally:
        database.close()
    temporary_file.replace(DATABASE_FILE)


if __name__ == "__main__":
    build_database()
    print(f"Saved {DATABASE_FILE.relative_to(ROOT_DIR)}")
