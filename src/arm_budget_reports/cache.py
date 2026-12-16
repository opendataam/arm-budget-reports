"""Per-file parse cache with two layers.

* Extraction (tables, raw cells, text blocks) depends only on the source bytes and the extractor modules.
  Re-parsing is slow and, for legacy DOC files, needs macOS ``textutil``, so it is reused whenever possible.
  Its signature depends on the kind of source: PDF files also depend on the PDF table and font modules.
* Normalization (observations and label translations) is cheap to recompute from cached cells and is
  invalidated whenever ``tables.py`` or ``postprocess.py`` change.
"""

import hashlib
import logging
import shutil
import zipfile
from functools import cache
from pathlib import Path

from . import config
from .armscii import VERSION as ARMSCII_VERSION
from .utils import filesystem_path, read_json, sha256_file, utc_now, write_json

log = logging.getLogger(__name__)
TEXT_SELECTION_VERSION = "significant-headings-v1"
PDF_VERSION = "ruled-tables-v1"
NORMALIZER_VERSION = "header-band-codes-v2"
OBJECTS = ("tables", "cells", "observations", "blocks")
EXTRACTION_OBJECTS = ("tables", "cells", "blocks")
EXTRACTION_MODULES = ("extractors.py", "xlsx.py", "cells.py", "normalize.py", "armscii.py")
PDF_MODULES = ("pdf_tables.py", "pdf_fonts.py", "glyph_outlines.json")
NORMALIZER_MODULES = ("tables.py", "postprocess.py")
# Extraction caches written by version 0.2.0. Their extractors are identical to the current ones for every source
# except PDF (now read by pdf_tables.py, so re-parsed) and the ArmSCII table, whose changed characters are re-mapped
# when such a cache is loaded (see build.upgrade_armscii).
PREVIOUS_EXTRACTION_SIGNATURES = {"6755c5c277b8ccca297ad78153c1450c89bec80310e8419992818d4becf489c6"}
# Caches written by version 0.1.0 (one combined parser signature). Their cells were produced by code that is
# identical to the current extractors except for PDF, merged cells in SpreadsheetML XLS and DOCX tables, which are
# re-parsed (see LEGACY_REPARSE_KINDS).
LEGACY_PARSER_SIGNATURES = {"0469ebe0c131854168f081a45bfb1a2107770b0ca07d10c20deea76f56069199"}
LEGACY_REPARSE_KINDS = {"spreadsheetml", "docx", "pdf"}


@cache
def _signature(version: str, modules: tuple[str, ...]) -> str:
    digest = hashlib.sha256(version.encode())
    for name in modules:
        digest.update((config.ROOT / "src" / "arm_budget_reports" / name).read_bytes())
    return digest.hexdigest()


def extraction_signature(kind: str) -> str:
    if kind == "pdf":
        return _signature(TEXT_SELECTION_VERSION + PDF_VERSION, EXTRACTION_MODULES + PDF_MODULES)
    return _signature(TEXT_SELECTION_VERSION, EXTRACTION_MODULES)


def normalizer_signature() -> str:
    return _signature(NORMALIZER_VERSION, NORMALIZER_MODULES)


def source_kind(record: dict) -> str:
    """Extractor family of a source file, detected from its bytes like ``extractors.parse_document``."""
    path = filesystem_path(config.ROOT / record["local_path"])
    with path.open("rb") as stream:
        head = stream.read(512)
    if head.startswith(b"PK") and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
        if "word/document.xml" in names:
            return "docx"
        if "xl/workbook.xml" in names:
            return "xlsx"
        if "ppt/presentation.xml" in names:
            return "pptx"
    if head.startswith(b"%PDF"):
        return "pdf"
    if record["ext"] == "xls" and head.lstrip(b"\xef\xbb\xbf").lstrip().startswith((b"<?xml", b"<Workbook")):
        return "spreadsheetml"
    return record["ext"] or "unknown"


def validate_source(record: dict) -> None:
    path = filesystem_path(config.ROOT / record["local_path"])
    if record.get("size_bytes") and path.stat().st_size != record["size_bytes"]:
        raise ValueError(f"Size changed for {path}")
    if record.get("sha256") and sha256_file(path) != record["sha256"]:
        raise ValueError(f"SHA-256 changed for {path}")


def read_records(connection, path: Path) -> list[dict]:
    cursor = connection.execute("SELECT * FROM read_parquet(?)", [str(path)])
    columns = [item[0] for item in cursor.description]
    return [dict(zip(columns, row)) for row in cursor.fetchall()]


def extraction_state(manifest: dict, record: dict) -> str | None:
    """``current``, ``upgrade`` (reusable after re-mapping ArmSCII text) or None (the file must be parsed again)."""
    if not manifest or manifest.get("source_sha256") != record.get("sha256"):
        return None
    kind = source_kind(record)
    signature = manifest.get("extraction_sha256")
    if signature == extraction_signature(kind):
        return "current" if manifest.get("armscii_version", 1) >= ARMSCII_VERSION else "upgrade"
    if kind == "pdf":
        return None
    if signature in PREVIOUS_EXTRACTION_SIGNATURES:
        return "upgrade"
    if not signature and manifest.get("parser_sha256") in LEGACY_PARSER_SIGNATURES and kind not in LEGACY_REPARSE_KINDS:
        return "upgrade"
    return None


def cached_extraction_state(record: dict) -> str | None:
    directory = config.CACHE_DIR / record["file_id"]
    if any(not (directory / f"{name}.parquet").exists() for name in EXTRACTION_OBJECTS):
        return None
    return extraction_state(read_json(directory / "manifest.json", {}), record)


def load(connection, record: dict, context: dict) -> dict | None:
    """Cached extraction for a file, plus cached normalization when it is still current; None to re-parse."""
    directory = config.CACHE_DIR / record["file_id"]
    manifest = read_json(directory / "manifest.json", {})
    state = cached_extraction_state(record)
    if state is None:
        return None
    validate_source(record)
    metadata = read_json(directory / "metadata.json", None)
    if metadata is None:
        return None
    result = {"metadata": metadata, "normalized": False, "upgrade_armscii": state == "upgrade"}
    for name in EXTRACTION_OBJECTS:
        result[name] = read_records(connection, directory / f"{name}.parquet")
    translations_list = read_json(directory / "translations.json", None)
    normalized = (
        state == "current"
        and manifest.get("normalizer_sha256") == normalizer_signature()
        and manifest.get("budget_year") == context.get("budget_year")
        and manifest.get("is_draft") == context.get("is_draft", False)
        and translations_list is not None
        and (directory / "observations.parquet").exists()
    )
    if normalized:
        result["observations"] = read_records(connection, directory / "observations.parquet")
        result["translations"] = {item["text_id"]: item for item in translations_list}
        result["normalized"] = True
    return result


def save(connection, record: dict, context: dict, metadata: dict, translations: dict) -> None:
    directory = config.CACHE_DIR / record["file_id"]
    temporary = directory.with_name(directory.name + ".building")
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir(parents=True)
    mapping = {"tables": "meta_table", "cells": "raw_cell", "observations": "budget_observation", "blocks": "text_block"}
    for name, table in mapping.items():
        connection.execute(f"COPY (SELECT * FROM {table} WHERE file_id = ?) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [record["file_id"], str(temporary / f"{name}.parquet")])
    write_json(temporary / "metadata.json", metadata)
    write_json(temporary / "translations.json", sorted(translations.values(), key=lambda item: item["text_id"]))
    write_json(temporary / "manifest.json", {
        "source_sha256": record.get("sha256"), "extraction_sha256": extraction_signature(source_kind(record)),
        "armscii_version": ARMSCII_VERSION, "normalizer_sha256": normalizer_signature(),
        "budget_year": context.get("budget_year"), "is_draft": context.get("is_draft", False), "created_at": utc_now(),
    })
    replace_directory(temporary, directory)


def replace_directory(temporary: Path, directory: Path) -> None:
    if directory.exists():
        shutil.rmtree(directory)
    temporary.replace(directory)


def save_extraction(record: dict, metadata: dict, output: dict) -> None:
    """Cache the extraction layer of one file only; the build derives and caches its observations later.

    Runs in the worker processes of ``prefill`` with a private in-memory database.
    """
    import duckdb

    from .build import insert

    directory = config.CACHE_DIR / record["file_id"]
    temporary = directory.with_name(directory.name + ".extracting")
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir(parents=True)
    connection = duckdb.connect()
    try:
        connection.execute((config.SQL_DIR / "schema.sql").read_text(encoding="utf-8"))
        mapping = {"tables": "meta_table", "cells": "raw_cell", "blocks": "text_block"}
        for name, table in mapping.items():
            insert(connection, table, output[name])
            connection.execute(f"COPY {table} TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(temporary / f"{name}.parquet")])
    finally:
        connection.close()
    write_json(temporary / "metadata.json", metadata)
    write_json(temporary / "manifest.json", {
        "source_sha256": record.get("sha256"), "extraction_sha256": extraction_signature(source_kind(record)),
        "armscii_version": ARMSCII_VERSION, "created_at": utc_now(),
    })
    replace_directory(temporary, directory)
