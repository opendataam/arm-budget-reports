CREATE TABLE meta_language (
    lang VARCHAR PRIMARY KEY,
    name_hy VARCHAR NOT NULL,
    name_en VARCHAR NOT NULL,
    name_ru VARCHAR NOT NULL
);
COMMENT ON TABLE meta_language IS 'The three languages of the consolidated database.';

CREATE TABLE meta_page (
    page_id VARCHAR PRIMARY KEY,
    lang VARCHAR NOT NULL,
    url VARCHAR NOT NULL,
    parent_page_id VARCHAR,
    title VARCHAR,
    budget_year INTEGER,
    is_draft BOOLEAN NOT NULL,
    fetched_at TIMESTAMPTZ NOT NULL,
    sha256 VARCHAR NOT NULL,
    local_path VARCHAR NOT NULL
);
COMMENT ON TABLE meta_page IS 'Archived Armenian, Russian and English catalogue and annual budget pages.';

CREATE TABLE meta_source_link (
    link_id VARCHAR PRIMARY KEY,
    page_id VARCHAR NOT NULL,
    file_id VARCHAR NOT NULL,
    link_order INTEGER NOT NULL,
    title VARCHAR,
    family VARCHAR NOT NULL
);
COMMENT ON TABLE meta_source_link IS 'Every content-area source link. Repeated links to one URL retain their page, language and official title.';

CREATE TABLE meta_file (
    file_id VARCHAR PRIMARY KEY,
    parent_file_id VARCHAR,
    root_file_id VARCHAR NOT NULL,
    url VARCHAR NOT NULL,
    original_filename VARCHAR NOT NULL,
    ext VARCHAR NOT NULL,
    archive_path VARCHAR,
    archive_depth INTEGER NOT NULL DEFAULT 0,
    size_bytes BIGINT,
    sha256 VARCHAR,
    downloaded_at TIMESTAMPTZ,
    local_path VARCHAR NOT NULL,
    acquisition_status VARCHAR NOT NULL,
    acquisition_error VARCHAR,
    extraction_status VARCHAR,
    file_kind VARCHAR,
    source_lang VARCHAR,
    parse_status VARCHAR,
    parse_error VARCHAR,
    n_tables INTEGER NOT NULL DEFAULT 0,
    n_text_blocks INTEGER NOT NULL DEFAULT 0,
    numeric_cells INTEGER NOT NULL DEFAULT 0,
    duplicate_of_file_id VARCHAR
);
COMMENT ON TABLE meta_file IS 'Downloaded files and every extracted archive member with provenance, checksums, language and parsing status.';
COMMENT ON COLUMN meta_file.url IS 'Source URL of the root download; archive_path identifies an extracted member.';
COMMENT ON COLUMN meta_file.duplicate_of_file_id IS 'Canonical file with byte-identical content (earliest budget year, then shallowest archive level); NULL for canonical and unique files.';

CREATE TABLE meta_file_title (
    title_id VARCHAR PRIMARY KEY,
    file_id VARCHAR NOT NULL,
    page_id VARCHAR,
    lang VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    is_official BOOLEAN NOT NULL DEFAULT TRUE
);
COMMENT ON TABLE meta_file_title IS 'Official link titles by website language; one file can have several titles in a language.';

CREATE TABLE meta_file_context (
    context_id VARCHAR PRIMARY KEY,
    file_id VARCHAR NOT NULL,
    budget_year INTEGER,
    is_draft BOOLEAN NOT NULL
);
COMMENT ON TABLE meta_file_context IS 'Budget years and draft/final status of root downloads, independent of the link language.';

CREATE TABLE meta_table (
    file_id VARCHAR NOT NULL,
    table_index INTEGER NOT NULL,
    table_name VARCHAR,
    source_kind VARCHAR NOT NULL,
    source_location VARCHAR,
    n_rows INTEGER NOT NULL,
    n_cols INTEGER NOT NULL,
    n_cells INTEGER NOT NULL,
    numeric_cells INTEGER NOT NULL,
    parse_status VARCHAR NOT NULL,
    table_title VARCHAR,
    data_start_row INTEGER,
    code_columns VARCHAR,
    table_unit VARCHAR,
    table_year INTEGER,
    duplicate_of_file_id VARCHAR,
    duplicate_of_table_index INTEGER,
    PRIMARY KEY (file_id, table_index)
);
COMMENT ON TABLE meta_table IS 'Worksheets and tables extracted from XLSX, XLS, DOCX, CSV and PDF files.';
COMMENT ON COLUMN meta_table.table_name IS 'Worksheet name, or a generated name such as Table 2 for DOCX and Page 3, table 1 or Pages 4-22, table 1 for PDF (a PDF table continued on following pages is one table).';
COMMENT ON COLUMN meta_table.source_location IS 'Location in the source file: sheet:<name>, table:<n>, slide:<n>;table:<n>, or page:<first>[-<last>];table:<n> for PDF, where table:<n> counts the ruled tables of the first page.';
COMMENT ON COLUMN meta_table.numeric_cells IS 'Number of observations derived from the table (numeric data cells, excluding codes, column numbering and year headers).';
COMMENT ON COLUMN meta_table.table_title IS 'Title text above the column header band, without annex numbers and unit statements.';
COMMENT ON COLUMN meta_table.data_start_row IS 'First row that contains numeric data; rows above it are the title and the column header band.';
COMMENT ON COLUMN meta_table.code_columns IS 'Columns recognized as classification codes, as column=header; their values become row codes instead of observations.';
COMMENT ON COLUMN meta_table.table_unit IS 'Unit of the amounts of the table: stated above the header band, otherwise, for PDF, the only monetary unit named in a column header (e.g. a total column "thousand drams"), otherwise, for PDF, the unit of the preceding table of the file when this one has no title of its own or the same title. Percent and quantity columns keep their own units.';
COMMENT ON COLUMN meta_table.table_year IS 'Year named in the table title (the budget year when the title names several years including it), or, for PDF, that of the preceding table when this one continues it; used as reference_year of columns that name no year (period_source = table).';
COMMENT ON COLUMN meta_table.duplicate_of_file_id IS 'File of the canonical table with the identical sequence of at least 10 values (at least 3 distinct); NULL for canonical and unique tables.';
COMMENT ON COLUMN meta_table.duplicate_of_table_index IS 'Table index of the canonical duplicate table.';

CREATE TABLE raw_cell (
    file_id VARCHAR NOT NULL,
    table_index INTEGER NOT NULL,
    row_num INTEGER NOT NULL,
    col_num INTEGER NOT NULL,
    cell_ref VARCHAR NOT NULL,
    value_text VARCHAR,
    value_text_normalized VARCHAR,
    value_number DOUBLE,
    value_bool BOOLEAN,
    formula VARCHAR,
    PRIMARY KEY (file_id, table_index, row_num, col_num)
);
COMMENT ON TABLE raw_cell IS 'Lossless non-empty source cells, including formula text and original coordinates. Numbers are also retained as formatted text when available.';
COMMENT ON COLUMN raw_cell.value_text IS 'Textual source value; for dates and numbers it can contain the source representation without changing value_number.';

CREATE TABLE text_block (
    file_id VARCHAR NOT NULL,
    block_index INTEGER NOT NULL,
    source_kind VARCHAR NOT NULL,
    source_location VARCHAR NOT NULL,
    text_id VARCHAR,
    source_lang VARCHAR,
    source_text VARCHAR NOT NULL,
    normalized_text VARCHAR,
    PRIMARY KEY (file_id, block_index)
);
COMMENT ON TABLE text_block IS 'Paragraphs, page text and narrative table-cell text in reading order. source_location identifies the original page or paragraph. normalized_text contains reversible ArmSCII-8 repair when needed.';
COMMENT ON COLUMN text_block.source_text IS 'Text exactly as extracted, including legacy ArmSCII-8 byte-to-Latin-1 mappings.';
COMMENT ON COLUMN text_block.normalized_text IS 'Unicode Armenian after detected ArmSCII-8 conversion; NULL when no conversion was needed.';

CREATE TABLE translation (
    text_id VARCHAR PRIMARY KEY,
    source_lang VARCHAR NOT NULL,
    source_text VARCHAR NOT NULL,
    hy VARCHAR,
    en VARCHAR,
    ru VARCHAR,
    method VARCHAR,
    reviewed BOOLEAN NOT NULL DEFAULT FALSE,
    is_core BOOLEAN NOT NULL DEFAULT FALSE,
    UNIQUE (source_lang, source_text)
);
COMMENT ON TABLE translation IS 'Persistent translation memory for significant labels and headings. is_core selects document titles, table names and frequently used indicators for the required trilingual dictionary; other labels retain source-text fallbacks. Machine translations are explicitly marked and are not human-reviewed.';
COMMENT ON COLUMN translation.is_core IS 'Required dictionary entry: a document title, table name, or row/column label used by at least 100 numeric observations.';

CREATE TABLE dim_unit (
    unit_code VARCHAR PRIMARY KEY,
    name_hy VARCHAR NOT NULL,
    name_en VARCHAR NOT NULL,
    name_ru VARCHAR NOT NULL,
    multiplier_to_amd DOUBLE,
    is_percent BOOLEAN NOT NULL DEFAULT FALSE
);
COMMENT ON TABLE dim_unit IS 'Units detected in table titles, headers and row labels. value is never silently scaled; value_amd is a separate derived column.';

CREATE TABLE budget_observation (
    file_id VARCHAR NOT NULL,
    table_index INTEGER NOT NULL,
    row_num INTEGER NOT NULL,
    col_num INTEGER NOT NULL,
    budget_year INTEGER,
    is_draft BOOLEAN NOT NULL DEFAULT FALSE,
    reference_year INTEGER,
    period_type VARCHAR NOT NULL,
    reference_month INTEGER,
    reference_quarter INTEGER,
    period_source VARCHAR,
    value_basis VARCHAR,
    row_text_id VARCHAR,
    section_text_id VARCHAR,
    column_text_id VARCHAR,
    row_code VARCHAR,
    row_code_path VARCHAR,
    row_code_level VARCHAR,
    unit_code VARCHAR NOT NULL,
    value_kind VARCHAR NOT NULL,
    value DOUBLE NOT NULL,
    value_amd DOUBLE,
    is_total BOOLEAN NOT NULL DEFAULT FALSE,
    is_duplicate BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (file_id, table_index, row_num, col_num)
);
COMMENT ON TABLE budget_observation IS 'Generic long-format numeric observations. One row corresponds to one numeric data cell of a raw_cell grid; classification codes, column numbering and year headers are not observations.';
COMMENT ON COLUMN budget_observation.file_id IS 'Source file (meta_file); with table_index, row_num and col_num it identifies the raw_cell.';
COMMENT ON COLUMN budget_observation.budget_year IS 'Year of the budget publication containing the file; not necessarily the year named by a particular column.';
COMMENT ON COLUMN budget_observation.is_draft IS 'The publication context marks the file as a draft.';
COMMENT ON COLUMN budget_observation.reference_year IS 'Year named in the column header band (period_source = column) or, for columns without a year, the single year of the table title (period_source = table). Row labels are never used. Year ranges such as 2025-2027 are not resolved.';
COMMENT ON COLUMN budget_observation.period_type IS 'year, half_year, quarter, month, ytd or unknown, from the column header (quarters, half-years, n months, month names, year words); a table-title year gives year.';
COMMENT ON COLUMN budget_observation.reference_month IS 'Calendar month, last month of a half-year or of a year-to-date period; NULL otherwise.';
COMMENT ON COLUMN budget_observation.reference_quarter IS 'Quarter number, or the quarter containing the last month of a half-year or year-to-date period; NULL otherwise.';
COMMENT ON COLUMN budget_observation.period_source IS 'column when reference_year comes from the column header, table when it comes from the table title, NULL when unknown.';
COMMENT ON COLUMN budget_observation.value_basis IS 'What the column measures, from its header: actual, approved, revised, draft, forecast, ratio (growth, change or percent of another column) or share; NULL when the header does not say.';
COMMENT ON COLUMN budget_observation.row_text_id IS 'Label of the row itself (text cells left of the value, without classification codes and section headings); see translation.';
COMMENT ON COLUMN budget_observation.section_text_id IS 'Nearest preceding section heading inside the data area (a text row without values), reset by every new classification code; connectors such as "including" are skipped.';
COMMENT ON COLUMN budget_observation.column_text_id IS 'Column header path from the header band, without annex numbers, unit statements and connectors; see translation.';
COMMENT ON COLUMN budget_observation.row_code IS 'Classification code printed on this row (deepest level when several code columns are filled); NULL for rows that only inherit codes, such as implementer or economic-item breakdowns.';
COMMENT ON COLUMN budget_observation.row_code_path IS 'Inherited hierarchy of classification codes, outermost first, separated by /, e.g. 01/01/01/1001/11001 (section/group/class/program/measure).';
COMMENT ON COLUMN budget_observation.row_code_level IS 'Header of the code column (or inline label) of row_code, e.g. Միջոցառում.';
COMMENT ON COLUMN budget_observation.unit_code IS 'Unit from the column header, otherwise from a unit column or a trailing unit in the row label ("... (thousand AMD)"), otherwise the table unit (meta_table.table_unit, not applied to quantity columns or rows such as "number of"); percent when the column header or the cell says %.';
COMMENT ON COLUMN budget_observation.value_kind IS 'amount (monetary unit), percentage, code (column headed as a code that was not recognized as a code column), year or number.';
COMMENT ON COLUMN budget_observation.value IS 'Published number, never rescaled.';
COMMENT ON COLUMN budget_observation.value_amd IS 'value multiplied by the published AMD unit multiplier; NULL for percentages, ratios and unknown units.';
COMMENT ON COLUMN budget_observation.is_total IS 'Row label contains a total word (ընդամենը, итого, всего, total).';
COMMENT ON COLUMN budget_observation.is_duplicate IS 'The table or file repeats a canonical one (see meta_table.duplicate_of_file_id, meta_file.duplicate_of_file_id); filter it out before aggregating.';

CREATE TABLE qc_summary (
    check_name VARCHAR PRIMARY KEY,
    status VARCHAR NOT NULL,
    details VARCHAR
);
COMMENT ON TABLE qc_summary IS 'Collection coverage, parsing and translation checks executed during every build.';
