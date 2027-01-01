"""Put the website together in _site/, with the finished files that it shows.

The pages of the site are in website/, and the files are linked instead of copied. To see it:

    python scripts/build_site.py
    python -m http.server --directory _site

It stops if the finished files aren't exactly the ones that passed every check.
"""

import argparse
import json
import shutil
import zipfile

import read_ai
import read_text
import verify
from paths import CHECKS_DIR, ROOT_DIR, WEBSITE_DIR

SITE_DIR = ROOT_DIR / "_site"
PUBLISHED = ("output/", "fonts/woff2/")


def list_files():
    """Return the names of the files that the site shows, apart from its own pages."""
    names = [n for n in verify.expected_outputs() if n.startswith(PUBLISHED)]
    # verify_looks.py checks these
    file = CHECKS_DIR / "look_check" / "readings.json"
    readings = json.loads(file.read_text(encoding="utf-8"))
    names += [f"look_check/pairs/{name}.svg" for name in readings["pairs"]]
    names += [f"look_check/titles/{int(n):03}.svg" for n in readings["titles"]]
    return names


def build_site(check=True):
    if check:
        verify.check_outputs()
    shutil.rmtree(SITE_DIR, ignore_errors=True)  # removes links, not what they lead to
    SITE_DIR.mkdir()
    for file in WEBSITE_DIR.iterdir():
        (SITE_DIR / file.name).symlink_to(file)
    # one by one, so that nothing else in these folders is published
    for name in list_files():
        folder = CHECKS_DIR if name.startswith("look_check/") else ROOT_DIR
        file = folder / name
        if not file.is_file():
            raise SystemExit(f"{name} is missing")
        (SITE_DIR / name).parent.mkdir(parents=True, exist_ok=True)
        (SITE_DIR / name).symlink_to(file)
    read_ai.check_file(read_text.TEXT_FILE, read_text.TEXT_CHECKSUM)
    with zipfile.ZipFile(read_text.TEXT_FILE) as archive:
        # other fonts don't have all of the marks of the text
        (SITE_DIR / "text.ttf").write_bytes(archive.read(read_text.FONT_NAME))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--without-check",
        action="store_true",
        help="also show files that weren't verified, to look at a change",
    )
    build_site(check=not parser.parse_args().without_check)
    print(f"Wrote {SITE_DIR.name}/")
