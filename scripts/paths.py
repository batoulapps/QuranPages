"""Where everything is."""

from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPTS_DIR.parent

# what is made, for everyone to use
OUTPUT_DIR = ROOT_DIR / "output"
FONTS_DIR = ROOT_DIR / "fonts" / "woff2"
APP_FONTS_DIR = ROOT_DIR / "fonts" / "otf"
WEBSITE_DIR = ROOT_DIR / "website"

# what it is made from, and what the checks know
SOURCES_DIR = SCRIPTS_DIR / "sources"
DATA_DIR = SCRIPTS_DIR / "data"
CHECKS_DIR = SCRIPTS_DIR / "checks"
