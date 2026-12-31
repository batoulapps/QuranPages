"""Get the two downloads of the King Fahd Complex that everything is made from.

They come from the website of the Complex, or if that doesn't work, from the copies in the
releases of this repository. Either way a file is only kept when it has the fingerprint that
the Complex publishes with it. A file that is already there isn't downloaded again.
"""

import shutil
import urllib.request

import read_ai
import read_text

RELEASE_URL = "https://github.com/batoulapps/QuranPages/releases/download/sources-1/"
SOURCES = (
    (read_ai.AI_FILE, read_ai.AI_URL, read_ai.AI_CHECKSUM),
    (read_text.TEXT_FILE, read_text.TEXT_URL, read_text.TEXT_CHECKSUM),
)


def get_file(filepath, urls, checksum):
    """Download a file from the first address that has the right one."""
    filepath.parent.mkdir(exist_ok=True)
    unfinished = filepath.with_name(filepath.name + ".part")
    for url in urls:
        print(f"Downloading {url}", flush=True)
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                with unfinished.open("wb") as file:
                    shutil.copyfileobj(response, file, 1 << 20)
            if read_ai.file_checksum(unfinished) == checksum:
                unfinished.replace(filepath)
                return
            print("This isn't the file that the Complex published")
        except OSError as error:
            print(f"This didn't work: {error}")
        finally:
            if unfinished.exists():
                unfinished.unlink()
    raise SystemExit(f"{filepath.name} couldn't be downloaded")


def get_sources():
    for filepath, url, checksum in SOURCES:
        if not filepath.is_file():
            get_file(filepath, (url, RELEASE_URL + filepath.name), checksum)
        read_ai.check_file(filepath, checksum)
        print(f"{filepath.name} is the file that the Complex published")


if __name__ == "__main__":
    get_sources()
