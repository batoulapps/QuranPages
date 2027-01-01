"""Make website/demo.json and website/original.svg, for what website/verification.html shows.

It runs the real checks on one page, and on mistakes that are made on purpose.
"""

import json

import match_words  # before numpy, because it limits numpy's threads
import read_ai
import render_words
import verify_fonts
import verify_pages
import verify_text
from paths import WEBSITE_DIR

import numpy as np
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from svgelements import Close, CubicBezier, Matrix, Move
from svgelements import Path as SvgPath
from xml.etree import ElementTree

DEMO_FILE = WEBSITE_DIR / "demo.json"
ORIGINAL_FILE = DEMO_FILE.with_name("original.svg")
PAGE, LINE = 50, 11
STEPS = 100  # in a page unit, for the numbers in the file
FLAT = 0.012  # how far a point can be from a straight line and be left out

# names of verify_text.py for the shapes, as they are shown
NAMES = {
    "letters": "letter groups",
    "stroke": "fatha or kasra strokes",
    "dots": "dots",
    "small alef": "small alef",
    "small waw": "small waw",
    "small ya": "small ya",
    "pause sad": "pause mark",
}
DOTS = {"dot": 1, "two dots": 2}


def straighten(points):
    """Leave out the points of an outline that are on a straight line."""
    points = np.vstack([points, points[:1]])
    keep = np.zeros(len(points), bool)
    far = int(np.hypot(*(points - points[0]).T).argmax())
    keep[[0, far, -1]] = True
    parts = [(0, far), (far, len(points) - 1)]
    while parts:
        start, end = parts.pop()
        if end - start < 2:
            continue
        across, down = points[end] - points[start]
        x, y = (points[start + 1 : end] - points[start]).T
        length = np.hypot(across, down)
        away = np.abs(across * y - down * x) / length if length else np.hypot(x, y)
        middle = start + 1 + int(away.argmax())
        if away.max() > FLAT:
            keep[middle] = True
            parts += [(start, middle), (middle, end)]
    return points[:-1][keep[:-1]]


def make_path(outlines, corner):
    parts = []
    for outline in outlines:
        points = np.round((straighten(outline) - corner) * STEPS).astype(int)
        steps = " ".join(f"{x} {y}" for x, y in np.diff(points, axis=0))
        parts.append(f"M{points[0][0]} {points[0][1]}l{steps}z")
    return "".join(parts).replace(" -", "-")


# --- nothing is lost from the page -------------------------------------------------


def draw_original():
    """Return everything that is filled in the Illustrator file, as an SVG."""
    unit, height = verify_pages.UNIT, verify_pages.PAGE_HEIGHT
    paths = "".join(
        f'<path transform="translate({shape.x} {shape.y})" fill="{shape.fill}" '
        f'fill-rule="{shape.rule}" d="{shape.d}"/>'
        for shape in read_ai.read_page(PAGE)
    )
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 510.236 729.448">'
        f'<g transform="matrix({unit:.6f} 0 0 {-unit:.6f} 0 {height * unit:.3f})">'
        f"{paths}</g></svg>\n"
    )


def show_original():
    """Return the black shapes of the original page that are kept and removed."""
    original, cleaned, lines = verify_pages.read_page(PAGE)
    problems, counts, moved = verify_pages.compare_page(PAGE, original, cleaned, lines)
    assert not problems, problems
    size, corner = verify_pages.text_area(PAGE)
    kept, removed = [], 0
    for shape, _ in original:
        if shape.fill == verify_pages.BLACK:
            curve = shape.curve - corner
            is_text = (curve.max(axis=0) > 0).all() and (curve.min(axis=0) < size).all()
            if is_text:
                kept.append(curve)
            else:
                removed += 1
    assert (len(kept), removed) == (counts["text"], counts["margins"])
    return {
        "corner": corner.tolist(),
        "kept": make_path(kept, np.zeros(2)),
        "keptCount": len(kept),
        "removedCount": removed,
        "decorationCount": counts[verify_pages.GREEN] + counts[verify_pages.WHITE],
        "moved": round(float(moved), 3),
        "lines": [len(line) for line in lines],
    }


# --- a line has the shapes of its text ---------------------------------------------


def show_shapes(page, outlines, corner):
    """Return the shapes of the line by kind, and how many its text should have."""
    on_line = np.where((page["lines"] == LINE) & (page["markers"] < 0))[0]
    words = [
        text
        for ayah in render_words.load_words()[PAGE]["lines"][LINE - 1]["ayahs"]
        for _, text in ayah["words"]
    ]
    expected = sum(
        verify_text.expected_line(words), start=type(verify_text.Counter())()
    )
    found = verify_text.count_shapes(page["names"][on_line])
    assert expected == found, (expected, found)
    # which word each shape belongs to, as in the fonts
    owners, all_words = match_words.find_words(PAGE, page)
    first = next(i for i, word in enumerate(all_words) if word.line == LINE)
    of_line = [w for w in all_words if w.line == LINE and w.kind != "marker"]
    assert [word.text for word in of_line] == words  # there is no ayah number on it
    shapes = []
    for i in on_line:
        name = page["names"][i]
        if name in ("hole", "speck"):
            continue
        # a hole is drawn together with the letter around it
        parts = [i, *on_line[page["parents"][on_line] == i]]
        kind = "dots" if name in DOTS else name
        shapes.append(
            {
                "kind": NAMES.get(kind, kind),
                "count": DOTS.get(name, 1),
                "word": int(owners[i]) - first,
                "path": make_path([outlines[part] for part in parts], corner),
            }
        )
    return {
        "words": words,
        "shapes": shapes,
        "expected": {NAMES.get(k, k): n for k, n in expected.most_common()},
    }


# --- the fonts have the outlines of the page ---------------------------------------


def show_outlines():
    """Return the word where our font and the page are furthest apart, around that place."""
    fonts = {
        name: verify_fonts.open_font(name) for name in render_words.fonts_of_page(PAGE)
    }
    line = [word for word in match_words.read_words(PAGE) if word.line == LINE]
    words = [word for word in verify_fonts.set_page(PAGE, fonts) if word.line == LINE]
    file = render_words.OUTPUT_DIR / f"{PAGE:03}" / f"{LINE}.svg"
    drawn = [
        abs(SvgPath(part.d()) * Matrix(node.get("transform")))
        for node in ElementTree.parse(str(file)).getroot()
        for part in SvgPath(node.get("d")).as_subpaths()
    ]
    drawn_points = [sample(path) for path in drawn]

    worst = (0,)
    for word, placed in zip(line, words):
        outlines = set_glyph(word, placed, fonts[word.font])
        pairs = []
        for outline in outlines:
            points = sample(outline)
            # the outline of the page at the same place
            off = [np.abs(edges(points) - edges(other)).max() for other in drawn_points]
            pairs.append(int(np.argmin(off)))
            other = drawn_points[pairs[-1]]
            apart = np.sqrt(((points[:, None] - other[None]) ** 2).sum(axis=2))
            nearest = apart.min(axis=1)
            if nearest.max() > worst[0]:
                worst = (nearest.max(), points[nearest.argmax()], outlines, pairs)
        assert len(set(pairs)) == len(outlines)
    away, point, outlines, pairs = worst
    assert away < verify_fonts.TOLERANCE, away
    points = np.concatenate([sample(outline) for outline in outlines])
    low, high = points.min(axis=0), points.max(axis=0)
    move = Matrix(f"translate({-point[0]},{-point[1]})")
    return {
        "page": "".join(write_path(abs(drawn[k] * move)) for k in pairs),
        "font": "".join(write_path(abs(outline * move)) for outline in outlines),
        "box": np.round([*(low - point), *(high - low)], 2).tolist(),
        "away": round(float(away), 4),
    }


def set_glyph(word, placed, font):
    """Return the outlines of a word of our font, where verify_fonts.py puts it."""
    font, glyphs, characters = font
    glyph = glyphs[characters[ord(word.character)]]
    size = render_words.EM / font["head"].unitsPerEm
    recorded = verify_fonts.RecordingPen()
    glyph.draw(recorded)
    first = verify_fonts.flatten(recorded.value)[0][0][0]
    corner = placed.contours[0][0][0] - first * (size, -size)
    pen = SVGPathPen(glyphs, ntos=lambda number: f"{number:.6f}")
    glyph.draw(TransformPen(pen, (size, 0, 0, -size, *corner)))
    path = SvgPath(pen.getCommands())
    return [SvgPath(part.d()) for part in path.as_subpaths()]


def sample(path):
    """Return points on an outline that are close to each other."""
    at = np.linspace(0, 1, 40)[:, None]
    points = []
    for segment in path:
        if isinstance(segment, Move):
            continue
        ends = [segment.start, segment.end]
        if isinstance(segment, CubicBezier):
            ends[1:1] = [segment.control1, segment.control2]
            a, b, c, d = np.array([(point.x, point.y) for point in ends])
            points.append(
                a * (1 - at) ** 3
                + 3 * b * at * (1 - at) ** 2
                + 3 * c * at**2 * (1 - at)
                + d * at**3
            )
        else:
            a, b = np.array([(point.x, point.y) for point in ends])
            points.append(a + (b - a) * at)
    return np.concatenate(points)


def edges(points):
    return np.concatenate([points.min(axis=0), points.max(axis=0)])


def write_path(path):
    parts = []
    for segment in path:
        if isinstance(segment, Move):
            parts.append(f"M{segment.end.x:.4f} {segment.end.y:.4f}")
        elif isinstance(segment, CubicBezier):
            points = (segment.control1, segment.control2, segment.end)
            parts.append("C" + " ".join(f"{p.x:.4f} {p.y:.4f}" for p in points))
        elif isinstance(segment, Close):
            parts.append("Z")
        else:
            parts.append(f"L{segment.end.x:.4f} {segment.end.y:.4f}")
    return "".join(parts)


def main():
    page = verify_text.recognise_page(PAGE)
    file = render_words.OUTPUT_DIR / f"{PAGE:03}" / "page.svg"
    outlines = verify_text.read_page(file, is_sampled=False)[0]
    on_line = outlines[page["lines"] == LINE]
    low, high = on_line.min(axis=(0, 1)), on_line.max(axis=(0, 1))
    corner = low - (3, 3)
    demo = {
        "page": PAGE,
        "line": LINE,
        "size": np.round((high - low + 6) * STEPS).astype(int).tolist(),
        "original": show_original(),
        "text": show_shapes(page, outlines, corner),
        "outlines": show_outlines(),
    }
    content = json.dumps(demo, ensure_ascii=False, separators=(",", ":"))
    DEMO_FILE.write_text(content + "\n", encoding="utf-8")
    ORIGINAL_FILE.write_text(draw_original(), encoding="utf-8")
    print(f"Wrote website/{DEMO_FILE.name} and website/{ORIGINAL_FILE.name}")


if __name__ == "__main__":
    main()
