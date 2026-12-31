"""Make everything again from the two original downloads, and check every step.

Stops at the first check that fails. When all of them pass, the results are written to
verification.md, and the checksum of every file that was checked to output/SHA256SUMS.
"""

import argparse
import hashlib
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import get_sources

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "output"
CHECKSUMS_FILE = OUTPUT_DIR / "SHA256SUMS"
REPORT_FILE = ROOT_DIR / "verification.md"
RESULTS_START = "<!-- results: written by verify.py -->"
RESULTS_END = "<!-- end of results -->"

BROWSER_CHECK = "verify_browser.py"
# what each check ties together, in the order of the chain
CHECKS = {
    "verify_pages.py": "Illustrator files → finished pages",
    "verify_lines.py": "finished pages → lines",
    "verify_text.py": "lines ↔ the text",
    "verify_looks.py": "marks and titles ↔ what was reviewed by hand",
    "verify_fonts.py": "finished pages → fonts",
    "verify_ornaments.py": "Illustrator files → ornaments and frames, in the fonts and as SVGs",
    "verify_letters.py": "letters in the fonts ↔ the text",
    "verify_outputs.py": "pages, fonts and words → web pages, page files and database",
    BROWSER_CHECK: "web pages, pages and lines, as Chrome shows them",
}


def checksum(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def list_outputs():
    """Return {name: checksum} of everything that is made and checked."""
    pages = [f"{n:03}" for n in range(1, 605)]
    files = [OUTPUT_DIR / name for name in ("quran.db", "surah.json")]
    for page in pages:
        files += [OUTPUT_DIR / page / f"page.{x}" for x in ("html", "json", "svg")]
        count = 7 if page in ("001", "002") else 15
        files += [OUTPUT_DIR / page / f"{n}.svg" for n in range(1, count + 1)]
    files += (OUTPUT_DIR / "ornaments").glob("*.svg")
    files += (ROOT_DIR / "fonts").glob("*/QuranPages-*")
    files.append(ROOT_DIR / "data" / "words.json")
    return {f.relative_to(ROOT_DIR).as_posix(): checksum(f) for f in sorted(files)}


def run(script):
    """Run a script, and return the last line it prints."""
    print(f"\n{script}", flush=True)
    start = time.time()
    result = subprocess.run(
        [sys.executable, script], cwd=ROOT_DIR, stdout=subprocess.PIPE, encoding="utf-8"
    )
    lines = result.stdout.strip().splitlines()
    print("\n".join(lines[-50:] if result.returncode else lines[-1:]))
    print(f"({time.time() - start:.0f} seconds)", flush=True)
    if result.returncode:
        raise SystemExit(f"{script} failed, so nothing after it was checked")
    return lines[-1]


def write_report(results, outputs):
    """Put the results in their place in verification.md."""
    before, after = split_report()
    rows = [
        f"| `{script}` | {CHECKS[script]} | {results.get(script, '**Not run**')} |"
        for script in CHECKS
    ]
    passed = "All checks" if set(results) == set(CHECKS) else "The checks that were run"
    text = [
        f"{passed} passed on {datetime.now(timezone.utc):%Y-%m-%d}. "
        f"{outputs:,} files were made from the two downloads of the King Fahd Complex "
        "and checked.",
        "",
        "| Check | What it compares | Result |",
        "| --- | --- | --- |",
        *rows,
    ]
    REPORT_FILE.write_text("\n".join([before, *text, after]), encoding="utf-8")


def split_report():
    """Return what is before and after the results in verification.md."""
    text = REPORT_FILE.read_text(encoding="utf-8")
    if text.count(RESULTS_START) != 1 or text.count(RESULTS_END) != 1:
        raise SystemExit(f"{REPORT_FILE.name} has no place for the results")
    before, rest = text.split(RESULTS_START)
    return before + RESULTS_START, RESULTS_END + rest.split(RESULTS_END)[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--without-browser",
        action="store_true",
        help="leave out the comparison in Chrome, which the report then says",
    )
    args = parser.parse_args()

    split_report()  # so that it doesn't fail at the end
    get_sources.get_sources()

    run("render.py")
    outputs = list_outputs()
    results = {
        script: run(script)
        for script in CHECKS
        if script != BROWSER_CHECK or not args.without_browser
    }
    # so that what was checked is what is there now
    get_sources.get_sources()
    if list_outputs() != outputs:
        raise SystemExit("files changed during the checks, so run them again")
    lines = [f"{digest}  {name}\n" for name, digest in outputs.items()]
    CHECKSUMS_FILE.write_text("".join(lines), encoding="utf-8")
    write_report(results, len(outputs))
    print(f"\nEverything is verified. Wrote {REPORT_FILE.name}")


if __name__ == "__main__":
    main()
