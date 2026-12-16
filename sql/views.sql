CREATE OR REPLACE VIEW v_source_file AS
WITH titles AS (
    SELECT file_id,
           string_agg(DISTINCT title, ' | ' ORDER BY title) FILTER (lang = 'hy') AS title_hy,
           string_agg(DISTINCT title, ' | ' ORDER BY title) FILTER (lang = 'en') AS title_en,
           string_agg(DISTINCT title, ' | ' ORDER BY title) FILTER (lang = 'ru') AS title_ru
    FROM meta_file_title GROUP BY file_id
), contexts AS (
    SELECT file_id, min(budget_year) AS budget_year, bool_or(is_draft) AS is_draft,
           string_agg(DISTINCT budget_year::VARCHAR, ', ' ORDER BY budget_year::VARCHAR) AS budget_years
    FROM meta_file_context GROUP BY file_id
), links AS (
    SELECT file_id, min(family) FILTER (lang = 'hy') AS hy_family, min(family) AS family,
           string_agg(DISTINCT lang ORDER BY lang) AS website_languages
    FROM meta_source_link JOIN meta_page USING (page_id) GROUP BY file_id
)
SELECT f.file_id, f.parent_file_id, f.root_file_id, f.archive_path, f.archive_depth,
       coalesce(c.budget_year, rc.budget_year) AS budget_year,
       coalesce(c.budget_years, rc.budget_years) AS budget_years,
       coalesce(c.is_draft, rc.is_draft, false) AS is_draft,
       coalesce(t.title_hy, rt.title_hy, f.original_filename) AS title_hy,
       coalesce(t.title_en, rt.title_en, t.title_hy, rt.title_hy, f.original_filename) AS title_en,
       coalesce(t.title_ru, rt.title_ru, t.title_hy, rt.title_hy, f.original_filename) AS title_ru,
       coalesce(l.hy_family, l.family, rl.hy_family, rl.family, 'other') AS family,
       coalesce(l.website_languages, rl.website_languages) AS website_languages,
       f.original_filename, f.ext, f.file_kind, f.source_lang, f.size_bytes, f.sha256,
       f.url, f.local_path, f.acquisition_status, f.acquisition_error, f.extraction_status,
       f.parse_status, f.parse_error, f.n_tables, f.n_text_blocks, f.numeric_cells
FROM meta_file f
LEFT JOIN titles t ON t.file_id = f.file_id
LEFT JOIN contexts c ON c.file_id = f.file_id
LEFT JOIN links l ON l.file_id = f.file_id
LEFT JOIN titles rt ON rt.file_id = f.root_file_id
LEFT JOIN contexts rc ON rc.file_id = f.root_file_id
LEFT JOIN links rl ON rl.file_id = f.root_file_id;
COMMENT ON VIEW v_source_file IS 'Unified inventory of direct downloads and archive members with inherited budget context and official titles.';

CREATE OR REPLACE VIEW v_budget_observation AS
SELECT o.*, f.original_filename, f.archive_path, f.url, f.local_path, f.family, mt.table_title,
       r.source_lang AS row_source_lang, r.source_text AS row_label_original,
       coalesce(r.hy, r.source_text) AS row_label_hy,
       coalesce(r.en, r.source_text) AS row_label_en,
       coalesce(r.ru, r.source_text) AS row_label_ru,
       r.is_core AS row_is_core,
       s.source_text AS section_label_original,
       coalesce(s.hy, s.source_text) AS section_label_hy,
       coalesce(s.en, s.source_text) AS section_label_en,
       coalesce(s.ru, s.source_text) AS section_label_ru,
       c.source_lang AS column_source_lang, c.source_text AS column_label_original,
       coalesce(c.hy, c.source_text) AS column_label_hy,
       coalesce(c.en, c.source_text) AS column_label_en,
       coalesce(c.ru, c.source_text) AS column_label_ru,
       c.is_core AS column_is_core,
       u.name_hy AS unit_hy, u.name_en AS unit_en, u.name_ru AS unit_ru,
       u.multiplier_to_amd
FROM budget_observation o
JOIN v_source_file f USING (file_id)
LEFT JOIN meta_table mt USING (file_id, table_index)
LEFT JOIN translation r ON r.text_id = o.row_text_id
LEFT JOIN translation s ON s.text_id = o.section_text_id
LEFT JOIN translation c ON c.text_id = o.column_text_id
LEFT JOIN dim_unit u USING (unit_code);
COMMENT ON VIEW v_budget_observation IS 'Numeric observations enriched with trilingual row, section and column labels, table titles, units and source lineage. Filter NOT is_duplicate before aggregating.';

CREATE OR REPLACE VIEW v_text_block AS
SELECT b.file_id, b.block_index, b.source_kind, b.source_location,
       b.source_lang, b.source_text, b.normalized_text,
       coalesce(b.normalized_text, b.source_text) AS text,
       CASE WHEN b.text_id IS NULL THEN NULL ELSE coalesce(t.hy, text) END AS hy,
       CASE WHEN b.text_id IS NULL THEN NULL ELSE coalesce(t.en, text) END AS en,
       CASE WHEN b.text_id IS NULL THEN NULL ELSE coalesce(t.ru, text) END AS ru,
       t.method, t.reviewed, t.is_core,
       f.budget_year, f.is_draft, f.original_filename, f.archive_path, f.url, f.local_path, f.family
FROM text_block b
LEFT JOIN translation t USING (text_id)
JOIN v_source_file f USING (file_id);
COMMENT ON VIEW v_text_block IS 'Source text with lineage. Translations exist only for selected significant short blocks; long narrative remains in the source language.';
