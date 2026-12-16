# Data dictionary

Generated from DuckDB catalog comments by `make docs`; do not edit manually.

Localized overviews are available in [English](en/database.md), [Armenian](hy/database.md) and [Russian](ru/database.md).

## `budget_observation` (table, 5,544,451 rows)

Generic long-format numeric observations. One row corresponds to one numeric data cell of a raw_cell grid; classification codes, column numbering and year headers are not observations.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR | Source file (meta_file); with table_index, row_num and col_num it identifies the raw_cell. |
| `table_index` | INTEGER |  |
| `row_num` | INTEGER |  |
| `col_num` | INTEGER |  |
| `budget_year` | INTEGER | Year of the budget publication containing the file; not necessarily the year named by a particular column. |
| `is_draft` | BOOLEAN | The publication context marks the file as a draft. |
| `reference_year` | INTEGER | Year named in the column header band (period_source = column) or, for columns without a year, the single year of the table title (period_source = table). Row labels are never used. Year ranges such as 2025-2027 are not resolved. |
| `period_type` | VARCHAR | year, half_year, quarter, month, ytd or unknown, from the column header (quarters, half-years, n months, month names, year words); a table-title year gives year. |
| `reference_month` | INTEGER | Calendar month, last month of a half-year or of a year-to-date period; NULL otherwise. |
| `reference_quarter` | INTEGER | Quarter number, or the quarter containing the last month of a half-year or year-to-date period; NULL otherwise. |
| `period_source` | VARCHAR | column when reference_year comes from the column header, table when it comes from the table title, NULL when unknown. |
| `value_basis` | VARCHAR | What the column measures, from its header: actual, approved, revised, draft, forecast, ratio (growth, change or percent of another column) or share; NULL when the header does not say. |
| `row_text_id` | VARCHAR | Label of the row itself (text cells left of the value, without classification codes and section headings); see translation. |
| `section_text_id` | VARCHAR | Nearest preceding section heading inside the data area (a text row without values), reset by every new classification code; connectors such as "including" are skipped. |
| `column_text_id` | VARCHAR | Column header path from the header band, without annex numbers, unit statements and connectors; see translation. |
| `row_code` | VARCHAR | Classification code printed on this row (deepest level when several code columns are filled); NULL for rows that only inherit codes, such as implementer or economic-item breakdowns. |
| `row_code_path` | VARCHAR | Inherited hierarchy of classification codes, outermost first, separated by /, e.g. 01/01/01/1001/11001 (section/group/class/program/measure). |
| `row_code_level` | VARCHAR | Header of the code column (or inline label) of row_code, e.g. Միջոցառում. |
| `unit_code` | VARCHAR | Unit from the column header, otherwise from a unit column or a trailing unit in the row label ("... (thousand AMD)"), otherwise the table unit (meta_table.table_unit, not applied to quantity columns or rows such as "number of"); percent when the column header or the cell says %. |
| `value_kind` | VARCHAR | amount (monetary unit), percentage, code (column headed as a code that was not recognized as a code column), year or number. |
| `value` | DOUBLE | Published number, never rescaled. |
| `value_amd` | DOUBLE | value multiplied by the published AMD unit multiplier; NULL for percentages, ratios and unknown units. |
| `is_total` | BOOLEAN | Row label contains a total word (ընդամենը, итого, всего, total). |
| `is_duplicate` | BOOLEAN | The table or file repeats a canonical one (see meta_table.duplicate_of_file_id, meta_file.duplicate_of_file_id); filter it out before aggregating. |

## `dim_unit` (table, 13 rows)

Units detected in table titles, headers and row labels. value is never silently scaled; value_amd is a separate derived column.

| column | type | description |
|---|---|---|
| `unit_code` | VARCHAR |  |
| `name_hy` | VARCHAR |  |
| `name_en` | VARCHAR |  |
| `name_ru` | VARCHAR |  |
| `multiplier_to_amd` | DOUBLE |  |
| `is_percent` | BOOLEAN |  |

## `meta_file` (table, 2,136 rows)

Downloaded files and every extracted archive member with provenance, checksums, language and parsing status.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR |  |
| `parent_file_id` | VARCHAR |  |
| `root_file_id` | VARCHAR |  |
| `url` | VARCHAR | Source URL of the root download; archive_path identifies an extracted member. |
| `original_filename` | VARCHAR |  |
| `ext` | VARCHAR |  |
| `archive_path` | VARCHAR |  |
| `archive_depth` | INTEGER |  |
| `size_bytes` | BIGINT |  |
| `sha256` | VARCHAR |  |
| `downloaded_at` | TIMESTAMP WITH TIME ZONE |  |
| `local_path` | VARCHAR |  |
| `acquisition_status` | VARCHAR |  |
| `acquisition_error` | VARCHAR |  |
| `extraction_status` | VARCHAR |  |
| `file_kind` | VARCHAR |  |
| `source_lang` | VARCHAR |  |
| `parse_status` | VARCHAR |  |
| `parse_error` | VARCHAR |  |
| `n_tables` | INTEGER |  |
| `n_text_blocks` | INTEGER |  |
| `numeric_cells` | INTEGER |  |
| `duplicate_of_file_id` | VARCHAR | Canonical file with byte-identical content (earliest budget year, then shallowest archive level); NULL for canonical and unique files. |

## `meta_file_context` (table, 137 rows)

Budget years and draft/final status of root downloads, independent of the link language.

| column | type | description |
|---|---|---|
| `context_id` | VARCHAR |  |
| `file_id` | VARCHAR |  |
| `budget_year` | INTEGER |  |
| `is_draft` | BOOLEAN |  |

## `meta_file_title` (table, 412 rows)

Official link titles by website language; one file can have several titles in a language.

| column | type | description |
|---|---|---|
| `title_id` | VARCHAR |  |
| `file_id` | VARCHAR |  |
| `page_id` | VARCHAR |  |
| `lang` | VARCHAR |  |
| `title` | VARCHAR |  |
| `is_official` | BOOLEAN |  |

## `meta_language` (table, 3 rows)

The three languages of the consolidated database.

| column | type | description |
|---|---|---|
| `lang` | VARCHAR |  |
| `name_hy` | VARCHAR |  |
| `name_en` | VARCHAR |  |
| `name_ru` | VARCHAR |  |

## `meta_page` (table, 44 rows)

Archived Armenian, Russian and English catalogue and annual budget pages.

| column | type | description |
|---|---|---|
| `page_id` | VARCHAR |  |
| `lang` | VARCHAR |  |
| `url` | VARCHAR |  |
| `parent_page_id` | VARCHAR |  |
| `title` | VARCHAR |  |
| `budget_year` | INTEGER |  |
| `is_draft` | BOOLEAN |  |
| `fetched_at` | TIMESTAMP WITH TIME ZONE |  |
| `sha256` | VARCHAR |  |
| `local_path` | VARCHAR |  |

## `meta_source_link` (table, 276 rows)

Every content-area source link. Repeated links to one URL retain their page, language and official title.

| column | type | description |
|---|---|---|
| `link_id` | VARCHAR |  |
| `page_id` | VARCHAR |  |
| `file_id` | VARCHAR |  |
| `link_order` | INTEGER |  |
| `title` | VARCHAR |  |
| `family` | VARCHAR |  |

## `meta_table` (table, 25,824 rows)

Worksheets and tables extracted from XLSX, XLS, DOCX, CSV and PDF files.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR |  |
| `table_index` | INTEGER |  |
| `table_name` | VARCHAR | Worksheet name, or a generated name such as Table 2 for DOCX and Page 3, table 1 or Pages 4-22, table 1 for PDF (a PDF table continued on following pages is one table). |
| `source_kind` | VARCHAR |  |
| `source_location` | VARCHAR | Location in the source file: sheet:<name>, table:<n>, slide:<n>;table:<n>, or page:<first>[-<last>];table:<n> for PDF, where table:<n> counts the ruled tables of the first page. |
| `n_rows` | INTEGER |  |
| `n_cols` | INTEGER |  |
| `n_cells` | INTEGER |  |
| `numeric_cells` | INTEGER | Number of observations derived from the table (numeric data cells, excluding codes, column numbering and year headers). |
| `parse_status` | VARCHAR |  |
| `table_title` | VARCHAR | Title text above the column header band, without annex numbers and unit statements. |
| `data_start_row` | INTEGER | First row that contains numeric data; rows above it are the title and the column header band. |
| `code_columns` | VARCHAR | Columns recognized as classification codes, as column=header; their values become row codes instead of observations. |
| `table_unit` | VARCHAR | Unit of the amounts of the table: stated above the header band, otherwise, for PDF, the only monetary unit named in a column header (e.g. a total column "thousand drams"), otherwise, for PDF, the unit of the preceding table of the file when this one has no title of its own or the same title. Percent and quantity columns keep their own units. |
| `table_year` | INTEGER | Year named in the table title (the budget year when the title names several years including it), or, for PDF, that of the preceding table when this one continues it; used as reference_year of columns that name no year (period_source = table). |
| `duplicate_of_file_id` | VARCHAR | File of the canonical table with the identical sequence of at least 10 values (at least 3 distinct); NULL for canonical and unique tables. |
| `duplicate_of_table_index` | INTEGER | Table index of the canonical duplicate table. |

## `qc_summary` (table, 16 rows)

Collection coverage, parsing and translation checks executed during every build.

| column | type | description |
|---|---|---|
| `check_name` | VARCHAR |  |
| `status` | VARCHAR |  |
| `details` | VARCHAR |  |

## `raw_cell` (table, 9,605,636 rows)

Lossless non-empty source cells, including formula text and original coordinates. Numbers are also retained as formatted text when available.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR |  |
| `table_index` | INTEGER |  |
| `row_num` | INTEGER |  |
| `col_num` | INTEGER |  |
| `cell_ref` | VARCHAR |  |
| `value_text` | VARCHAR | Textual source value; for dates and numbers it can contain the source representation without changing value_number. |
| `value_text_normalized` | VARCHAR |  |
| `value_number` | DOUBLE |  |
| `value_bool` | BOOLEAN |  |
| `formula` | VARCHAR |  |

## `text_block` (table, 116,176 rows)

Paragraphs, page text and narrative table-cell text in reading order. source_location identifies the original page or paragraph. normalized_text contains reversible ArmSCII-8 repair when needed.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR |  |
| `block_index` | INTEGER |  |
| `source_kind` | VARCHAR |  |
| `source_location` | VARCHAR |  |
| `text_id` | VARCHAR |  |
| `source_lang` | VARCHAR |  |
| `source_text` | VARCHAR | Text exactly as extracted, including legacy ArmSCII-8 byte-to-Latin-1 mappings. |
| `normalized_text` | VARCHAR | Unicode Armenian after detected ArmSCII-8 conversion; NULL when no conversion was needed. |

## `translation` (table, 134,796 rows)

Persistent translation memory for significant labels and headings. is_core selects document titles, table names and frequently used indicators for the required trilingual dictionary; other labels retain source-text fallbacks. Machine translations are explicitly marked and are not human-reviewed.

| column | type | description |
|---|---|---|
| `text_id` | VARCHAR |  |
| `source_lang` | VARCHAR |  |
| `source_text` | VARCHAR |  |
| `hy` | VARCHAR |  |
| `en` | VARCHAR |  |
| `ru` | VARCHAR |  |
| `method` | VARCHAR |  |
| `reviewed` | BOOLEAN |  |
| `is_core` | BOOLEAN | Required dictionary entry: a document title, table name, or row/column label used by at least 100 numeric observations. |

## `v_budget_observation` (view, 5,544,451 rows)

Numeric observations enriched with trilingual row, section and column labels, table titles, units and source lineage. Filter NOT is_duplicate before aggregating.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR |  |
| `table_index` | INTEGER |  |
| `row_num` | INTEGER |  |
| `col_num` | INTEGER |  |
| `budget_year` | INTEGER |  |
| `is_draft` | BOOLEAN |  |
| `reference_year` | INTEGER |  |
| `period_type` | VARCHAR |  |
| `reference_month` | INTEGER |  |
| `reference_quarter` | INTEGER |  |
| `period_source` | VARCHAR |  |
| `value_basis` | VARCHAR |  |
| `row_text_id` | VARCHAR |  |
| `section_text_id` | VARCHAR |  |
| `column_text_id` | VARCHAR |  |
| `row_code` | VARCHAR |  |
| `row_code_path` | VARCHAR |  |
| `row_code_level` | VARCHAR |  |
| `unit_code` | VARCHAR |  |
| `value_kind` | VARCHAR |  |
| `value` | DOUBLE |  |
| `value_amd` | DOUBLE |  |
| `is_total` | BOOLEAN |  |
| `is_duplicate` | BOOLEAN |  |
| `original_filename` | VARCHAR |  |
| `archive_path` | VARCHAR |  |
| `url` | VARCHAR |  |
| `local_path` | VARCHAR |  |
| `family` | VARCHAR |  |
| `table_title` | VARCHAR |  |
| `row_source_lang` | VARCHAR |  |
| `row_label_original` | VARCHAR |  |
| `row_label_hy` | VARCHAR |  |
| `row_label_en` | VARCHAR |  |
| `row_label_ru` | VARCHAR |  |
| `row_is_core` | BOOLEAN |  |
| `section_label_original` | VARCHAR |  |
| `section_label_hy` | VARCHAR |  |
| `section_label_en` | VARCHAR |  |
| `section_label_ru` | VARCHAR |  |
| `column_source_lang` | VARCHAR |  |
| `column_label_original` | VARCHAR |  |
| `column_label_hy` | VARCHAR |  |
| `column_label_en` | VARCHAR |  |
| `column_label_ru` | VARCHAR |  |
| `column_is_core` | BOOLEAN |  |
| `unit_hy` | VARCHAR |  |
| `unit_en` | VARCHAR |  |
| `unit_ru` | VARCHAR |  |
| `multiplier_to_amd` | DOUBLE |  |

## `v_source_file` (view, 2,136 rows)

Unified inventory of direct downloads and archive members with inherited budget context and official titles.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR |  |
| `parent_file_id` | VARCHAR |  |
| `root_file_id` | VARCHAR |  |
| `archive_path` | VARCHAR |  |
| `archive_depth` | INTEGER |  |
| `budget_year` | INTEGER |  |
| `budget_years` | VARCHAR |  |
| `is_draft` | BOOLEAN |  |
| `title_hy` | VARCHAR |  |
| `title_en` | VARCHAR |  |
| `title_ru` | VARCHAR |  |
| `family` | VARCHAR |  |
| `website_languages` | VARCHAR |  |
| `original_filename` | VARCHAR |  |
| `ext` | VARCHAR |  |
| `file_kind` | VARCHAR |  |
| `source_lang` | VARCHAR |  |
| `size_bytes` | BIGINT |  |
| `sha256` | VARCHAR |  |
| `url` | VARCHAR |  |
| `local_path` | VARCHAR |  |
| `acquisition_status` | VARCHAR |  |
| `acquisition_error` | VARCHAR |  |
| `extraction_status` | VARCHAR |  |
| `parse_status` | VARCHAR |  |
| `parse_error` | VARCHAR |  |
| `n_tables` | INTEGER |  |
| `n_text_blocks` | INTEGER |  |
| `numeric_cells` | INTEGER |  |

## `v_text_block` (view, 116,176 rows)

Source text with lineage. Translations exist only for selected significant short blocks; long narrative remains in the source language.

| column | type | description |
|---|---|---|
| `file_id` | VARCHAR |  |
| `block_index` | INTEGER |  |
| `source_kind` | VARCHAR |  |
| `source_location` | VARCHAR |  |
| `source_lang` | VARCHAR |  |
| `source_text` | VARCHAR |  |
| `normalized_text` | VARCHAR |  |
| `text` | VARCHAR |  |
| `hy` | VARCHAR |  |
| `en` | VARCHAR |  |
| `ru` | VARCHAR |  |
| `method` | VARCHAR |  |
| `reviewed` | BOOLEAN |  |
| `is_core` | BOOLEAN |  |
| `budget_year` | INTEGER |  |
| `is_draft` | BOOLEAN |  |
| `original_filename` | VARCHAR |  |
| `archive_path` | VARCHAR |  |
| `url` | VARCHAR |  |
| `local_path` | VARCHAR |  |
| `family` | VARCHAR |  |

