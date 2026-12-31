"""Put the website together in _site/, with the finished files that it shows.

The pages of the site are in docs/, and the files are linked instead of copied. To see it:

    python build_site.py
    python -m http.server --directory _site
"""

import shutil
import zipfile
from pathlib import Path

import read_ai
import read_text

ROOT_DIR = Path(__file__).resolve().parent
SITE_DIR = ROOT_DIR / "_site"
PAGES_DIR = ROOT_DIR / "docs"
FILES = ["output", "fonts/woff2", "look_check"]


def build_site():
    shutil.rmtree(SITE_DIR, ignore_errors=True)  # removes links, not what they lead to
    SITE_DIR.mkdir()
    for file in PAGES_DIR.iterdir():
        (SITE_DIR / file.name).symlink_to(file)
    for name in FILES:
        file = ROOT_DIR / name
        if not file.exists():
            raise SystemExit(f"{name} is missing")
        (SITE_DIR / name).parent.mkdir(exist_ok=True)
        (SITE_DIR / name).symlink_to(file)
    read_ai.check_file(read_text.TEXT_FILE, read_text.TEXT_CHECKSUM)
    with zipfile.ZipFile(read_text.TEXT_FILE) as archive:
        # other fonts don't have all of the marks of the text
        (SITE_DIR / "text.ttf").write_bytes(archive.read(read_text.FONT_NAME))


if __name__ == "__main__":
    build_site()
    print(f"Wrote {SITE_DIR.name}/")
