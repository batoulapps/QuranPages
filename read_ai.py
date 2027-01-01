"""Read the pages from the Illustrator files of the King Fahd Complex.

The files are read straight from the zip that the Complex publishes, and only when it has
the fingerprint that they publish with it. An Illustrator file is a PDF, so this reads the
drawing commands of the PDF. There are only a few different ones, and anything else is an
error, so that nothing is skipped quietly.
"""

import hashlib
import re
import zipfile
import zlib
from functools import cache
from pathlib import Path
from typing import NamedTuple

ROOT_DIR = Path(__file__).resolve().parent
AI_FILE = ROOT_DIR / "sources" / "1441-mushaf-hafs-ai.zip"
AI_URL = "https://qurancomplex.gov.sa/files/downloads/1441-mushaf-hafs-ai.zip"
# as published on https://qurancomplex.gov.sa/mushaf-printing
AI_CHECKSUM = "c2fa8d93a7c4f689b58eb32756e1ae56cd1b7ce4826f63e09723be8b092224fb"
PAGE_COUNT = 604

BLACK, WHITE, GREEN = "#231f20", "#ffffff", "#bfe8c1"
# how the files set each color: black and white directly, and green as a spot color
COLORS = {
    ("k", ("0", "0", "0", "1")): BLACK,
    ("g", ("0",)): BLACK,
    ("k", ("0", "0", "0", "0")): WHITE,
    ("scn", ("1",)): GREEN,
    ("scn", ("0",)): WHITE,
}
# the names of the layers, which are spelled a little differently in some files
ORNAMENTS, HEADER, NUMBERS, TEXT = "ornaments", "header", "numbers", "text"

TOKEN = re.compile(rb"/[^\s/\[\]<>()]+|[^\s/]+")
NUMBER = re.compile(rb"[-+]?(\d+\.?\d*|\.\d+)")
OPAQUE = (b"/Normal", b"/Darken", b"/None", b"1", b"1.0")
IDENTITY = ("1", "0", "0", "1", "0", "0")


class Shape(NamedTuple):
    layer: str
    fill: str
    rule: str  # evenodd or nonzero
    x: str  # where the path starts from, as written in the file
    y: str
    d: str  # the path, as in an SVG


def file_checksum(filepath):
    """Return the fingerprint of a file, without reading all of it at once."""
    digest = hashlib.sha256()
    with filepath.open("rb") as file:
        while part := file.read(1 << 20):
            digest.update(part)
    return digest.hexdigest()


def find_problem(filepath, checksum):
    """Return what is wrong with a zip, or None if it is the one that was published."""
    if not filepath.is_file():
        return f"{filepath} is missing, run get_sources.py to download it"
    if file_checksum(filepath) != checksum:
        return f"{filepath} isn't the file that the Complex published"
    return None


def check_file(filepath=AI_FILE, checksum=AI_CHECKSUM):
    """Stop if a zip isn't there, or isn't the one that the Complex published."""
    problem = find_problem(filepath, checksum)
    if problem:
        raise SystemExit(problem)


@cache
def page_names():
    """Return {page number: name in the zip}, once it is clear that it is the right one.

    Every page is read with this, so that no script or test can use another file.
    """
    problem = find_problem(AI_FILE, AI_CHECKSUM)
    if problem:
        # a pool would wait forever for a process that stops with SystemExit
        raise ValueError(problem)
    with zipfile.ZipFile(AI_FILE) as archive:
        names = [name for name in archive.namelist() if not name.endswith("/")]
    pages = {int(name.split("/")[1][:3]): name for name in names}
    if sorted(pages) != list(range(1, PAGE_COUNT + 1)) or len(names) != PAGE_COUNT:
        raise ValueError(f"{AI_FILE.name} doesn't have exactly {PAGE_COUNT} pages")
    return pages


def read_file(page_number):
    name = page_names()[page_number]
    with zipfile.ZipFile(AI_FILE) as archive:
        return archive.read(name)


# --- the parts of a PDF ------------------------------------------------------------


class Pdf:
    """The numbered objects of a PDF file."""

    def __init__(self, content):
        self.content = content
        self.objects = {}
        for match in re.finditer(rb"(?:^|[\r\n])(\d+) 0 obj\b\s*", content):
            end = content.index(b"endobj", match.end())
            stream = content.find(b"stream", match.end(), end)
            head = content[match.end() : stream if stream >= 0 else end]
            self.objects[int(match[1])] = head, stream

    def head(self, number):
        """Return the description of an object, without its stream."""
        return self.objects[number][0]

    def stream(self, number):
        """Return the unpacked stream of an object."""
        head, start = self.objects[number]
        start += len(b"stream")
        start += 2 if self.content[start : start + 2] == b"\r\n" else 1
        length, is_elsewhere = re.search(rb"/Length (\d+)( 0 R)?", head).groups()
        if is_elsewhere:
            length = self.head(int(length))
        data = self.content[start : start + int(length)]
        filters = re.findall(rb"/Filter\s*(\[[^\]]*\]|/\w+)", head)
        if filters not in ([], [b"/FlateDecode"]):
            raise ValueError(f"unknown filter {filters}")
        return zlib.decompress(data) if filters else data

    def page(self):
        [page] = [
            number
            for number, (head, stream) in self.objects.items()
            if stream < 0 and re.search(rb"/Type\s*/Page\b", head)
        ]
        return page

    def resources(self, number, kind):
        """Return {name: number of the object} for the resources of an object."""
        found = re.search(rb"/" + kind + rb"\s*<<([^<>]*)>>", self.head(number))
        pairs = re.findall(rb"/(\w+) (\d+) 0 R", found[1]) if found else []
        return {name: int(target) for name, target in pairs}


def layer_name(head):
    """Return which layer it is from its name in the file."""
    name = re.search(rb"/Name\s*\(([^)]*)\)", head)[1].decode("latin-1")
    letters = re.sub("[^a-z]", "", name.lower())
    for start, layer in (
        ("ornament", ORNAMENTS),
        ("header", HEADER),
        ("ayano", NUMBERS),
        ("qurantext", TEXT),
        ("layer", TEXT),  # on pages 10, 11, 545 and 598
    ):
        if letters.startswith(start):
            return layer
    raise ValueError(f"unknown layer {name}")


# --- the drawing -------------------------------------------------------------------


def plain(number):
    """Return a number without zeros that don't matter."""
    number = number.lstrip("+")
    if "." in number:
        number = number.rstrip("0").rstrip(".")
    return "0" if number in ("", "-", "-0") else number


def add(first, second):
    """Add two numbers without rounding them."""
    places = max(len(n.partition(".")[2]) for n in (first, second))
    return plain(f"{float(first) + float(second):.{places}f}")


def read_shapes(content):
    """Return everything that is filled on a page, in the order it is drawn."""
    pdf = Pdf(content)
    page = pdf.page()
    layers = {
        name: layer_name(pdf.head(number))
        for name, number in pdf.resources(page, b"Properties").items()
    }
    shapes = []

    def check_state(number):
        """Everything has to be opaque.

        Darken, which some of the black has, only matters where it is over other colors,
        and it is black there too.
        """
        head = pdf.head(number)
        for key, value in re.findall(
            rb"/(BM|CA|ca|SMask)\s*(/\w+|[\d.]+|\d+ 0 R)", head
        ):
            if value not in OPAQUE:
                raise ValueError(f"unexpected {key.decode()} {value.decode()}")

    def draw(number, stream, layer, color):
        forms = pdf.resources(number, b"XObject")
        states = pdf.resources(number, b"ExtGState")
        origin, saved, path, at, given = ("0", "0"), [], [], None, []
        for token in TOKEN.findall(stream):
            if token[:1] in b"/<[" or NUMBER.fullmatch(token):
                given.append(token.decode())
                continue
            command = token.decode()
            numbers = [plain(n) for n in given if n[0] not in "/<["]
            if command == "q":
                saved.append((origin, color))
            elif command == "Q":
                origin, color = saved.pop()
            elif command == "cm":
                if tuple(numbers[:4]) != IDENTITY[:4]:
                    if not is_tiny(pdf, number):
                        raise ValueError(f"unexpected cm {numbers}")
                else:
                    origin = tuple(map(add, origin, numbers[4:]))
            elif command == "BDC":
                layer = layers[given[1][1:].encode()]
            elif command == "EMC":
                layer = None
            elif command in ("m", "l"):
                at = numbers
                path.append(f"{command.upper()}{','.join(at)}")
            elif command in ("c", "v", "y"):
                if command == "v":
                    numbers = at + numbers
                elif command == "y":
                    numbers = numbers + numbers[2:]
                at = numbers[4:]
                path.append(f"C{' '.join(numbers)}")
            elif command == "h":
                path.append("Z")
            elif command == "re":
                x, y, width, height = numbers
                right, top = add(x, width), add(y, height)
                path.append(f"M{x},{y}L{right},{y}L{right},{top}L{x},{top}Z")
            elif command in ("f", "f*"):
                rule = "evenodd" if command == "f*" else "nonzero"
                shapes.append(Shape(layer, color, rule, *origin, "".join(path)))
                path = []
            elif command == "n":  # the end of a clip path, which verify_pages.py checks
                path = []
            elif command in ("k", "g", "scn"):
                color = COLORS[command, tuple(numbers)]
            elif command == "gs":
                check_state(states[given[-1][1:].encode()])
            elif command == "Do":
                form = forms[given[-1][1:].encode()]
                head = pdf.head(form)
                if b"/Subtype/Image" in head.replace(b" ", b""):
                    if not is_tiny(pdf, number):
                        raise ValueError("unexpected image")
                else:
                    matrix = re.search(rb"/Matrix\s*\[([^\]]*)\]", head)[1].decode()
                    if tuple(map(plain, matrix.split())) != IDENTITY:
                        raise ValueError(f"unexpected matrix {matrix}")
                    if origin != ("0", "0"):
                        raise ValueError("a group is moved")
                    draw(form, pdf.stream(form), layer, color)
            elif command not in ("W", "cs", "TL"):
                raise ValueError(f"unexpected {command}")
            given = []
        if saved or path or given:
            raise ValueError("a drawing isn't complete")

    contents = int(re.search(rb"/Contents (\d+) 0 R", pdf.head(page))[1])
    draw(page, pdf.stream(contents), None, None)
    if any(shape.layer is None or shape.fill is None for shape in shapes):
        raise ValueError("something is drawn without a layer or color")
    return shapes


def is_tiny(pdf, number):
    """Return whether a group is too small to see, which only page 7 has.

    Those are 8 empty images of 0.01 units, at the corner of the page.
    """
    box = re.search(rb"/BBox\s*\[([^\]]*)\]", pdf.head(number))
    if not box:
        return False
    left, top, right, bottom = map(float, box[1].split())
    return abs(right - left) < 0.02 and abs(bottom - top) < 0.02


def read_page(page_number):
    return read_shapes(read_file(page_number))
