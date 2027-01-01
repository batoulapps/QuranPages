import html
import json
import re
import sqlite3
import subprocess
import sys
from xml.etree import ElementTree

import build_site
import pytest
import verify_looks
import verify_text

WEBSITE_DIR = build_site.WEBSITE_DIR
PAGES = sorted(WEBSITE_DIR.glob("*.html"))


@pytest.mark.parametrize("file", PAGES, ids=lambda file: file.name)
def test_links_lead_somewhere(file):
    content = file.read_text(encoding="utf-8")
    ids = set(re.findall(r'\bid="([^"]+)"', content))
    names = {path.name for path in WEBSITE_DIR.iterdir()}
    for link in set(re.findall(r'\b(?:href|src|data-file)="([^"]+)"', content)):
        # what comes after the # of a link to the viewer is a page of the Quran
        link = re.sub(r"^viewer\.html#.*", "viewer.html", link)
        if link.startswith(("https://", "./")):
            continue
        if link.startswith("examples/"):
            assert (WEBSITE_DIR / link).is_file(), link
            continue
        if link.startswith(("output/", "look_check/")):
            path, _, part = link.partition("#")
            is_check = link.startswith("look_check/")
            folder = build_site.CHECKS_DIR if is_check else build_site.ROOT_DIR
            file_there = folder / path
            assert file_there.is_file(), link
            assert not part or f'id="{part}"' in file_there.read_text("utf-8"), link
            continue
        name, _, part = link.partition("#")
        assert not name or name in names, link
        if part:
            other = content if not name else (WEBSITE_DIR / name).read_text("utf-8")
            assert part in ids or f'id="{part}"' in other, link


def test_first_picture_has_the_ornaments_of_its_page():
    content = (WEBSITE_DIR / "index.html").read_text(encoding="utf-8")
    used = re.findall(
        r'<use href="output/ornaments/ayah.svg#ornament" x="(.+?)" y="(.+?)" '
        r'width="(.+?)" height="(.+?)"/>',
        content,
    )
    [page] = re.findall(r'<image href="output/(\d{3})/page\.svg"', content)
    file = build_site.ROOT_DIR / "output" / page / "page.json"
    content = json.loads(file.read_text(encoding="utf-8"))
    size = content["ornament_width"], content["ornament_height"]
    ayahs = [ayah for line in content["lines"] for ayah in line.get("ayahs", [])]
    markers = [ayah["marker"] for ayah in ayahs if "marker" in ayah]
    expected = [
        tuple(map(str, (m["ornament_x"], m["ornament_y"], *size))) for m in markers
    ]
    assert sorted(used) == sorted(expected)
    picture = (WEBSITE_DIR / "index.html").read_text(encoding="utf-8")
    frames = re.findall(r'svg#frame" x="(.+?)" y="(.+?)" width="331.89"', picture)
    titles = [line for line in content["lines"] if line["type"] == "title"]
    assert frames == [(str(x["frame_x"]), str(x["frame_y"])) for x in titles]


def test_every_page_has_the_same_menu():
    menus = {
        re.search(r'<header class="site">.*?</header>', file.read_text("utf-8"), re.S)
        .group()
        .replace(' aria-current="page"', "")
        for file in PAGES
    }
    assert len(PAGES) == 5 and len(menus) == 1


def read_samples(language):
    content = (WEBSITE_DIR / "documentation.html").read_text(encoding="utf-8")
    pattern = r"<p><span>([^,<]+).*?</span><button.*?<pre><code[^>]*>(.*?)</code></pre>"
    samples = re.findall(pattern, content, re.S)
    return [html.unescape(code) for name, code in samples if name == language]


def is_part(sample, whole):
    """Return whether everything in a sample is also in the file it is from."""
    if isinstance(sample, dict):
        return sample.keys() == whole.keys() and all(
            is_part(sample[key], whole[key]) for key in sample
        )
    if isinstance(sample, list):
        return all(any(is_part(item, other) for other in whole) for item in sample)
    return sample == whole


def test_documentation_has_all_fields():
    content = (WEBSITE_DIR / "documentation.html").read_text(encoding="utf-8")
    output = build_site.ROOT_DIR / "output"
    page = json.loads((output / "050" / "page.json").read_text(encoding="utf-8"))
    [sample] = read_samples("JSON")
    assert is_part(json.loads(sample), page)

    def fields_after(heading):
        table = content[content.index(heading) :].partition("</table>")[0]
        rows = re.findall(r'<th scope="row">(.*?)</th>', table)
        return set(re.findall(r"<code>(\w+)</code>", " ".join(rows)))

    ayah = page["lines"][2]["ayahs"][0]
    heading_line, text_line = page["lines"][0], page["lines"][2]
    assert fields_after("<h3>Page</h3>") == page.keys()
    assert fields_after("<h3>Line</h3>") == heading_line.keys() | text_line.keys()
    assert fields_after("<h3>Ayah</h3>") == ayah.keys()
    assert fields_after("<h3>Word</h3>") == ayah["words"][0].keys()
    assert fields_after("<h3>Marker</h3>") == ayah["marker"].keys()
    surahs = json.loads((output / "surah.json").read_text(encoding="utf-8"))
    assert fields_after("<h2>Surah file</h2>") == surahs[0].keys()


def test_documentation_has_the_database():
    content = (WEBSITE_DIR / "documentation.html").read_text(encoding="utf-8")
    shown = {}
    for name, table in re.findall(
        r'<h3 id="table-(\w+)">(.*?)</table>', content, flags=re.DOTALL
    ):
        rows = re.findall(
            r'<th scope="row">(.*?)</th><td>(\w+)</td><td>.+?</td>', table
        )
        shown[name] = [
            (column, kind.upper())
            for columns, kind in rows
            for column in re.findall(r"<code>(\w+)</code>", columns)
        ]
    file = build_site.ROOT_DIR / "output" / "quran.db"
    database = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)
    names = database.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    assert shown == {
        name: [row[1:3] for row in database.execute(f"PRAGMA table_info({name})")]
        for name, in names.fetchall()
    }
    queries = read_samples("SQL")
    assert len(queries) == 6
    results = [database.execute(query).fetchall() for query in queries]
    database.close()
    assert results[0] == [(3, 2, 3, "إِلَٰهَ")]
    assert {row[0] for row in results[1]} == {42} and len(results[1]) == 6
    page = json.loads((file.parent / "050" / "page.json").read_text(encoding="utf-8"))
    codes = []
    heading_codes = [line["code"] for line in page["lines"] if "code" in line]
    for line in page["lines"]:
        for ayah in line.get("ayahs", []):
            codes += [word["code"] for word in ayah["words"]]
            codes += [ayah["marker"]["code"]] if "marker" in ayah else []
    assert [code for _, code, _ in results[2]] == codes
    assert [code for _, _, code in results[3]] == heading_codes
    assert {(2, 255, 42), (3, 2, 50)} <= {row[:3] for row in results[4]}
    assert results[5] == [(78, 1, 582)]


def test_every_position_is_in_one_word():
    query = read_samples("SQL")[0]
    for number, name in (("250", ":x"), ("90", ":y"), ("50", ":page")):
        query = query.replace(number, name)
    file = build_site.ROOT_DIR / "output" / "quran.db"
    database = sqlite3.connect(f"{file.as_uri()}?mode=ro", uri=True)

    def find(page, x, y):
        return database.execute(query, {"page": page, "x": x, "y": y}).fetchall()

    rows = database.execute(
        "SELECT page, x, y, round(x + width, 2), round(y + height, 2), "
        "surah, ayah, position, text FROM word WHERE page IN (1, 2, 50, 604)"
    ).fetchall()
    boxes = {row[:3] for row in rows}
    assert len(rows) > 200
    for page, left, top, right, bottom, *word in rows:
        # the corner where it touches the boxes to the left and above
        assert find(page, left, top) == [tuple(word)]
        assert find(page, left, bottom - 0.01) == [tuple(word)]
        assert find(page, right - 0.01, top) == [tuple(word)]
        # the other edges belong to the next box, if there is one
        assert len(find(page, right, top)) == ((page, right, top) in boxes)
        assert tuple(word) not in find(page, left, bottom)
    assert find(50, 242.38, 90) == [(3, 2, 3, "إِلَٰهَ")]
    database.close()


def test_python_example_saves_an_ayah(tmp_path):
    (tmp_path / "output").symlink_to(build_site.ROOT_DIR / "output")
    script = WEBSITE_DIR / "examples" / "ayah.py"
    subprocess.run([sys.executable, script, "2", "255"], cwd=tmp_path, check=True)
    root = ElementTree.parse(tmp_path / "2-255.svg").getroot()
    assert len(root.findall(".//{http://www.w3.org/2000/svg}rect")) == 6


def test_numbers_are_those_of_the_last_verification():
    report = (build_site.ROOT_DIR / "docs" / "verifying.md").read_text(encoding="utf-8")
    content = (WEBSITE_DIR / "verification.html").read_text(encoding="utf-8")
    body = content[content.index("<main>") :]
    numbers = re.findall(r"\b\d+[,.]\d+\b", re.sub(r"<[^>]+>", " ", body))
    assert len(numbers) > 5
    assert [number for number in numbers if number not in report] == []


def test_demo_shows_what_the_checks_find():
    # run build_demo.py if this fails
    demo = json.loads((WEBSITE_DIR / "demo.json").read_text(encoding="utf-8"))
    original = demo["original"]
    assert sum(original["lines"]) == original["keptCount"]
    found = {}
    for shape in demo["text"]["shapes"]:
        found[shape["kind"]] = found.get(shape["kind"], 0) + shape["count"]
    assert found == demo["text"]["expected"]
    words = {shape["word"] for shape in demo["text"]["shapes"]}
    assert words == set(range(len(demo["text"]["words"])))
    assert demo["outlines"]["away"] < 0.02


def test_review_page_shows_everything_that_was_read():
    # run build_review.py if this fails
    content = (WEBSITE_DIR / "review.html").read_text(encoding="utf-8")
    pictures = re.findall(
        r'<img src="([^"]+)".*?<figcaption>(.*?)</figcaption>', content
    )
    assert len(pictures) == len(set(pictures))
    captions = {
        name: re.findall(r"<bdi[^>]*>([^<]+)</bdi>", caption)
        for name, caption in pictures
    }
    readings = json.loads(verify_looks.READINGS_FILE.read_text(encoding="utf-8"))
    for name, reading in readings["pairs"].items():
        words = captions.pop(f"look_check/pairs/{name}.svg")
        read = [reading["kasra"][0], reading["fatha"][0]]
        assert [verify_looks.plain(word) for word in words] == read
    for number, title in readings["titles"].items():
        assert captions.pop(f"look_check/titles/{int(number):03}.svg") == [title]
    lines = json.loads(verify_text.EXCEPTIONS_FILE.read_text("utf-8"))["lines"]
    places = [key.split(":") for key in lines]
    assert set(captions) == {f"output/{int(p):03}/{n}.svg" for p, n in places}


def test_site_has_the_finished_files(tmp_path, monkeypatch):
    checked = []
    monkeypatch.setattr(build_site.verify, "check_outputs", lambda: checked.append(1))
    monkeypatch.setattr(build_site, "SITE_DIR", tmp_path / "_site")
    build_site.build_site()
    assert checked
    for name in (
        "index.html",
        "examples/fonts.html",
        "demo.json",
        "output/604/15.svg",
        "look_check/titles/114.svg",
        "text.ttf",
    ):
        assert (tmp_path / "_site" / name).is_file()
    build_site.build_site()  # again, over the last one
    assert (build_site.ROOT_DIR / "output" / "604" / "15.svg").is_file()
    # and nothing else from these folders
    shown = {
        file.relative_to(tmp_path / "_site").as_posix()
        for folder in ("output", "fonts", "look_check")
        for file in (tmp_path / "_site" / folder).rglob("*")
        if not file.is_dir()
    }
    assert shown == set(build_site.list_files())


def test_site_is_not_made_from_other_files(tmp_path, monkeypatch):
    def stop():
        raise SystemExit("other files")

    monkeypatch.setattr(build_site.verify, "check_outputs", stop)
    monkeypatch.setattr(build_site, "SITE_DIR", tmp_path / "_site")
    with pytest.raises(SystemExit, match="other files"):
        build_site.build_site()
    assert not (tmp_path / "_site").exists()


def test_site_is_only_published_after_the_tests():
    folder = build_site.ROOT_DIR / ".github" / "workflows"
    website = (folder / "pages.yml").read_text(encoding="utf-8")
    tests = (folder / "python-package.yml").read_text(encoding="utf-8")
    assert "uses: ./.github/workflows/python-package.yml" in website
    assert "\n    needs: test\n" in website
    assert "\n  workflow_call:\n" in tests
    assert "continue-on-error" not in website + tests


SITE_URL = "https://batoulapps.github.io/QuranPages/"
# these are only there after running a script
MADE = {"output/003/debug.svg", "output/letters.html"}
GUIDES = [build_site.ROOT_DIR / "README.md", *build_site.ROOT_DIR.glob("docs/*.md")]


@pytest.mark.parametrize("file", GUIDES, ids=lambda file: file.name)
def test_links_in_the_guides(file):
    content = file.read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)\s]+)\)", content)
    links += re.findall(r'(?:href|src)="([^"]+)"', content)
    for link in links:
        path, _, anchor = link.partition("#")
        if path.startswith(SITE_URL):
            page = WEBSITE_DIR / (path[len(SITE_URL) :] or "index.html")
            assert page.is_file(), link
            if anchor and page.name != "viewer.html":
                assert f'id="{anchor}"' in page.read_text(encoding="utf-8"), link
        elif "://" not in path:
            assert (file.parent / path).exists(), link
    # the files and folders that are named, apart from those of the original fonts
    for name in re.findall(r"`((?:output|fonts|scripts|website)/[^`*]*)`", content):
        assert (build_site.ROOT_DIR / name).exists() or name in MADE, name
