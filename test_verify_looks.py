import json

import pytest

np = pytest.importorskip("numpy")

import read_text
import verify_looks
import verify_text


@pytest.fixture(scope="module")
def readings():
    return json.loads(verify_looks.READINGS_FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def page_19():
    return verify_text.recognise_page(19)


def find_strokes(page, line, word):
    """Return the fathas and kasras of a word, from top to bottom."""
    owners, words = verify_looks.match_words.find_words(19, page)
    [i] = [
        i
        for i, w in enumerate(words)
        if (w.line, verify_looks.plain(w.text)) == (line, word)
    ]
    strokes = np.where((owners == i) & (page["names"] == "stroke"))[0]
    return strokes[np.argsort(page["low"][strokes, 1])]


def test_every_pair_and_title_was_read(readings):
    exceptions = json.loads(verify_text.EXCEPTIONS_FILE.read_text(encoding="utf-8"))
    assert len(readings["pairs"]) == sum(exceptions["unsettled"].values()) == 92
    assert (
        verify_looks.compare({}, read_text.read_names(), {**readings, "pairs": {}})
        == []
    )


def test_swapped_marks_are_noticed(page_19, readings):
    kasra = find_strokes(page_19, 11, "إلى")[-1]
    fatha = find_strokes(page_19, 12, "والركع")
    fatha = min(
        fatha, key=lambda k: abs(page_19["low"][k] - page_19["low"][kasra]).sum()
    )
    expected = {**readings, "pairs": {"019-11": readings["pairs"]["019-11"]}}

    def compare(page, i, j):
        pairs = verify_looks.find_pairs(19, page, [(i, j)])
        return verify_looks.compare(verify_looks.name_pairs(pairs), {}, expected)

    assert compare(page_19, kasra, fatha) == []
    lines = page_19["lines"].copy()
    lines[[kasra, fatha]] = lines[[fatha, kasra]]
    assert compare({**page_19, "lines": lines}, fatha, kasra) == [
        "another mark was read as the kasra of 019-11",
        "another mark was read as the fatha of 019-11",
    ]
    # and so is a word that the mark wasn't read with
    [pair] = verify_looks.find_pairs(19, page_19, [(kasra, fatha)])
    other = {"019-11": pair._replace(kasra=pair.fatha)}
    [problem] = verify_looks.compare(other, {}, expected)
    assert problem.startswith("the kasra of 019-11 was read with")


def test_other_names_and_missing_readings_are_noticed(readings):
    pair = verify_looks.Pair(19, 11, "إِلَىٰٓ", "وَٱلرُّكَّعِ", ())
    names = {112: "الفلق"}
    problems = verify_looks.compare({"019-12": pair}, names, {**readings, "pairs": {}})
    assert problems == [
        "pair 019-12 has no reading",
        "title 112 was read as الإخلاص, not الفلق",
    ]
    known = {**readings, "pairs": {"019-12": {}}}
    assert verify_looks.compare({}, {}, known) == [
        "pair 019-12 was read, but it isn't on the pages"
    ]


def test_pictures_only_have_marks_of_the_original(page_19):
    drawing = verify_looks.read_drawing(19)
    k = np.where(page_19["names"] == "stroke")[0][0]
    mark = (*page_19["low"][k], *page_19["high"][k])
    box = verify_looks.box_around(*mark[:2], verify_looks.PAIR_SIZE)
    svg = verify_looks.draw(drawing, "a mark", box, [mark])
    assert svg.count(verify_looks.KASRA) == 1
    with pytest.raises(ValueError, match="the marks aren't in the original"):
        verify_looks.draw(drawing, "a mark", box, [np.add(mark, 1)])
