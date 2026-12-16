import duckdb

from . import config

TEXT = {
    "en": {"inventory": "Source inventory", "coverage": "Collection coverage", "generated": "Generated from DuckDB by `make docs`; do not edit manually.",
           "headers": ["file", "year", "language", "format", "family", "parse status", "size, KiB", "title", "archive member"],
           "summary": "The inventory includes direct downloads and extracted members. Select a source URL to open the official publication."},
    "hy": {"inventory": "Աղբյուրների ցանկ", "coverage": "Հավաքածուի ծածկույթ", "generated": "Ստեղծված է DuckDB-ից `make docs` հրամանով․ ձեռքով մի խմբագրեք։",
           "headers": ["ֆայլ", "տարի", "լեզու", "ձևաչափ", "տեսակ", "մշակման կարգավիճակ", "չափ, ԿԲ", "անվանում", "արխիվի անդամ"],
           "summary": "Ցանկը ներառում է ուղղակի ներբեռնումներն ու արխիվներից բացված ֆայլերը։ Պաշտոնական հրապարակումը բացելու համար ընտրեք աղբյուրի URL-ը։"},
    "ru": {"inventory": "Инвентарь источников", "coverage": "Полнота коллекции", "generated": "Создано из DuckDB командой `make docs`; не редактировать вручную.",
           "headers": ["файл", "год", "язык", "формат", "тип", "статус разбора", "размер, КиБ", "название", "член архива"],
           "summary": "Инвентарь включает прямые загрузки и извлечённые вложения. Ссылка ведёт на официальную публикацию."},
}


def md(value) -> str:
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def row(values) -> str:
    return "| " + " | ".join(md(value) for value in values) + " |"


def write_inventory(connection) -> None:
    records = connection.execute("""
        SELECT file_id, budget_year, source_lang, ext, family, parse_status,
               round(size_bytes / 1024.0), title_hy, title_en, title_ru, url, archive_path
        FROM v_source_file ORDER BY budget_year NULLS LAST, family, file_id, archive_path
    """).fetchall()
    for lang, text in TEXT.items():
        lines = [f"# {text['inventory']}", "", text["generated"], "", text["summary"], "", row(text["headers"]), "|" + "---|" * len(text["headers"])]
        for file_id, year, source_lang, ext, family, status, kb, hy, en, ru, url, archive_path in records:
            title = {"hy": hy, "en": en, "ru": ru}[lang]
            lines.append(row([f"[{file_id}](<{url}>)", year, source_lang, ext, family, status, kb, title, archive_path]))
        path = config.DOCS_DIR / lang / "inventory.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_coverage(connection) -> None:
    records = connection.execute("""
        SELECT budget_year, count(*) FILTER (archive_depth = 0) AS direct_files,
               count(*) FILTER (archive_depth > 0) AS members,
               sum(n_tables) AS tables, sum(numeric_cells) AS observations,
               sum(n_text_blocks) AS text_blocks
        FROM v_source_file GROUP BY budget_year ORDER BY budget_year NULLS LAST
    """).fetchall()
    headers = {
        "en": ["budget year", "direct files", "archive members", "tables", "numeric observations", "text blocks"],
        "hy": ["բյուջեի տարի", "ուղղակի ֆայլեր", "արխիվի անդամներ", "աղյուսակներ", "թվային դիտարկումներ", "տեքստային բլոկներ"],
        "ru": ["год бюджета", "прямые файлы", "члены архивов", "таблицы", "числовые наблюдения", "текстовые блоки"],
    }
    for lang, text in TEXT.items():
        lines = [f"# {text['coverage']}", "", text["generated"], "", row(headers[lang]), "|" + "---|" * len(headers[lang])]
        lines.extend(row(record) for record in records)
        (config.DOCS_DIR / lang / "coverage.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_dictionary(connection) -> None:
    objects = connection.execute("""
        SELECT table_name, 'table', comment FROM duckdb_tables() WHERE schema_name = 'main'
        UNION ALL SELECT view_name, 'view', comment FROM duckdb_views() WHERE schema_name = 'main' AND NOT internal
        ORDER BY 1
    """).fetchall()
    columns = connection.execute("""
        SELECT table_name, column_name, data_type, comment FROM duckdb_columns()
        WHERE schema_name = 'main' ORDER BY table_name, column_index
    """).fetchall()
    by_object = {}
    for table, name, data_type, comment in columns:
        by_object.setdefault(table, []).append((name, data_type, comment))
    lines = ["# Data dictionary", "", "Generated from DuckDB catalog comments by `make docs`; do not edit manually.", "",
             "Localized overviews are available in [English](en/database.md), [Armenian](hy/database.md) and [Russian](ru/database.md).", ""]
    for name, kind, comment in objects:
        count = connection.execute(f'SELECT count(*) FROM "{name}"').fetchone()[0]
        lines.extend([f"## `{name}` ({kind}, {count:,} rows)", "", md(comment) or "No description.", "", "| column | type | description |", "|---|---|---|"])
        for column, data_type, column_comment in by_object.get(name, []):
            lines.append(row([f"`{column}`", data_type, column_comment]))
        lines.append("")
    (config.DOCS_DIR / "data_dictionary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def generate() -> dict:
    if not config.DUCKDB_PATH.exists():
        raise FileNotFoundError("Build the database first")
    connection = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    write_inventory(connection)
    write_coverage(connection)
    write_dictionary(connection)
    connection.close()
    return {"documentation": "generated", "languages": list(TEXT)}
