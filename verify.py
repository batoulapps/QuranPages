"""Make everything again from the two original downloads, and check every step.

Stops at the first check that fails. Only when all of them pass, the results are written to
verification.md, and the checksum of every file that was checked to output/SHA256SUMS.
The website is only built from files that are in that list.
"""

import argparse
import hashlib
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

import get_sources

ROOT_DIR = Path(__file__).resolve().parent
OUTPUT_DIR = ROOT_DIR / "output"
CHECKSUMS_FILE = OUTPUT_DIR / "SHA256SUMS"
REPORT_FILE = ROOT_DIR / "verification.md"
RESULTS_START = "<!-- results: written by verify.py -->"
RESULTS_END = "<!-- end of results -->"

PAGE_COUNT, PAGES_PER_FONT = 604, 13
# what the checks save to look at, and what macOS adds. These are never published
LEFT_OUT = (
    "output/SHA256SUMS",
    "output/letters.html",
    "output/review.svg",
    "output/*.png",
    "output/*/debug.svg",
    ".DS_Store",
)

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


def expected_outputs():
    """Return the names of everything that is made and checked.

    This doesn't look at which files are there, so that a missing one is noticed.
    """
    names = ["data/words.json", "output/quran.db", "output/surah.json"]
    for page in range(1, PAGE_COUNT + 1):
        folder = f"output/{page:03}"
        names += [f"{folder}/page.{kind}" for kind in ("html", "json", "svg")]
        count = 7 if page <= 2 else 15
        names += [f"{folder}/{line}.svg" for line in range(1, count + 1)]
    for ornament in ("ayah", "ayah-filled", "surah", "surah-filled"):
        names.append(f"output/ornaments/{ornament}.svg")
    fonts = ["Headings"] + [
        f"{first:03}-{min(first + PAGES_PER_FONT - 1, PAGE_COUNT):03}"
        for first in range(1, PAGE_COUNT + 1, PAGES_PER_FONT)
    ]
    for kind in ("otf", "woff2"):
        names += [f"fonts/{kind}/QuranPages-{font}.{kind}" for font in fonts]
    return sorted(names, key=PurePosixPath)


def find_wrong_files():
    """Return which of the finished files are missing, and which shouldn't be there."""
    expected = set(expected_outputs())
    there = {
        file.relative_to(ROOT_DIR).as_posix()
        for folder in ("output", "fonts")
        for file in (ROOT_DIR / folder).rglob("*")
        if not file.is_dir()
    }
    there |= {name for name in expected if (ROOT_DIR / name).is_file()}
    added = {
        name
        for name in there - expected
        if not any(PurePosixPath(name).match(pattern) for pattern in LEFT_OUT)
    }
    return [f"{name} is missing" for name in sorted(expected - there)] + [
        f"{name} isn't one of the finished files" for name in sorted(added)
    ]


def stop_if(problems):
    if problems:
        more = [f"and {len(problems) - 20:,} more"] if len(problems) > 20 else []
        raise SystemExit("\n".join(problems[:20] + more))


def list_outputs():
    """Return {name: checksum} of everything that is made and checked."""
    stop_if(find_wrong_files())
    return {name: checksum(ROOT_DIR / name) for name in expected_outputs()}


def check_outputs():
    """Stop if the finished files aren't exactly the ones that passed every check."""
    found = list_outputs()
    rows = CHECKSUMS_FILE.read_text(encoding="utf-8").splitlines()
    listed = {name: digest for digest, _, name in (r.partition("  ") for r in rows)}
    problems = [
        f"{name} isn't the file that was verified"
        for name, digest in found.items()
        if name in listed and listed[name] != digest
    ]
    for name in sorted(set(found) ^ set(listed)):
        problems.append(
            f"{name} was never verified"
            if name in found
            else f"{name} is in {CHECKSUMS_FILE.name}, but isn't a finished file"
        )
    if len(rows) != len(listed):
        problems.append(f"{CHECKSUMS_FILE.name} has a file more than once")
    stop_if(problems)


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
    """Put the results of all checks in their place in verification.md."""
    before, after = split_report()
    rows = [
        f"| `{script}` | {CHECKS[script]} | {results[script]} |" for script in CHECKS
    ]
    text = [
        f"All checks passed on {datetime.now(timezone.utc):%Y-%m-%d}. "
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
        help="leave out the comparison in Chrome, so nothing is saved as verified",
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
    skipped = [script for script in CHECKS if script not in results]
    if skipped:
        print(
            f"\nNot everything is verified, because {', '.join(skipped)} wasn't run. The "
            f"other checks passed. {CHECKSUMS_FILE.name} and {REPORT_FILE.name} are "
            "still those of the last full verification."
        )
        return
    lines = [f"{digest}  {name}\n" for name, digest in outputs.items()]
    CHECKSUMS_FILE.write_text("".join(lines), encoding="utf-8")
    write_report(results, len(outputs))
    print(f"\nEverything is verified. Wrote {REPORT_FILE.name}")


if __name__ == "__main__":
    main()
