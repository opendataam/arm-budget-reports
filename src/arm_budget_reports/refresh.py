import logging

import duckdb

from . import config
from .build import generated_title_records, insert, mark_core_translations, merge_translation
from .communities import apply as build_communities
from .translations import translation_map

log = logging.getLogger(__name__)


def refresh_translations(allow_incomplete: bool = False) -> dict:
    """Publish translation memory into the database; incomplete core labels block it unless allow_incomplete."""
    if not config.DUCKDB_PATH.exists():
        raise FileNotFoundError("Build the database before refreshing translations")
    memory = translation_map()
    connection = duckdb.connect(str(config.DUCKDB_PATH))
    begun = False
    try:
        columns = {row[0] for row in connection.execute("DESCRIBE translation").fetchall()}
        if "is_core" not in columns:
            connection.execute("ALTER TABLE translation ADD COLUMN is_core BOOLEAN DEFAULT FALSE")
            connection.execute("UPDATE translation SET is_core = false WHERE is_core IS NULL")
            connection.execute("ALTER TABLE translation ALTER COLUMN is_core SET NOT NULL")
        keys = ("text_id", "source_lang", "source_text", "hy", "en", "ru", "method", "reviewed", "is_core")
        current = [dict(zip(keys, row)) for row in connection.execute(
            "SELECT text_id, source_lang, source_text, hy, en, ru, method, reviewed, is_core FROM translation"
        ).fetchall()]
        merged = {}
        for record in current:
            merge_translation(merged, record, memory)
        if len(merged) != len(current):
            raise RuntimeError("Translation keys changed during refresh")
        official_titles = connection.execute("""
            SELECT title_id, file_id, page_id, lang, title, is_official FROM meta_file_title WHERE is_official
        """).fetchall()
        title_keys = ("title_id", "file_id", "page_id", "lang", "title", "is_official")
        official_titles = [dict(zip(title_keys, row)) for row in official_titles]
        generated = generated_title_records(official_titles, merged)
        connection.execute("BEGIN TRANSACTION")
        begun = True
        connection.execute("DELETE FROM translation")
        insert(connection, "translation", merged.values())
        core_count = mark_core_translations(connection)
        connection.execute("COMMENT ON TABLE translation IS 'Persistent translation memory for significant labels and headings. is_core selects document titles, table names and frequently used indicators for the required trilingual dictionary; other labels retain source-text fallbacks. Machine translations are explicitly marked and are not human-reviewed.'")
        connection.execute("COMMENT ON COLUMN translation.is_core IS 'Required dictionary entry: a document title, table name, or row/column label used by at least 100 numeric observations.'")
        connection.execute("DELETE FROM meta_file_title WHERE NOT is_official")
        insert(connection, "meta_file_title", generated)
        connection.execute((config.SQL_DIR / "views.sql").read_text(encoding="utf-8"))
        community_summary = build_communities(connection)
        connection.execute("DELETE FROM qc_summary")
        connection.execute((config.SQL_DIR / "qc.sql").read_text(encoding="utf-8"))
        errors = connection.execute("SELECT check_name, details FROM qc_summary WHERE status = 'ERROR'").fetchall()
        incomplete = connection.execute(
            "SELECT count(*) FROM translation WHERE is_core AND (hy IS NULL OR en IS NULL OR ru IS NULL)"
        ).fetchone()[0]
        noncore_incomplete = connection.execute(
            "SELECT count(*) FROM translation WHERE NOT is_core AND (hy IS NULL OR en IS NULL OR ru IS NULL)"
        ).fetchone()[0]
        if errors or (incomplete and not allow_incomplete):
            raise RuntimeError(f"Translation refresh failed: errors={errors}, incomplete_core={incomplete}")
        connection.execute("COMMIT")
        begun = False
    except Exception:
        if begun:
            connection.execute("ROLLBACK")
        connection.close()
        raise
    connection.close()
    log.info("Refreshed %d labels, including %d complete core labels, and %d generated titles", len(merged), core_count, len(generated))
    return {"translations": len(merged), "core_translations": core_count, "generated_titles": len(generated),
            "incomplete_core": incomplete, "incomplete_noncore_with_fallback": noncore_incomplete, **community_summary}
