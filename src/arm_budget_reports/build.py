import logging
import math
import re

import duckdb
from lxml import etree

from . import cache, config
from .armscii import normalize_armscii
from .cells import build_cells, rows_from_cells
from .extractors import parse_document
from .normalize import detect_language, translation_record
from .tables import derive_table
from .translations import boolean, translation_map
from .utils import filesystem_path, read_json, sha256_file, stable_id

log = logging.getLogger(__name__)
CORE_LABEL_MIN_OBSERVATIONS = 100
UNITS = [
    {"unit_code": "unknown", "name_hy": "Չճշտված", "name_en": "Unknown / not stated", "name_ru": "Не определено / не указано", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "amd", "name_hy": "դրամ", "name_en": "Armenian dram", "name_ru": "армянский драм", "multiplier_to_amd": 1, "is_percent": False},
    {"unit_code": "amd_thousand", "name_hy": "հազար դրամ", "name_en": "thousand Armenian drams", "name_ru": "тысяча армянских драм", "multiplier_to_amd": 1000, "is_percent": False},
    {"unit_code": "amd_million", "name_hy": "միլիոն դրամ", "name_en": "million Armenian drams", "name_ru": "миллион армянских драм", "multiplier_to_amd": 1000000, "is_percent": False},
    {"unit_code": "amd_billion", "name_hy": "միլիարդ դրամ", "name_en": "billion Armenian drams", "name_ru": "миллиард армянских драм", "multiplier_to_amd": 1000000000, "is_percent": False},
    {"unit_code": "usd", "name_hy": "ԱՄՆ դոլար", "name_en": "US dollar", "name_ru": "доллар США", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "usd_thousand", "name_hy": "հազար ԱՄՆ դոլար", "name_en": "thousand US dollars", "name_ru": "тысяча долларов США", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "usd_million", "name_hy": "միլիոն ԱՄՆ դոլար", "name_en": "million US dollars", "name_ru": "миллион долларов США", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "usd_billion", "name_hy": "միլիարդ ԱՄՆ դոլար", "name_en": "billion US dollars", "name_ru": "миллиард долларов США", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "eur", "name_hy": "եվրո", "name_en": "euro", "name_ru": "евро", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "eur_thousand", "name_hy": "հազար եվրո", "name_en": "thousand euros", "name_ru": "тысяча евро", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "eur_million", "name_hy": "միլիոն եվրո", "name_en": "million euros", "name_ru": "миллион евро", "multiplier_to_amd": None, "is_percent": False},
    {"unit_code": "percent", "name_hy": "տոկոս", "name_en": "percent", "name_ru": "процент", "multiplier_to_amd": None, "is_percent": True},
]


# pandas nullable dtypes keep NULLs distinct from NaN and preserve integer and Boolean columns.
FRAME_DTYPES = {"VARCHAR": "string", "INTEGER": "Int64", "BIGINT": "Int64", "DOUBLE": "Float64", "BOOLEAN": "boolean"}


def insert(connection, table: str, records) -> int:
    """Bulk insert dict records through a pandas frame (columns missing from a record become NULL)."""
    records = list(records)
    if not records:
        return 0
    import pandas as pd

    description = connection.execute(f"DESCRIBE {table}").fetchall()
    columns = [row[0] for row in description]
    types = {row[0]: row[1] for row in description}
    data = {column: [record.get(column) for record in records] for column in columns}
    if any(isinstance(value, float) and math.isnan(value) for values in data.values() for value in values):
        # A pandas scan reads NaN as NULL; bind parameters instead to keep NaN.
        placeholders = ", ".join("?" for _ in columns)
        connection.executemany(f"INSERT INTO {table} VALUES ({placeholders})", [[record.get(column) for column in columns] for record in records])
        return len(records)
    frame = pd.DataFrame({column: pd.array(data[column], dtype=FRAME_DTYPES.get(types[column], object)) for column in columns})
    select = ", ".join(f'CAST("{column}" AS {types[column]})' for column in columns)
    connection.register("_insert_frame", frame)
    try:
        connection.execute(f"INSERT INTO {table} SELECT {select} FROM _insert_frame")
    finally:
        connection.unregister("_insert_frame")
    return len(records)


def core_translation_ids(connection) -> set[str]:
    rows = connection.execute("""
        WITH usage AS (
            SELECT text_id, sum(n) AS observations FROM (
                SELECT row_text_id AS text_id, count(*) AS n
                FROM budget_observation WHERE row_text_id IS NOT NULL GROUP BY row_text_id
                UNION ALL
                SELECT column_text_id AS text_id, count(*) AS n
                FROM budget_observation WHERE column_text_id IS NOT NULL GROUP BY column_text_id
            ) GROUP BY text_id
        ), core AS (
            SELECT text_id FROM usage WHERE observations >= ?
            UNION
            SELECT t.text_id FROM translation t
            WHERE EXISTS (SELECT 1 FROM meta_file_title m WHERE m.title = t.source_text)
            UNION
            SELECT t.text_id FROM translation t
            WHERE EXISTS (SELECT 1 FROM meta_table m WHERE m.table_name = t.source_text)
        )
        SELECT text_id FROM core
    """, [CORE_LABEL_MIN_OBSERVATIONS]).fetchall()
    return {row[0] for row in rows}


def mark_core_translations(connection) -> int:
    core_ids = core_translation_ids(connection)
    connection.execute("UPDATE translation SET is_core = false")
    if core_ids:
        connection.executemany("UPDATE translation SET is_core = true WHERE text_id = ?", [(text_id,) for text_id in sorted(core_ids)])
    return len(core_ids)


def merge_translation(target: dict[str, dict], record: dict | None, memory: dict[str, dict]) -> None:
    if not record:
        return
    existing = memory.get(record["text_id"], {})
    merged = {**record, **{key: value for key, value in existing.items() if key in config.LANGUAGES and value}}
    merged["method"] = existing.get("method") or record.get("method")
    merged["reviewed"] = boolean(existing.get("reviewed", record.get("reviewed", False)))
    merged["is_core"] = boolean(record.get("is_core", False))
    current = target.get(record["text_id"])
    if record.get("method") == "minfin_parallel_titles":
        for lang in config.LANGUAGES:
            merged[lang] = record.get(lang) or merged.get(lang)
        merged["method"] = "minfin_parallel_titles"
    if current:
        for lang in config.LANGUAGES:
            merged[lang] = merged.get(lang) or current.get(lang)
        if current.get("method") == "minfin_parallel_titles":
            for lang in config.LANGUAGES:
                merged[lang] = current.get(lang) or merged.get(lang)
            merged["method"] = current["method"]
    if existing.get("method") == "manual_override":
        for lang in config.LANGUAGES:
            merged[lang] = existing.get(lang) or merged.get(lang)
        merged.update(method="manual_override", reviewed=True)
    if all(merged.get(lang) for lang in config.LANGUAGES):
        methods = {part for part in str(merged.get("method") or "").split("+") if part and part != "translation_pending_retry"}
        merged["method"] = "+".join(sorted(methods))
    target[record["text_id"]] = merged


def official_title_translations(titles: list[dict], target: dict[str, dict], memory: dict[str, dict]) -> None:
    by_file = {}
    for title in titles:
        by_file.setdefault(title["file_id"], []).append(title)
    for file_titles in by_file.values():
        by_lang = {lang: sorted({item["title"] for item in file_titles if item["lang"] == lang}) for lang in config.LANGUAGES}
        source_lang = next((lang for lang in ("hy", "ru", "en") if by_lang[lang]), None)
        if not source_lang:
            continue
        for source_text in by_lang[source_lang]:
            record = translation_record(source_text, source_lang)
            if len(by_lang[source_lang]) == 1:
                for lang in config.LANGUAGES:
                    if len(by_lang[lang]) == 1:
                        record[lang] = by_lang[lang][0]
                record["method"] = "minfin_parallel_titles"
            merge_translation(target, record, memory)


def generated_title_records(titles: list[dict], translations: dict[str, dict]) -> list[dict]:
    generated = []
    official_keys = {(record["file_id"], record["lang"]) for record in titles}
    for file_id in {record["file_id"] for record in titles}:
        file_titles = [record for record in titles if record["file_id"] == file_id]
        source = next((record for lang in ("hy", "ru", "en") for record in file_titles if record["lang"] == lang), None)
        if not source:
            continue
        translation = translations.get(stable_id("text", f"{source['lang']}|{source['title']}"))
        if not translation:
            continue
        for lang in config.LANGUAGES:
            if (file_id, lang) not in official_keys and translation.get(lang):
                generated.append({"title_id": stable_id("title_translation", f"{file_id}|{lang}"), "file_id": file_id, "page_id": None,
                                  "lang": lang, "title": translation[lang], "is_official": False})
    return generated


def combined_files() -> list[dict]:
    direct = read_json(config.CATALOG_DIR / "files.json", [])
    members = read_json(config.CATALOG_DIR / "members.json", [])
    archives = {record["file_id"]: record for record in read_json(config.CATALOG_DIR / "archives.json", [])}
    files = []
    for record in direct:
        files.append({
            **record, "parent_file_id": None, "root_file_id": record["file_id"], "archive_path": None, "archive_depth": 0,
            "acquisition_status": record.get("download_status", "pending"), "acquisition_error": record.get("download_error"),
            "extraction_status": archives.get(record["file_id"], {}).get("status"),
        })
    for record in members:
        files.append({
            **record, "downloaded_at": None, "acquisition_status": "extracted", "acquisition_error": None,
            "extraction_status": archives.get(record["file_id"], {}).get("status"),
        })
    return sorted(files, key=lambda item: item["file_id"])


def significant_heading(value: str) -> bool:
    if len(value) > 240 or "\n" in value:
        return False
    letters = [char for char in value if char.isalpha()]
    uppercase = bool(letters) and all(char.isupper() for char in letters)
    short_rubric = len(value) <= 160 and len(value.split()) <= 24 and not re.search(r"[.!?;:։]$", value)
    return uppercase or short_rubric


def parse_with_xml_repair(record: dict, path):
    from .extractors import parse_spreadsheetml

    try:
        return parse_document(path, record["ext"])
    except etree.XMLSyntaxError:
        if record["ext"] != "xls":
            raise
        raw = path.read_bytes()

        def remove_invalid_reference(match):
            value = int(match.group(1), 16) if match.group(1) else int(match.group(2))
            valid = value in (9, 10, 13) or 0x20 <= value <= 0xD7FF or 0xE000 <= value <= 0xFFFD or 0x10000 <= value <= 0x10FFFF
            return b"" if not valid else match.group()

        repaired = re.sub(rb"&#(?:x([0-9A-Fa-f]+)|([0-9]+));", remove_invalid_reference, raw)
        repaired = re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", repaired)
        if repaired == raw:
            raise
        repaired_path = config.DATA_DIR / "cache" / "repaired" / f"{record['file_id']}.xml"
        repaired_path.parent.mkdir(parents=True, exist_ok=True)
        repaired_path.write_bytes(repaired)
        parsed = parse_spreadsheetml(repaired_path)
        parsed.status = "parsed_with_repair"
        return parsed


def process_file(record: dict) -> tuple[dict, dict]:
    """Extract tables, lossless cells and text blocks from one source file (the cached extraction layer)."""
    path = filesystem_path(config.ROOT / record["local_path"])
    if record.get("size_bytes") and path.stat().st_size != record["size_bytes"]:
        raise ValueError(f"Size changed for {path}")
    if record.get("sha256") and sha256_file(path) != record["sha256"]:
        raise ValueError(f"SHA-256 changed for {path}")
    parsed = parse_with_xml_repair(record, path)
    tables = []
    cells = []
    for index, table in enumerate(parsed.tables, 1):
        table["table_index"] = index
        table_metadata, table_cells = build_cells(table)
        table_metadata["file_id"] = record["file_id"]
        for cell in table_cells:
            cell["file_id"] = record["file_id"]
        tables.append(table_metadata)
        cells.extend(table_cells)
    blocks = []
    block_sample = " ".join(block["source_text"] for block in parsed.blocks[:50])
    _, use_armscii = normalize_armscii(block_sample)
    for index, block in enumerate(parsed.blocks, 1):
        source_text = block["source_text"]
        normalized_text, changed = normalize_armscii(source_text, force=use_armscii)
        source_lang = detect_language(normalized_text)
        translated = translation_record(normalized_text, source_lang) if significant_heading(normalized_text) else None
        blocks.append({**block, "file_id": record["file_id"], "block_index": index, "text_id": translated["text_id"] if translated else None,
                       "source_lang": source_lang, "source_text": source_text, "normalized_text": normalized_text if changed else None})
    language_sample = " ".join(block["normalized_text"] or block["source_text"] for block in blocks[:50])
    if not language_sample:
        language_sample = " ".join(str(cell["value_text_normalized"] or cell["value_text"] or "") for cell in cells[:2000])
    metadata = {
        "file_kind": record["ext"], "source_lang": detect_language(language_sample), "parse_status": parsed.status,
        "parse_error": None, "n_tables": len(tables), "n_text_blocks": len(blocks), "numeric_cells": 0,
    }
    return metadata, {"tables": tables, "cells": cells, "blocks": blocks}


def upgrade_armscii(output: dict) -> None:
    """Re-map the ArmSCII text of cells and blocks cached with an older ArmSCII table (see ``armscii.VERSION``).

    Text was normalized exactly when its stored normalized form differs from the source, and the mapping works
    character by character, so mapping the source text again gives what a fresh parse would.
    """
    for cell in output["cells"]:
        if cell.get("value_text_normalized") is not None and cell.get("value_text") is not None:
            cell["value_text_normalized"] = normalize_armscii(cell["value_text"], force=True)[0]
    for block in output["blocks"]:
        if block.get("normalized_text") is None:
            continue
        text = normalize_armscii(block["source_text"], force=True)[0]
        block["normalized_text"] = text
        block["source_lang"] = detect_language(text)
        translated = translation_record(text, block["source_lang"]) if significant_heading(text) else None
        block["text_id"] = translated["text_id"] if translated else None


def extract_to_cache(record: dict) -> str | None:
    """Worker of ``prefill``: extract one file into the parse cache; returns an error message or None."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")
    try:
        metadata, output = process_file(record)
        cache.save_extraction(record, metadata, output)
    except Exception as error:
        return f"{type(error).__name__}: {error}"
    return None


def parseable(record: dict) -> bool:
    return (record["ext"] not in config.ARCHIVE_EXTENSIONS and record["acquisition_status"] in ("downloaded", "extracted")
            and not record["original_filename"].startswith("~$"))


def prefill(files: list[dict]) -> None:
    """Extract, in parallel, every file whose cached extraction is missing or outdated.

    The sequential build then reads all extractions from the cache. Files that fail here are parsed again by the
    build, which records the error.
    """
    from concurrent.futures import ProcessPoolExecutor

    pending = []
    for record in files:
        if not parseable(record):
            continue
        try:
            state = cache.cached_extraction_state(record)
        except OSError:
            state = None
        if state is None:
            pending.append(record)
    if not pending or config.WORKERS < 2:
        return
    # Large files first, so that the slowest ones do not start last.
    pending.sort(key=lambda record: -(record.get("size_bytes") or 0))
    log.info("Extracting %d files with %d processes", len(pending), config.WORKERS)
    done = 0
    with ProcessPoolExecutor(config.WORKERS) as pool:
        for record, error in zip(pending, pool.map(extract_to_cache, pending)):
            done += 1
            if error:
                log.warning("[%d/%d] %s: extraction failed in a worker (%s)", done, len(pending), record["original_filename"], error)
            elif done % 50 == 0 or done == len(pending):
                log.info("[%d/%d] extracted", done, len(pending))


def block_translations(blocks: list[dict]) -> dict[str, dict]:
    """Translation records of significant text blocks, rebuilt from stored blocks."""
    translations = {}
    for block in blocks:
        if not block.get("text_id"):
            continue
        record = translation_record(block.get("normalized_text") or block["source_text"], block.get("source_lang"))
        if record and record["text_id"] == block["text_id"]:
            translations[record["text_id"]] = record
    return translations


def derive_file(record: dict, context: dict, output: dict) -> dict[str, dict]:
    """Recompute observations and label translations of one file from its cached cells."""
    cells_by_table = {}
    for cell in output["cells"]:
        cells_by_table.setdefault(cell["table_index"], []).append(cell)
    tables = []
    observations = []
    translations = {}
    previous = None
    for table in sorted(output["tables"], key=lambda item: item["table_index"]):
        rows = rows_from_cells(cells_by_table.get(table["table_index"], []))
        derived = derive_table(rows, table, context.get("budget_year"), context.get("is_draft", False), previous)
        previous = derived["metadata"]
        derived["metadata"]["file_id"] = record["file_id"]
        for observation in derived["observations"]:
            observation["file_id"] = record["file_id"]
        tables.append(derived["metadata"])
        observations.extend(derived["observations"])
        translations.update(derived["translations"])
    translations.update(block_translations(output["blocks"]))
    output["tables"] = tables
    output["observations"] = observations
    return translations


def build() -> None:
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    temporary = config.DATA_DIR / "arm_budget_reports.building.duckdb"
    temporary.unlink(missing_ok=True)
    connection = duckdb.connect(str(temporary))
    memory = translation_map()
    required_translations = {}
    try:
        connection.execute("PRAGMA disable_progress_bar")
        connection.execute((config.SQL_DIR / "schema.sql").read_text(encoding="utf-8"))
        insert(connection, "meta_language", [
            {"lang": "hy", "name_hy": "Հայերեն", "name_en": "Armenian", "name_ru": "Армянский"},
            {"lang": "en", "name_hy": "Անգլերեն", "name_en": "English", "name_ru": "Английский"},
            {"lang": "ru", "name_hy": "Ռուսերեն", "name_en": "Russian", "name_ru": "Русский"},
        ])
        pages = read_json(config.CATALOG_DIR / "pages.json", [])
        links = read_json(config.CATALOG_DIR / "links.json", [])
        contexts = read_json(config.CATALOG_DIR / "contexts.json", [])
        insert(connection, "meta_page", pages)
        insert(connection, "meta_source_link", links)
        insert(connection, "meta_file_context", contexts)
        page_lang = {record["page_id"]: record["lang"] for record in pages}
        titles = [{
            "title_id": stable_id("title", record["link_id"]), "file_id": record["file_id"],
            "page_id": record["page_id"], "lang": page_lang[record["page_id"]], "title": record["title"],
            "is_official": True,
        } for record in links if record.get("title")]
        official_title_translations(titles, required_translations, memory)
        insert(connection, "dim_unit", UNITS)

        files = combined_files()
        prefill(files)
        context_by_file = {}
        for context in sorted(contexts, key=lambda item: (item["file_id"], item["budget_year"] is None, item["budget_year"] or 0)):
            context_by_file.setdefault(context["file_id"], context)
        for index, record in enumerate(files, 1):
            metadata = {key: value for key, value in record.items() if key not in ("download_status", "download_error")}
            if record["ext"] in config.ARCHIVE_EXTENSIONS:
                metadata.update(file_kind="archive", source_lang="und", parse_status="archive", parse_error=None, n_tables=0, n_text_blocks=0, numeric_cells=0)
                insert(connection, "meta_file", [metadata])
                continue
            if record["acquisition_status"] not in ("downloaded", "extracted"):
                metadata.update(file_kind=record["ext"], source_lang="und", parse_status="unavailable", parse_error=record.get("acquisition_error"), n_tables=0, n_text_blocks=0, numeric_cells=0)
                insert(connection, "meta_file", [metadata])
                continue
            if record["original_filename"].startswith("~$"):
                metadata.update(file_kind="office_lock", source_lang="und", parse_status="office_lock", parse_error=None, n_tables=0, n_text_blocks=0, numeric_cells=0)
                insert(connection, "meta_file", [metadata])
                continue
            context = context_by_file.get(record["root_file_id"], {})
            connection.execute("BEGIN TRANSACTION")
            try:
                try:
                    cached = cache.load(connection, record, context)
                except Exception as cache_error:
                    log.warning("Ignoring invalid cache for %s: %s", record["original_filename"], cache_error)
                    cached = None
                if cached is None:
                    parsed_metadata, output = process_file(record)
                    normalized = False
                else:
                    parsed_metadata = cached["metadata"]
                    output = {name: cached[name] for name in cache.EXTRACTION_OBJECTS}
                    normalized = cached["normalized"]
                    if cached["upgrade_armscii"]:
                        upgrade_armscii(output)
                if normalized:
                    output["observations"] = cached["observations"]
                    translations = cached["translations"]
                else:
                    translations = derive_file(record, context, output)
                parsed_metadata["numeric_cells"] = len(output["observations"])
                metadata.update(parsed_metadata)
                insert(connection, "meta_table", output["tables"])
                insert(connection, "raw_cell", output["cells"])
                insert(connection, "budget_observation", output["observations"])
                insert(connection, "text_block", output["blocks"])
                if not normalized:
                    try:
                        cache.save(connection, record, context, parsed_metadata, translations)
                    except Exception as cache_error:
                        log.warning("Unable to cache %s: %s", record["original_filename"], cache_error)
                for translation in translations.values():
                    merge_translation(required_translations, translation, memory)
                source = "parsed" if cached is None else "cached" if normalized else "cached cells"
                log.info("[%d/%d] %s (%s): %d tables, %d numbers, %d text blocks", index, len(files), record["original_filename"], source,
                         len(output["tables"]), len(output["observations"]), len(output["blocks"]))
                connection.execute("COMMIT")
            except Exception as error:
                connection.execute("ROLLBACK")
                metadata.update(file_kind=record["ext"], source_lang="und", parse_status="failed", parse_error=str(error), n_tables=0, n_text_blocks=0, numeric_cells=0)
                log.error("[%d/%d] %s: %s", index, len(files), record["original_filename"], error)
            insert(connection, "meta_file", [metadata])

        for title in titles:
            merge_translation(required_translations, translation_record(title["title"], title["lang"]), memory)
        insert(connection, "translation", sorted(required_translations.values(), key=lambda item: item["text_id"]))
        core_count = mark_core_translations(connection)
        insert(connection, "meta_file_title", titles + generated_title_records(titles, required_translations))
        connection.execute((config.SQL_DIR / "views.sql").read_text(encoding="utf-8"))
        connection.execute((config.SQL_DIR / "duplicates.sql").read_text(encoding="utf-8"))
        from .communities import apply as build_communities
        build_communities(connection)
        connection.execute((config.SQL_DIR / "qc.sql").read_text(encoding="utf-8"))
        errors = connection.execute("SELECT check_name, details FROM qc_summary WHERE status = 'ERROR'").fetchall()
        connection.close()
        if errors:
            raise RuntimeError(f"Database quality checks failed: {errors}")
        temporary.replace(config.DUCKDB_PATH)
        log.info("Built %s with %d files, %d labels and %d core labels", config.DUCKDB_PATH, len(files), len(required_translations), core_count)
    except Exception:
        connection.close()
        temporary.unlink(missing_ok=True)
        raise


def print_qc() -> None:
    connection = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    rows = connection.execute("SELECT check_name, status, details FROM qc_summary ORDER BY check_name").fetchall()
    connection.close()
    for name, status, details in rows:
        print(f"{status:5} {name:28} {details}")
    if any(status == "ERROR" for _, status, _ in rows):
        raise RuntimeError("Database has failed quality checks")
