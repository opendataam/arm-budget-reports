"""Build src/arm_budget_reports/glyph_outlines.json from the PDF files of the collection.

Every embedded font that has a ToUnicode table teaches the characters of its glyph outlines. The map lets the
extractor read fonts embedded without that table (see pdf_fonts.py). Run after ``make fetch``:

    PYTHONPATH=src python scripts/build_glyph_map.py
"""

import json
import logging
import sys
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pdfplumber

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from arm_budget_reports import config, pdf_fonts
from arm_budget_reports.utils import filesystem_path, read_json

log = logging.getLogger("build_glyph_map")


def usable(char: str) -> bool:
    return len(char) == 1 and char.isprintable() and not 0xE000 <= ord(char) <= 0xF8FF


def learn(path: str) -> dict[str, dict[str, int]]:
    """{outline digest: {character: count}} from the fonts with a ToUnicode table in one PDF."""
    votes: dict[str, Counter] = defaultdict(Counter)
    try:
        with pdfplumber.open(path) as document:
            for _, font in pdf_fonts.page_fonts(document):
                cmap = pdf_fonts.unicode_map(font)
                if cmap is None:
                    continue
                subtype = pdf_fonts.name(font.get("Subtype"))
                try:
                    keys = pdf_fonts.cid_font_keys(font) if subtype == "Type0" else pdf_fonts.simple_font_keys(font) if subtype == "Type1" else None
                except Exception as error:
                    log.warning("%s, font %s: %s", path, pdf_fonts.name(font.get("BaseFont")), error)
                    continue
                for code, key in (keys or {}).items():
                    try:
                        char = cmap.get_unichr(code)
                    except KeyError:
                        continue
                    if usable(char):
                        votes[key][char] += 1
    except Exception as error:
        log.warning("%s: %s", path, error)
    return {key: dict(counter) for key, counter in votes.items()}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    records = read_json(config.CATALOG_DIR / "files.json", []) + read_json(config.CATALOG_DIR / "members.json", [])
    paths = []
    for record in records:
        if not record.get("local_path"):
            continue
        path = filesystem_path(config.ROOT / record["local_path"])
        if path.is_file():
            with path.open("rb") as stream:
                if stream.read(4) == b"%PDF":
                    paths.append(str(path))
    log.info("Reading fonts of %d PDF files", len(paths))
    votes: dict[str, Counter] = defaultdict(Counter)
    with ProcessPoolExecutor() as pool:
        for result in pool.map(learn, sorted(set(paths)), chunksize=4):
            for key, counts in result.items():
                votes[key].update(counts)
    glyphs = {key: counter.most_common(1)[0][0] for key, counter in sorted(votes.items())}
    pdf_fonts.GLYPHS_PATH.write_text(json.dumps(glyphs, ensure_ascii=False, indent=0, sort_keys=True) + "\n", encoding="utf-8")
    log.info("Wrote %d glyph outlines to %s", len(glyphs), pdf_fonts.GLYPHS_PATH)


if __name__ == "__main__":
    main()
