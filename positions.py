"""Find where every ayah number and its ornament are on the pages."""

import json
from math import ceil
from multiprocessing import Pool
from pathlib import Path
from xml.etree import ElementTree

import optimize
import ornaments

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "output"
SURAHS_FILE = ROOT_DIR / "data" / "surah.json"

PAGE_COUNT = 604
AYAH_NAMESPACE = "https://quranapp.com/svg"

# the first two pages have a shorter, decorated layout
OPENING_PAGES = (1, 2)
OPENING_LINES, OPENING_OFFSET = 7, 20
STANDARD_LINES, STANDARD_OFFSET = 15, 6


def find_page_files(output_dir):
    files = {n: output_dir / f"{n:03}" / "page.svg" for n in range(1, PAGE_COUNT + 1)}
    missing = [
        f"{file.parent.name}/{file.name}"
        for file in files.values()
        if not file.is_file()
    ]
    if missing:
        raise FileNotFoundError(
            f"{len(missing)} of {PAGE_COUNT} pages missing from {output_dir}, "
            f"starting with {missing[0]}. Run optimize.py first."
        )
    return files


def read_markers(filepath, page_number):
    """Return the (x, y) position of each ayah marker on a page, in reading order."""
    root = ElementTree.parse(str(filepath)).getroot()
    page_height = float(root.get("viewBox").split()[3])

    if page_number in OPENING_PAGES:
        lines, offset = OPENING_LINES, OPENING_OFFSET
    else:
        lines, offset = STANDARD_LINES, STANDARD_OFFSET
    line_height = (page_height - (offset * 2)) / lines

    group = root.find(".//*[@id='ayah_markers']")
    if group is None:
        raise ValueError(f"no ayah_markers group in {filepath}")

    markers = [
        (
            float(node.get(f"{{{AYAH_NAMESPACE}}}x")),
            float(node.get(f"{{{AYAH_NAMESPACE}}}y")),
        )
        for node in group
    ]

    # top to bottom, then right to left
    return sorted(markers, key=lambda m: (ceil((m[1] - offset) / line_height), -m[0]))


def number_ayahs(page_markers, surahs):
    """Return {page: [the ayah and position of each number]}."""
    ayahs = [
        (surah["number"], ayah_number)
        for surah in surahs
        for ayah_number in range(1, surah["ayah_count"] + 1)
    ]
    marker_count = sum(len(markers) for markers in page_markers.values())
    if marker_count != len(ayahs):
        raise ValueError(f"found {marker_count} ayah markers, expected {len(ayahs)}")
    following = iter(ayahs)
    return {
        page_number: [
            {"ayah": next(following), "x": x, "y": y}
            for x, y in page_markers[page_number]
        ]
        for page_number in sorted(page_markers)
    }


def add_ornaments(page_number, items):
    """Add the line of each number on a page, and the corner of the ornament around it."""
    found = ornaments.find_ornaments(page_number)
    is_opening = page_number in OPENING_PAGES
    lines = OPENING_LINES if is_opening else STANDARD_LINES
    offset = OPENING_OFFSET if is_opening else STANDARD_OFFSET
    page_height = optimize.OPENING_HEIGHT if is_opening else optimize.STANDARD_HEIGHT
    line_height = (page_height - offset * 2) / lines
    if len(found) != len(items):
        raise ValueError(f"page {page_number} has {len(found)} ornaments")
    for item in items:
        [(x, y, (width, height))] = [
            (x, y, box)
            for x, y, box in found
            if abs(item["x"] - x) < box[0] / 2 and abs(item["y"] - y) < box[1] / 2
        ]
        item["line"] = ceil((item["y"] - offset) / line_height)
        item["ornament_x"] = round(x - width / 2, 2)
        item["ornament_y"] = round(y - height / 2, 2)
    return items


def find_positions():
    """Return {page: [the ayah, line and position of each number, and its ornament]}."""
    surahs = json.loads(SURAHS_FILE.read_text(encoding="utf-8"))
    page_markers = {
        page_number: read_markers(filepath, page_number)
        for page_number, filepath in find_page_files(OUTPUT_DIR).items()
    }
    pages = number_ayahs(page_markers, surahs)
    with Pool() as pool:
        return dict(zip(pages, pool.starmap(add_ornaments, pages.items(), 4)))
