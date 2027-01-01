import pytest

np = pytest.importorskip("numpy")

import match_words
import read_text
import verify_text


def test_text_has_every_ayah_with_its_signs_apart():
    ayahs = read_text.read_text()
    assert len(ayahs) == read_text.AYAH_COUNT
    assert ayahs["1:1"][:3] == (1, 1, 1) and len(ayahs["1:1"].words) == 4
    words = [word for ayah in ayahs.values() for word in ayah.words]
    signs = [word for word in words if set(word) & set(read_text.SIGNS)]
    assert set(signs) == set(read_text.SIGNS)
    assert signs.count("۩") == 15


def test_every_character_of_the_text_is_known():
    words = [word for ayah in read_text.read_text().values() for word in ayah.words]
    known = {*verify_text.DRAWN_AS, *verify_text.LETTERS, verify_text.SAJDA_BAR}
    assert set("".join(words)) <= known


def test_places_of_ayahs_and_words_are_checked():
    ayahs = [("2:6", 1, 1, 2), ("2:7", 1, 2, 3)]
    assert verify_text.check_places({1: (0, 3), 2: (3, 5)}, ayahs) == []
    assert verify_text.check_places({1: (0, 2), 2: (2, 5)}, ayahs) == [
        (2, "ayah 2:7 should be on 1 to 2")
    ]


def test_letters_that_start_together_are_put_in_order():
    # the end of a word is under the start of the next one, and starts further right
    right, left = np.array([100, 60, 61, 20]), np.array([70, 50, 30, 5])
    assert match_words.in_reading_order(range(4), right, left, 1) == [0, 1, 2, 3]
    right = np.array([100, 60, 70, 20])
    assert match_words.in_reading_order(range(4), right, left, 1) == [0, 2, 1, 3]


def test_shapes_are_shared_out_in_order():
    def share_out(sizes, counts):
        found = match_words.share_out(sizes, np.array(sizes, int), counts)
        return None if found is None else found.tolist()

    assert share_out([1, 1, 1], [1, 0, 2]) == [0, 2, 2]
    assert share_out([2, 1], [2, 1]) == [0, 1]
    assert share_out([], [0, 0]) == []
    assert share_out([1, 1], [1, 0, 2]) is None
    # two dots that would be in different words
    assert share_out([2, 1], [1, 2]) is None


@pytest.fixture(scope="module")
def page_3():
    return verify_text.recognise_page(3)


@pytest.mark.parametrize("kind", ["letters", "stroke", "dot", "sukun", "hamza"])
def test_a_missing_or_moved_shape_is_noticed(page_3, kind):
    owners, words = match_words.find_words(3, page_3)
    assert len(set(owners.tolist())) == len(words)

    shape = np.where((page_3["names"] == kind) & (page_3["lines"] == 4))[0][0]
    names, lines = page_3["names"].copy(), page_3["lines"].copy()
    names[shape], lines[shape] = "speck", 5
    with pytest.raises(ValueError, match="3:4 has other shapes than its text"):
        match_words.find_words(3, {**page_3, "names": names})
    with pytest.raises(ValueError, match="has other shapes than its text"):
        match_words.find_words(3, {**page_3, "lines": lines})


def test_bar_belongs_to_the_word_it_is_over():
    page = verify_text.recognise_page(251)
    owners, words = match_words.find_words(251, page)
    [bar] = np.where(page["names"] == "sajda bar")[0]
    assert words[owners[bar]].text == "يَسۡجُدُۤ"
