"""Text of PDF fonts embedded without a Unicode map.

Many annexes of 2013-2017 embed subsets of GHEA Grapalat, GHEA Mariam and Sylfaen as CID fonts without a ToUnicode
table, so their Armenian text extracts as ``(cid:N)`` codes. The same fonts are embedded with a ToUnicode table in
hundreds of other files of the collection, and a glyph keeps its outline in every subset. ``glyph_outlines.json``
maps a digest of each glyph outline to its character; it is built from the collection itself by
``scripts/build_glyph_map.py`` and used here to give the codes back their characters.
"""

import hashlib
import io
import json
import logging
from functools import lru_cache
from pathlib import Path

from fontTools.cffLib import CFFFontSet, cffISOAdobeStrings
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont
from pdfminer.cmapdb import CMapParser, FileUnicodeMap
from pdfminer.pdftypes import resolve1

log = logging.getLogger(__name__)
GLYPHS_PATH = Path(__file__).with_name("glyph_outlines.json")
UNKNOWN = "�"


@lru_cache(maxsize=1)
def reference() -> dict[str, str]:
    return json.loads(GLYPHS_PATH.read_text(encoding="utf-8")) if GLYPHS_PATH.exists() else {}


def outline_key(glyph, glyphs) -> str:
    """Digest of a glyph outline drawn in font units (identical in every subset of the same font).

    Composite glyphs are drawn through their components; quadratic curves may hold implied (None) points.
    """
    pen = DecomposingRecordingPen(glyphs)
    glyph.draw(pen)
    flat = tuple((operator, tuple(None if point is None else (round(point[0]), round(point[1])) for point in points))
                 for operator, points in pen.value)
    return hashlib.md5(repr(flat).encode()).hexdigest()[:16]


def name(value) -> str:
    return getattr(value, "name", str(value))


def descendant(font: dict) -> dict:
    return resolve1(resolve1(font["DescendantFonts"])[0])


def cff_top(data: bytes):
    """Top dictionary of a CFF font program, with the predefined ISOAdobe charset when it declares none."""
    fonts = CFFFontSet()
    fonts.decompile(io.BytesIO(data), None)
    top = fonts.topDictIndex[0]
    if "charset" not in top.rawDict and "ROS" not in top.rawDict:
        top.charset = list(cffISOAdobeStrings[:top.numGlyphs])
    return top


def cff_keys(data: bytes, cid_keyed_codes: bool) -> dict[int, str]:
    """Outline digests of a CFF font program by glyph code.

    For a CID font the code is the CID: a CID-keyed CFF names glyphs after it, otherwise the CID is the glyph index.
    For a simple font the code is the glyph index too; ``simple_font_keys`` maps it through the encoding.
    """
    top = cff_top(data)
    keys = {}
    for index, glyph_name in enumerate(top.charset):
        code = int(glyph_name[3:]) if cid_keyed_codes and glyph_name.startswith("cid") and glyph_name[3:].isdigit() else index
        keys[code] = outline_key(top.CharStrings[glyph_name], top.CharStrings)
    return keys


def truetype_keys(data: bytes, cid_to_gid: bytes | None) -> dict[int, str]:
    font = TTFont(io.BytesIO(data), lazy=True)
    order = font.getGlyphOrder()
    glyphs = font.getGlyphSet()
    if cid_to_gid:
        gids = {cid: int.from_bytes(cid_to_gid[2 * cid:2 * cid + 2], "big") for cid in range(len(cid_to_gid) // 2)}
    else:
        gids = {gid: gid for gid in range(len(order))}
    return {cid: outline_key(glyphs[order[gid]], glyphs) for cid, gid in gids.items() if 0 < gid < len(order)}


def cid_font_keys(font: dict) -> dict[int, str] | None:
    """Outline digests by CID of a Type0 font with an embedded font program, or None."""
    child = descendant(font)
    descriptor = resolve1(child.get("FontDescriptor")) or {}
    if "FontFile3" in descriptor:
        return cff_keys(resolve1(descriptor["FontFile3"]).get_data(), cid_keyed_codes=True)
    if "FontFile2" in descriptor:
        mapping = resolve1(child.get("CIDToGIDMap"))
        cid_to_gid = mapping.get_data() if hasattr(mapping, "get_data") else None
        return truetype_keys(resolve1(descriptor["FontFile2"]).get_data(), cid_to_gid)
    return None


def simple_font_keys(font: dict) -> dict[int, str] | None:
    """Outline digests by character code of a Type1 font with an embedded CFF program, or None."""
    descriptor = resolve1(font.get("FontDescriptor")) or {}
    if "FontFile3" not in descriptor:
        return None
    top = cff_top(resolve1(descriptor["FontFile3"]).get_data())
    encoding = {}
    if isinstance(getattr(top, "Encoding", None), list):
        encoding = {code: glyph_name for code, glyph_name in enumerate(top.Encoding) if glyph_name and glyph_name != ".notdef"}
    declared = resolve1(font.get("Encoding"))
    if isinstance(declared, dict) and "Differences" in declared:
        code = 0
        for item in resolve1(declared["Differences"]):
            if isinstance(item, int):
                code = item
            else:
                encoding[code] = name(item)
                code += 1
    return {code: outline_key(top.CharStrings[glyph_name], top.CharStrings) for code, glyph_name in encoding.items() if glyph_name in top.CharStrings}


def unicode_map(font: dict) -> FileUnicodeMap | None:
    if "ToUnicode" not in font:
        return None
    data = resolve1(font["ToUnicode"]).get_data()
    cmap = FileUnicodeMap()
    CMapParser(cmap, io.BytesIO(data)).run()
    return cmap


def page_fonts(document):
    """(BaseFont, font dictionary) of every font used by the pages of a pdfplumber document."""
    seen = set()
    for page in document.pages:
        resources = resolve1(page.page_obj.resources) or {}
        for reference_object in (resolve1(resources.get("Font")) or {}).values():
            font = resolve1(reference_object)
            if not isinstance(font, dict) or "BaseFont" not in font:
                continue
            base = name(font["BaseFont"])
            if base not in seen:
                seen.add(base)
                yield base, font


def missing_text(document) -> dict[str, dict[int, str]]:
    """Characters of CID fonts that have no ToUnicode table: {BaseFont: {CID: character}}."""
    glyphs = reference()
    result = {}
    for base, font in page_fonts(document):
        if name(font.get("Subtype")) != "Type0" or "ToUnicode" in font:
            continue
        try:
            keys = cid_font_keys(font)
        except Exception as error:
            log.warning("Unable to read the glyphs of font %s: %s", base, error)
            continue
        if keys:
            result[base] = {cid: glyphs.get(key, UNKNOWN) for cid, key in keys.items()}
    return result


def repair_chars(chars: list[dict], fonts: dict[str, dict[int, str]]) -> None:
    """Replace ``(cid:N)`` texts of characters in place with the characters of their glyph outlines."""
    for char in chars:
        text = char["text"]
        if text.startswith("(cid:") and char.get("fontname") in fonts:
            try:
                char["text"] = fonts[char["fontname"]].get(int(text[5:-1]), UNKNOWN)
            except ValueError:
                continue
