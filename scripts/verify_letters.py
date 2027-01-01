"""Read the letters that are drawn in each word, and compare them with its text.

verify_text.py and verify_fonts.py count the letters, dots and marks of a word, so they
wouldn't notice another word with the same number of each. This reads them:

- Every group of joined letters is compared with all the others in the Quran, apart from
  its own word. The one that looks most like it has to have the same letters. Strokes can
  be stretched to fill a line, so the ones that don't have an equal are compared again in
  a way that ignores this.
- Letters like ب and ن have the same shape there, and only their dots are different. So
  the dots, and the fathas and kasras, have to be above or below as in the text. The same
  goes for a small seen or meem.

Groups of letters that are only used once can't be read like this, and neither can a few
that look too much like others. The words that have them are listed in
letter_check/unread.json, and any other word that can't be read makes the check fail.

The examples are named by the same text, so a mistake that is made in every word that looks
alike isn't noticed.
"""

import argparse
import itertools
import json
from collections import Counter, defaultdict
from html import escape
from multiprocessing import Pool
from typing import NamedTuple

import render_words
import read_text
import verify_fonts  # before numpy, because it limits numpy's threads
import verify_text
from paths import CHECKS_DIR

import numpy as np

UNREAD_FILE = CHECKS_DIR / "letter_check" / "unread.json"
REVIEW_FILE = render_words.OUTPUT_DIR / "letters.html"

POINTS = 160  # along each outline
FEW = 4  # only every fourth point is used for the first comparison
# letters whose edges are this far apart, in page units, are certain to be in order
IN_ORDER = 3
UNKNOWN = 6  # the distance to letters without any other example
# the second comparison: how many lookalikes, and the cost of stretching a stroke that is
# upright or flat
LOOKALIKES, EXAMPLES = 80, 20
UPRIGHT_COST, FLAT_COST = 0.35, 0.02
STRETCH = 0.35  # how much of an outline can be passed over

ABOVE = {**dict.fromkeys("نفذخزغضظ", 1), **dict.fromkeys("تقة", 2)}
ABOVE.update(dict.fromkeys("ثش", 3))
BELOW = {"ب": 1, "ج": 1, "ي": 2}
STROKES_ABOVE = {"\u064e": 1, "\u064b": 2, "\u08f0": 2}
STROKES_BELOW = {"\u0650": 1, "\u064d": 2, "\u08f2": 2}
# what is higher than this is above the words, as a share of the height of a line
LINE_MIDDLE = verify_text.TEXT_CENTER + 0.05
# marks that are drawn the same above and below a word, and mean something else there
SMALL_MARKS = {
    "small seen": {"above": "\u06dc", "below": "\u06e3"},
    "small meem": {"above": "\u06e2", "below": "\u06ed"},
}
# letters that have the same shape without their dots and hamzas
SAME_SHAPE = {
    **{"ة": "ه", "أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ؤ": "و", "ج": "ح", "خ": "ح"},
    **{"ذ": "د", "ز": "ر", "ش": "س", "ض": "ص", "ظ": "ط", "غ": "ع"},
}


class DrawnWord(NamedTuple):
    key: str  # page:line:position on the line
    text: str
    letters: np.ndarray  # outlines of each group of letters, from right to left
    problem: str  # what is wrong with its dots and strokes
    contours: list


def shape_of(group):
    """Return a group of joined letters without what isn't part of their outline."""
    letters = group.replace("ـ", "")
    shape = ""
    for i, letter in enumerate(letters):
        is_last = i == len(letters) - 1
        letter = SAME_SHAPE.get(letter, letter)
        if letter in "بتث" or (letter in "نيىئ" and not is_last):
            letter = "ٮ"
        elif letter in "يئ":
            letter = "ى"
        elif letter == "ق" and not is_last:
            letter = "ف"
        shape += letter
    return shape


def sample(curve):
    """Return evenly spaced points along an outline."""
    curve = np.vstack([curve, curve[:1]])
    along = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(curve, axis=0).T))])
    at = np.linspace(0, along[-1], POINTS, endpoint=False)
    return np.stack([np.interp(at, along, curve[:, i]) for i in (0, 1)], axis=1)


# --- dots and strokes --------------------------------------------------------------


def side_of(mark, letters):
    """Return whether a mark is above or below the letters.

    That is None when there are letters on both sides.
    """
    is_under = is_over = False
    y = mark[:, 1].mean()
    for x in np.linspace(mark[:, 0].min(), mark[:, 0].max(), 5):
        for start in letters:
            end = np.roll(start, -1, axis=0)
            crosses = (start[:, 0] <= x) != (end[:, 0] <= x)
            (x0, y0), (x1, y1) = start[crosses].T, end[crosses].T
            at = y0 + (x - x0) * (y1 - y0) / (x1 - x0)
            is_under |= bool((at < y).any())
            is_over |= bool((at > y).any())
    if is_under == is_over:
        return None
    return "below" if is_under else "above"


def expected_sides(text):
    """Return how many ({side: dots}, {side: strokes}) a word has."""
    letters = [c for c in text if c in verify_text.LETTERS]
    dots, strokes = Counter(), Counter()
    for i, letter in enumerate(letters):
        is_last = i == len(letters) - 1 or letters[i + 1] == "ء"
        dots["above"] += ABOVE.get(letter, 0)
        dots["below"] += 0 if letter == "ي" and is_last else BELOW.get(letter, 0)
    dots["above"] += 3 * text.count("\u06db")
    # alef with hamza and madda is drawn as hamza, fatha and alef
    for character in text.replace("\u0623\u0653", "\u0623\u064e"):
        strokes["above"] += STROKES_ABOVE.get(character, 0)
        strokes["below"] += STROKES_BELOW.get(character, 0)
    return dots, strokes


def check_sides(text, outlines, names, letters, middle):
    """Return what is wrong with the places of dots, strokes and small marks, if anything.

    The middle is the height of the middle of the line.
    """
    dots, strokes = expected_sides(text)
    hamzas = [o for o, name in zip(outlines, names) if name == "hamza"]
    for kind, expected, around in (
        ("dot", dots, letters),
        ("stroke", strokes, letters + hamzas),
    ):
        found, unclear = Counter(), 0
        for outline, name in zip(outlines, names):
            if name == kind or (kind == "dot" and name == "two dots"):
                size = 2 if name == "two dots" else 1
                side = side_of(outline, around)
                found[side] += size
                unclear += size if side is None else 0
        for side, other in (("above", "below"), ("below", "above")):
            if not found[side] <= expected[side] <= found[side] + unclear:
                return f"has {found[side]} {kind}s {side} instead of {expected[side]}"

    for kind, characters in SMALL_MARKS.items():
        drawn = [o[:, 1].mean() for o, name in zip(outlines, names) if name == kind]
        above = sum(y < middle for y in drawn)
        for side, count in (("above", above), ("below", len(drawn) - above)):
            expected = text.count(characters[side])
            if count != expected:
                return f"has {count} {kind}s {side} instead of {expected}"
    return ""


def read_page(page_number):
    """Return the words of a page, with their letters."""
    fonts = {
        n: verify_fonts.open_font(n) for n in render_words.fonts_of_page(page_number)
    }
    words = verify_fonts.set_page(page_number, fonts)
    is_opening = page_number in read_text.OPENING_PAGES
    scale = verify_text.OPENING_SCALE if is_opening else 1
    outlines = [np.array([sample(curve) for _, curve in w.contours]) for w in words]
    names = verify_text.recognise(np.concatenate(outlines), scale=scale)

    top, line_height, _ = verify_text.page_grid(page_number)
    found, positions, start = [], Counter(), 0
    for word, shapes in zip(words, outlines):
        kinds = names[start : start + len(shapes)]
        start += len(shapes)
        if word.kind != "word":
            continue
        positions[word.line] += 1
        parents = verify_text.find_parents(shapes)
        kinds = np.where(parents >= 0, "hole", kinds)
        letters = sorted(
            shapes[kinds == verify_text.LETTER], key=lambda o: -o[:, 0].max()
        )
        pieces = list(shapes[kinds == "letter piece"])
        found.append(
            DrawnWord(
                f"{page_number}:{word.line}:{positions[word.line]}",
                word.text,
                np.array(letters) / scale,
                check_sides(
                    word.text,
                    shapes,
                    kinds,
                    letters + pieces,
                    top + line_height * (word.line - 1 + LINE_MIDDLE),
                ),
                [curve for _, curve in word.contours],
            )
        )
    return found


# --- letters -----------------------------------------------------------------------


class Letters(NamedTuple):
    """Every group of joined letters in the Quran."""

    shapes: np.ndarray  # its letters, as a number
    words: np.ndarray  # index of its word
    points: np.ndarray  # a few points, for the first comparison
    directions: np.ndarray  # of the outline at every point, for the second one
    squares: np.ndarray


def straighten(outlines):
    """Return outlines that go the same way around from their rightmost point."""
    x, y = outlines[..., 0], outlines[..., 1]
    area = (x * np.roll(y, -1, axis=1) - y * np.roll(x, -1, axis=1)).sum(axis=1)
    outlines = np.where((area < 0)[:, None, None], outlines[:, ::-1], outlines)
    first = outlines[..., 0].argmax(axis=1)
    order = (np.arange(POINTS) + first[:, None]) % POINTS
    return np.take_along_axis(outlines, order[..., None], axis=1)


def describe_letters(outlines):
    """Return (points, directions) of outlines, wherever they are on a page."""
    outlines = straighten(outlines)
    points = outlines[:, ::FEW]
    middle = (points.min(axis=1) + points.max(axis=1)) / 2
    points = (points - middle[:, None]).reshape(len(points), -1)
    ahead = np.roll(outlines, -1, axis=1) - np.roll(outlines, 1, axis=1)
    length = np.maximum(np.hypot(ahead[..., 0], ahead[..., 1]), 1e-9)
    return points.astype(np.float32), (ahead / length[..., None]).astype(np.float32)


def put_in_order(words, letters, points, starts):
    """Return the letters of each outline.

    Letters can overlap so much that the order of their edges isn't that of the text.
    What each one looks like is learned from words where the order is certain.
    """
    owners = np.repeat(np.arange(len(words)), np.diff(starts))
    certain = np.zeros(len(letters), bool)
    for word, start, end in zip(words, starts, starts[1:]):
        rights, lefts = word.letters[..., 0].max(axis=1), word.letters[..., 0].min(
            axis=1
        )
        certain[start:end] = (np.diff(rights) < -IN_ORDER).all() and (
            np.diff(lefts) < -IN_ORDER
        ).all()
    examples = defaultdict(list)
    for i in np.where(certain)[0]:
        examples[letters[i]].append(i)
    examples = {name: np.array(chosen) for name, chosen in examples.items()}

    def distance(i, name):
        others = examples.get(name, np.array([], int))
        others = others[owners[others] != owners[i]]
        if not len(others):
            return UNKNOWN
        squares = ((points[others] - points[i]) ** 2).sum(axis=1).min()
        return float(np.sqrt(squares / (POINTS / FEW)))

    letters = letters.copy()
    for start, end in zip(starts, starts[1:]):
        size = end - start
        if certain[start] or size < 2:
            continue
        names = letters[start:end]
        cost = np.array([[distance(i, n) for n in names] for i in range(start, end)])
        if size <= 6:
            orders = itertools.permutations(range(size))
        else:
            orders = [list(range(size)) for _ in range(size)]
            for k in range(size - 1):
                orders[k + 1][k], orders[k + 1][k + 1] = k + 1, k
        rows = np.arange(size)
        best = list(min(orders, key=lambda order: cost[rows, list(order)].sum()))
        if cost[rows, best].sum() < np.trace(cost) - 0.5:
            letters[start:end] = names[best]
    return letters


def stretched_distance(first, others):
    """Compare the directions of an outline with those of others.

    One can go on while the other waits, which costs little where the outline is flat.
    """
    size = len(first)
    cost = 1 - np.einsum("id,kjd->kij", first, others)
    wait_first = UPRIGHT_COST * np.abs(first[:, 1]) + FLAT_COST
    wait_others = UPRIGHT_COST * np.abs(others[..., 1]) + FLAT_COST
    total = np.full((len(others), size + 1, size + 1), 1e9)
    total[:, 0, 0] = 0
    for diagonal in range(2, 2 * size + 1):
        i = np.arange(max(1, diagonal - size), min(size, diagonal - 1) + 1)
        i = i[np.abs(2 * i - diagonal) < size * STRETCH]
        j = diagonal - i
        here = cost[:, i - 1, j - 1]
        total[:, i, j] = np.minimum(
            total[:, i - 1, j - 1] + here,
            np.minimum(
                total[:, i - 1, j] + here / 2 + wait_first[i - 1],
                total[:, i, j - 1] + here / 2 + wait_others[:, j - 1],
            ),
        )
    return total[:, size, size]


LETTERS = None  # in each process


def share_letters(letters):
    global LETTERS
    LETTERS = letters


def is_read(i):
    """Return whether the letters that look most like these are the same."""
    letters = LETTERS
    away = letters.squares[i] + letters.squares - 2 * letters.points @ letters.points[i]
    away[letters.words == letters.words[i]] = np.inf
    if letters.shapes[away.argmin()] == letters.shapes[i]:
        return True
    same = np.where(letters.shapes == letters.shapes[i])[0]
    same = same[letters.words[same] != letters.words[i]]
    if not len(same):
        return False
    same = same[np.argsort(away[same])[:EXAMPLES]]
    near = np.argpartition(away, LOOKALIKES)[:LOOKALIKES]
    others = np.union1d(near, same)
    distances = stretched_distance(letters.directions[i], letters.directions[others])
    is_same = letters.shapes[others] == letters.shapes[i]
    return bool(distances[is_same].min() < distances[~is_same].min(initial=np.inf))


def gather(words):
    """Return the letters of all words that have as many outlines as their text."""
    names = [[shape_of(g) for g in verify_text.joined_letters(w.text)] for w in words]
    complete = [i for i, w in enumerate(words) if len(w.letters) == len(names[i])]
    points, directions = describe_letters(
        np.concatenate([words[i].letters for i in complete])
    )
    starts = np.concatenate([[0], np.cumsum([len(names[i]) for i in complete])])
    letters = np.array([name for i in complete for name in names[i]], object)
    letters = put_in_order([words[i] for i in complete], letters, points, starts)
    _, shapes = np.unique(letters.astype(str), return_inverse=True)
    return Letters(
        shapes,
        np.repeat(complete, np.diff(starts)),
        points,
        directions,
        (points**2).sum(axis=1),
    )


def find_unread(words):
    """Return ({key: text} of words that can't be read, groups read, all groups)."""
    letters = gather(words)
    with Pool(initializer=share_letters, initargs=(letters,)) as pool:
        read = np.array(pool.map(is_read, range(len(letters.shapes)), 200))
    unread = set(letters.words[~read].tolist())
    unread |= set(range(len(words))) - set(letters.words.tolist())
    # letters without any outline, such as a word that is only ء, are in no group
    unread -= {i for i in unread if not verify_text.joined_letters(words[i].text)}
    return (
        {words[i].key: words[i].text for i in sorted(unread)},
        int(read.sum()),
        len(read),
    )


# --- for a person to read ----------------------------------------------------------


def write_review(words, unread):
    """Draw every word that can't be read next to its text."""
    cards = []
    for word in words:
        if word.key not in unread:
            continue
        points = np.vstack(word.contours)
        low, (width, height) = points.min(axis=0) - 2, np.ptp(points, axis=0) + 4
        path = "".join(
            "M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in curve - low) + "z"
            for curve in word.contours
        )
        page, line, position = word.key.split(":")
        cards.append(
            f'<li><svg viewBox="0 0 {width:.2f} {height:.2f}" width="{width * 3:.0f}">'
            f'<path d="{path}"/></svg><p lang="ar" dir="rtl">{escape(word.text)}</p>'
            f"<small>page {page}, line {line}, word {position}</small></li>"
        )
    REVIEW_FILE.write_text(
        '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Words to read'
        "</title><style>body{font:14px sans-serif;margin:2em}ul{display:flex;gap:1em;"
        "flex-wrap:wrap;list-style:none;padding:0}li{border:1px solid #ccc;padding:1em;"
        "text-align:center}p{font-size:28px;margin:.3em}small{color:#555}</style>"
        f"<h1>{len(cards):,} words to read</h1><p>These have letters that couldn't be "
        "read by comparing them with others. The drawing is above, and its text is below."
        f"</p><ul>{''.join(cards)}</ul></html>",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--update",
        action="store_true",
        help="save the words that can't be read, only after reading them yourself",
    )
    args = parser.parse_args()
    with Pool() as pool:
        pages = pool.map(read_page, range(1, verify_text.PAGE_COUNT + 1), 2)
    words = [word for page in pages for word in page]
    unread, read, total = find_unread(words)
    write_review(words, unread)
    if args.update:
        content = json.dumps(unread, ensure_ascii=False, indent=1)
        UNREAD_FILE.write_text(content + "\n", encoding="utf-8")

    known = json.loads(UNREAD_FILE.read_text(encoding="utf-8"))
    problems = [
        f"{word.key}: {word.text} {word.problem}" for word in words if word.problem
    ]
    for key in sorted(set(unread) | set(known)):
        if unread.get(key) != known.get(key):
            what = "can't be read" if key in unread else "is listed but can be read"
            problems.append(f"{key}: {unread.get(key) or known[key]} {what}")
    for problem in problems:
        print(problem)
    if problems:
        raise SystemExit(1)
    print(
        f"Read {read:,} of {total:,} groups of letters, and all have the letters in the "
        f"text. {len(words) - len(unread):,} of {len(words):,} words were read completely, "
        f"and the other {len(unread):,} are in output/{REVIEW_FILE.name}. The dots, fathas "
        "and kasras of all words are on the side they should be"
    )


if __name__ == "__main__":
    main()
