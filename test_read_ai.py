import zipfile

import build_fonts
import build_pages
import pytest
import read_ai

PAGE = """%PDF-1.5
1 0 obj
<</Contents 2 0 R/Resources<</ExtGState<</GS0 4 0 R>>/Properties<</MC0 3 0 R>>/XObject<</Fm0 5 0 R>>>>/Type/Page>>
endobj
2 0 obj
<</Length {length}>>stream
{commands}
endstream
endobj
3 0 obj
<</Name({layer})/Type/OCG>>
endobj
4 0 obj
<</BM{blending}/CA 1.0/SMask/None/Type/ExtGState/ca 1.0>>
endobj
5 0 obj
<</BBox[0 9 9 0]/Length 27/Matrix[1.0 0.0 0.0 1.0 0.0 0.0]/Subtype/Form>>stream
0 g
1 1 m
2 1 l
2 2 l
h
f

endstream
endobj
"""
SQUARE = "0 0 0 1 k\n1 0 0 1 10.5 20 cm\n0 0 m\n3 0 l\n3 3 l\nf*"


def make_page(commands=SQUARE, layer="Quran Text", blending="/Normal"):
    commands = f"/OC /MC0 BDC\n{commands}\nEMC"
    return PAGE.format(
        commands=commands, length=len(commands), layer=layer, blending=blending
    ).encode()


def test_shapes_have_their_layer_color_and_place():
    [shape] = read_ai.read_shapes(make_page())

    assert shape == ("text", read_ai.BLACK, "evenodd", "10.5", "20", "M0,0L3,0L3,3")


def test_groups_are_drawn_and_curves_are_written_in_full():
    commands = "/Fm0 Do\n1 scn\n0 0 m\n1 2 3 4 v\n5 6 7 8 y\nf*"
    group, curves = read_ai.read_shapes(make_page(commands, "Aya No."))

    assert group == ("numbers", read_ai.BLACK, "nonzero", "0", "0", "M1,1L2,1L2,2Z")
    assert curves.fill == read_ai.GREEN
    assert curves.d == "M0,0C0 0 1 2 3 4C5 6 7 8 7 8"


@pytest.mark.parametrize(
    "changes, message",
    [
        ({"commands": SQUARE.replace("f*", "S")}, "unexpected S"),
        ({"commands": SQUARE.replace("1 0 0 1", "2 0 0 2")}, "unexpected cm"),
        ({"commands": SQUARE.replace("f*", "")}, "isn't complete"),
        ({"commands": SQUARE.replace("0 0 0 1 k", "")}, "without a layer or color"),
        ({"layer": "Notes"}, "unknown layer Notes"),
        ({"commands": f"/GS0 gs\n{SQUARE}", "blending": "/Multiply"}, "unexpected BM"),
    ],
)
def test_anything_unknown_is_an_error(changes, message):
    with pytest.raises(ValueError, match=message):
        read_ai.read_shapes(make_page(**changes))


def test_unknown_color_is_an_error():
    with pytest.raises(KeyError):
        read_ai.read_shapes(make_page(SQUARE.replace("0 0 0 1 k", "0 1 0 1 k")))


def test_only_the_published_file_is_used(tmp_path):
    with pytest.raises(SystemExit, match="is missing, run get_sources.py"):
        read_ai.check_file(tmp_path / "pages.zip")
    (tmp_path / "pages.zip").write_bytes(b"something else")
    with pytest.raises(SystemExit, match="isn't the file that the Complex published"):
        read_ai.check_file(tmp_path / "pages.zip")


@pytest.fixture
def other_file(tmp_path, monkeypatch):
    """A zip that has all of the pages, but isn't the one that was published."""
    file = tmp_path / "pages.zip"
    with zipfile.ZipFile(file, "w") as archive:
        for number in range(1, read_ai.PAGE_COUNT + 1):
            archive.writestr(f"pages/{number:03}.ai", make_page())
    monkeypatch.setattr(read_ai, "AI_FILE", file)
    read_ai.page_names.cache_clear()
    yield file
    read_ai.page_names.cache_clear()


def test_no_page_is_read_from_another_file(other_file, monkeypatch):
    for read in (read_ai.read_file, read_ai.read_page):
        with pytest.raises(ValueError, match="isn't the file that the Complex"):
            read(1)
    # only because of its fingerprint
    monkeypatch.setattr(read_ai, "AI_CHECKSUM", read_ai.file_checksum(other_file))
    assert len(read_ai.read_page(1)) == 1


@pytest.mark.parametrize(
    "build", [build_fonts.build_fonts, build_pages.build_pages], ids=["fonts", "pages"]
)
def test_nothing_is_made_from_another_file(build, monkeypatch):
    def stop():
        raise SystemExit("another file")

    def fail(*args, **kwargs):
        raise AssertionError("it went on")

    monkeypatch.setattr(read_ai, "check_file", stop)
    for module in (build_fonts, build_pages):
        monkeypatch.setattr(module, "Pool", fail)
    monkeypatch.setattr("pathlib.Path.mkdir", fail)
    monkeypatch.setattr("pathlib.Path.write_text", fail)
    with pytest.raises(SystemExit, match="another file"):
        build()


def test_numbers_are_added_exactly():
    assert read_ai.add("0.1", "0.2") == "0.3"
    assert read_ai.add("197.2852", "-197.2852") == "0"
