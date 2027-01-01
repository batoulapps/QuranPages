"""Find which word every shape of a page belongs to.

The shapes on a line are recognised by verify_text.py, and the text says how many letters,
dots and marks of each kind every word has. So each kind is shared out from right to left:
if the first word has two groups of letters, it gets the first two, and so on. This only
works when a line has exactly the shapes of its text, and anything else is an error.
"""

import json

import read_text
import render_words
import verify_text

import numpy as np

# Letters that start this close together, in page units, can be above each other, such as
# the end of one word and the start of the next. Then the shorter ones come first.
SAME_START = 4
IGNORED = ("hole", "speck", "letter piece", "stroke", "dot", "two dots", "sajda bar")


class Word:
    """A word, sign, ayah number, title or basmala of a page."""

    def __init__(self, line, kind, text, font, character, number=None):
        self.line, self.kind, self.text = line, kind, text
        self.font, self.character = font, character
        self.number = number  # the character of an ayah number without its ornament


def read_words(page_number):
    """Return the words of a page in reading order, with their lines in the drawing."""
    page = render_words.load_words()[page_number]
    # the titles of the first two pages are part of the frame, which isn't drawn
    is_opening = page_number in read_text.OPENING_PAGES
    words = []
    for number, line in enumerate(page["lines"], 0 if is_opening else 1):
        if number == 0:
            continue
        if line["type"] != "text":
            words.append(Word(number, line["type"], "", line["font"], line["code"]))
            continue
        for ayah in line["ayahs"]:
            for code, text in ayah["words"]:
                kind = read_text.SIGNS.get(text, "word")
                words.append(Word(number, kind, text, page["font"], code))
            if "marker" in ayah:
                codes = ayah["marker"], ayah["number"]
                words.append(Word(number, "marker", "", page["font"], *codes))
    return words


def expected_shapes(page_number, line, words):
    """Return how many shapes of each kind every word of a line is drawn with."""
    expected = [verify_text.expected_shapes(word.text) for word in words]
    exceptions = json.loads(verify_text.EXCEPTIONS_FILE.read_text(encoding="utf-8"))
    exception = exceptions["lines"].get(f"{page_number}:{line}")
    if exception and "word" in exception:
        [i] = [i for i, word in enumerate(words) if word.text == exception["word"]]
        expected[i].update(exception["difference"])
    return expected


def in_reading_order(letters, right, left, scale):
    """Return groups of joined letters from the first to the last."""
    order = sorted(letters, key=lambda k: -right[k])
    limit = SAME_START * scale
    for end in range(1, len(order)):
        for i in range(end, 0, -1):
            first, second = order[i - 1], order[i]
            is_same = right[first] - right[second] < limit
            if not is_same or left[first] >= left[second] - limit:
                break
            order[i - 1], order[i] = second, first
    return order


def share_out(shapes, sizes, counts):
    """Give shapes to words in order. Returns the word of each, or None if they don't fit.

    A shape can count for more than one, because two dots can be drawn together.
    """
    places = np.repeat(np.arange(len(counts)), counts)
    ends = np.cumsum(sizes, dtype=int)
    if sum(sizes) != len(places):
        return None
    first, last = places[ends - sizes], places[ends - 1]
    return first if (first == last).all() else None


def match_line(page_number, page, line, words):
    """Return {shape: position in words} for the letters, dots and marks of a line."""
    names, middle = page["names"], (page["low"][:, 0] + page["high"][:, 0]) / 2
    on_line = (page["lines"] == line) & (page["markers"] < 0)
    is_opening = page_number in read_text.OPENING_PAGES
    expected = expected_shapes(page_number, line, words)

    def from_right(shapes):
        return sorted(shapes, key=lambda k: -middle[k])

    letters = in_reading_order(
        np.where(on_line & (names == verify_text.LETTER))[0],
        page["high"][:, 0],
        page["low"][:, 0],
        verify_text.OPENING_SCALE if is_opening else 1,
    )
    kinds = [(verify_text.LETTER, letters, [e[verify_text.LETTER] for e in expected])]
    # fathas and kasras are the same stroke, above and below their letters
    strokes = {"fatha": [], "kasra": []}
    for word in words:
        found = [kind for kind, *_ in verify_text.expected_places([word.text])[0]]
        for kind, counts in strokes.items():
            counts.append(found.count(kind))
    grid = verify_text.page_grid(page_number)[:2]
    drawn = verify_text.drawn_strokes(page, line, grid, sum(strokes["fatha"]))
    for (kind, counts), shapes in zip(strokes.items(), drawn):
        kinds.append((kind, from_right(shapes), counts))
    dots = np.where(on_line & np.isin(names, ["dot", "two dots"]))[0]
    kinds.append(("dots", from_right(dots), [e["dots"] for e in expected]))
    others = {k for e in expected for k in e} | set(names[on_line])
    for kind in sorted(others - {verify_text.LETTER, "dots", *IGNORED}):
        shapes = from_right(np.where(on_line & (names == kind))[0])
        kinds.append((kind, shapes, [e[kind] for e in expected]))

    owners = {}
    for kind, shapes, counts in kinds:
        sizes = np.array([2 if names[k] == "two dots" else 1 for k in shapes], int)
        found = share_out(shapes, sizes, counts)
        if found is None:
            raise ValueError(
                f"{page_number}:{line} has other shapes than its text: {kind}"
            )
        owners.update(zip(shapes, found.tolist()))

    # a bar can be over several words, and belongs to the one that most of it is over
    bars = np.where(on_line & (names == "sajda bar"))[0]
    if len(bars):
        left, right = page["low"][bars, 0].min(), page["high"][bars, 0].max()
        shares = np.zeros(len(words))
        for i, word in enumerate(words):
            if verify_text.SAJDA_BAR in word.text:
                body = [k for k in letters if owners[k] == i]
                start, end = page["low"][body, 0].min(), page["high"][body, 0].max()
                shares[i] = min(right, end) - max(left, start)
        if shares.max() <= 0:
            raise ValueError(
                f"{page_number}:{line} has a bar that isn't over its words"
            )
        owners.update(dict.fromkeys(bars, int(shares.argmax())))
    return owners


def find_words(page_number, page):
    """Return the word of every shape of a page, as a position in the words, and those.

    The page is that of verify_text.recognise_page.
    """
    words = read_words(page_number)
    in_text = page["markers"] < 0
    owners = np.full(len(page["names"]), -1)
    for line in sorted({word.line for word in words}):
        on_line = page["lines"] == line
        chosen = [i for i, word in enumerate(words) if word.line == line]
        if words[chosen[0]].kind in ("title", "basmala"):
            owners[on_line] = chosen[0]
            continue
        text = [i for i in chosen if words[i].kind != "marker"]
        found = match_line(page_number, page, line, [words[i] for i in text])
        for k, i in found.items():
            owners[k] = text[i]

        # small pieces of letters belong to the letter that they are closest to
        letters = [k for k in found if page["names"][k] == verify_text.LETTER]
        for k in np.where(on_line & in_text & (page["parents"] < 0) & (owners < 0))[0]:
            away = page["points"][letters][:, :, None] - page["points"][k][None, None]
            nearest = (away**2).sum(axis=3).min(axis=(1, 2)).argmin()
            owners[k] = owners[letters[nearest]]

        # ayah numbers, from right to left
        numbers = [i for i in chosen if words[i].kind == "marker"]
        markers = set(page["markers"][on_line & ~in_text].tolist())
        ends = {m: page["high"][page["markers"] == m, 0].max() for m in markers}
        if len(numbers) != len(markers):
            raise ValueError(f"{page_number}:{line} has other ayah numbers")
        for i, marker in zip(numbers, sorted(markers, key=lambda m: -ends[m])):
            owners[page["markers"] == marker] = i

    for k in np.where(owners < 0)[0]:  # holes
        parent = page["parents"][k]
        while parent >= 0 and owners[parent] < 0:
            parent = page["parents"][parent]
        owners[k] = owners[parent] if parent >= 0 else -1
    if (owners < 0).any():
        raise ValueError(f"page {page_number} has shapes without a word")
    return owners, words
