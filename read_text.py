"""Read the text of the Quran that the King Fahd Complex publishes.

It is read straight from their zip, and only when that has the fingerprint that they publish
with it. Besides the text of each ayah, it has the page and the lines that it is on.
"""

import json
import re
import zipfile
from functools import cache
from pathlib import Path
from typing import NamedTuple

import read_ai

ROOT_DIR = Path(__file__).resolve().parent
TEXT_FILE = ROOT_DIR / "sources" / "quran-data-hafs-3.0.zip"
TEXT_URL = "https://qurancomplex.gov.sa/files/quran-data-hafs-3.0.zip"
# as published on https://qurancomplex.gov.sa/quran-developer-platform
TEXT_CHECKSUM = "6d4b6b2b6a290bda1d8e3179bc6aab7d49f6faedd3f2d31f7d589d5e6e99f8f4"
NAME = "kfgqpc_hafs_v30/kfgqpc_hafs_v30-data/kfgqpc_hafs_v30.json"
FONT_NAME = "kfgqpc_hafs_v30/kfgqpc_hafs_v30-font/kfgqpc_hafs_v30.ttf"
AYAH_END = "\u06dd"  # the ornament around an ayah number
OPENING_PAGES = (1, 2)
AYAH_COUNT = 6236

# the signs of a quarter and of sajda, which are drawn next to the words
SIGNS = {"۞": "quarter", "۩": "sajda"}

# words of the plain text that are misspelled in the download, with their right spelling
CORRECTIONS = {"24:33": ("يكرهن", "يكرههن")}  # a letter is missing


class Ayah(NamedTuple):
    page: int
    first_line: int  # counted as in the drawings, which don't have the first two titles
    last_line: int
    words: list  # and signs
    juz: int
    plain_text: str


def read_ayah(record):
    """Return (its key, the ayah) for one record of the data."""
    number = record["aya_no"]
    match = re.fullmatch(rf"(.+) {AYAH_END}([٠-٩]+)", record["aya_text_unicode"])
    if not match or int(match[2]) != number:
        raise ValueError(
            f"ayah {record['sura_no']}:{number} doesn't end with its number"
        )
    # some signs are written against a word, and others apart from it
    words = re.sub(f"([{''.join(SIGNS)}])", r" \1 ", match[1]).split()
    page = record["page"]
    above = 1 if page in OPENING_PAGES else 0
    lines = record["line_start"] - above, record["line_end"] - above
    # without the lines that make some words longer and the characters that can't be seen,
    # because nobody would type those in a search
    plain = re.sub("[\u0640\u200e]", "", record["aya_text_emlaey"])
    key = f"{record['sura_no']}:{number}"
    plain = " ".join(correct(key, plain.split()))
    return key, Ayah(page, *lines, words, record["jozz"], plain)


def correct(key, words):
    """Return the words of the plain text of an ayah with the right spelling."""
    if key not in CORRECTIONS:
        return words
    wrong, right = CORRECTIONS[key]
    if words.count(wrong) != 1:
        raise ValueError(f"the plain text of {key} doesn't have {wrong} once")
    return [right if word == wrong else word for word in words]


@cache
def read_records():
    """Return the records of the data, one for each ayah, in order."""
    read_ai.check_file(TEXT_FILE, TEXT_CHECKSUM)
    with zipfile.ZipFile(TEXT_FILE) as file:
        return json.loads(file.read(NAME).decode("utf-8-sig"))


@cache
def read_text():
    """Return {"surah:ayah": Ayah} in order."""
    ayahs = dict(map(read_ayah, read_records()))
    if len(ayahs) != AYAH_COUNT:
        raise ValueError(f"the text has {len(ayahs)} ayahs")
    return ayahs


def read_names():
    """Return {number of the surah: its name in Arabic}."""
    return {record["sura_no"]: record["sura_name_ar"] for record in read_records()}
