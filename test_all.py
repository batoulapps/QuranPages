from xml.dom import minidom

import build_pages
import line_split
import optimize
import positions
import pytest
import read_ai
import verify_lines
from read_ai import Shape


def test_all():
    optimize.optimize_pages()
    line_split.split_pages()
    build_pages.write_surahs()  # optimize_pages only starts output/surah.json
    assert verify_lines.verify() == {}


def test_find_page_files_ignores_split_lines(tmp_path):
    for page_number in range(1, positions.PAGE_COUNT + 1):
        (tmp_path / f"{page_number:03}").mkdir()
        (tmp_path / f"{page_number:03}" / "page.svg").touch()
    (tmp_path / "003" / "1.svg").touch()

    files = positions.find_page_files(tmp_path)

    assert len(files) == positions.PAGE_COUNT
    assert all(file.name == "page.svg" for file in files.values())


def test_find_page_files_rejects_missing_page(tmp_path):
    with pytest.raises(FileNotFoundError, match="001/page.svg"):
        positions.find_page_files(tmp_path)


def test_number_ayahs_rejects_missing_marker():
    surahs = [{"number": 1, "ayah_count": 2}, {"number": 2, "ayah_count": 1}]

    with pytest.raises(ValueError, match="found 2 ayah markers, expected 3"):
        positions.number_ayahs({1: [(20.0, 5.0), (10.0, 5.0)]}, surahs)


def test_get_offset_applies_full_matrix():
    doc = minidom.parseString(
        '<g transform="matrix(0 1 -1 0 5 7)"><g transform="translate(10 20)"/></g>'
    )

    # a quarter turn maps (10, 20) to (-20, 10), then shifts by (5, 7)
    assert optimize.get_offset(doc.firstChild.firstChild) == (-15, 17)


def test_simplify_leaves_out_points_on_straight_lines():
    d = "M0,0L5,0L9,0L9,4C1 2 3 4 5 6L5,8ZM3,3M1,1L2,2L3,3Z"

    assert optimize.simplify(d) == "M0,0L9,0L9,4C1 2 3 4 5 6L5,8ZM1,1L2,2L3,3Z"


def square(x, y, size=2):
    return f"M{x},{y}L{x + size},{y}L{x + size},{y + size}L{x},{y + size}Z"


def test_number_on_the_text_layer_is_found():
    ornament = Shape(read_ai.ORNAMENTS, read_ai.GREEN, "evenodd", "100", "50", "")
    ornament = ornament._replace(d="M0,0L13,0L13,17L0,17Z")
    letters, digit = square(-60, -20), square(5, 6)
    text = ornament._replace(layer=read_ai.TEXT, d=letters + digit)

    [text], [number] = optimize.find_missing_numbers([ornament], [], [text])

    assert text.d == letters
    assert (number.x, number.y, number.d) == ("105", "56", square(0, 0))
    with pytest.raises(ValueError, match="an ayah has no number"):
        optimize.find_missing_numbers([ornament], [], [text])


GRID = line_split.Grid(width=345, line_count=15, line_height=36, offset=6)


def make_shape(x, line, position=line_split.TEXT_CENTER, height=20):
    y = GRID.offset + (line - 1 + position) * GRID.line_height
    points = [(x, y - height / 2), (x + 2, y + height / 2)]
    return line_split.Shape("", points, "", "#000", False)


def make_line(line):
    return [make_shape(x, line) for x in range(330, 0, -10)]


@pytest.mark.parametrize("order", [[3, 4, 5], [5, 4, 3]])
def test_mark_above_line_end_stays_with_its_line(order):
    # closer to the middle of line 3, but drawn along with line 4
    mark = make_shape(12, 4, position=-0.08, height=3)
    shapes, expected = [], []
    for line in order:
        line_shapes = make_line(line)
        if line == 4:
            line_shapes.insert(-1, mark)
        shapes += line_shapes
        expected += [line] * len(line_shapes)

    assert line_split.assign_lines(shapes, GRID) == expected


def test_mark_drawn_apart_from_its_line_joins_nearest_letter():
    # closer to the middle of line 3, but just above a tall letter on line 4
    mark = make_shape(170, 4, position=0.05, height=3)
    tall_letter = make_shape(172, 4, height=38)
    shapes = [mark] + make_line(5) + make_line(4) + [tall_letter] + make_line(3)

    assert line_split.assign_lines(shapes, GRID)[0] == 4


def test_split_path_keeps_outlines_in_place():
    outlines = line_split.split_path("m10 10 5 0 0 5zm1.5-2c1 0 2 1 2 2")

    assert [d for d, _ in outlines] == ["M10 10l5 0l0 5z", "M11.5 8c1 0 2 1 2 2"]
