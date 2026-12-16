INSERT INTO qc_summary
SELECT 'source_downloads', CASE WHEN count(*) FILTER (archive_depth = 0 AND acquisition_status = 'failed') = 0 THEN 'PASS' ELSE 'WARN' END,
       (count(*) FILTER (archive_depth = 0))::VARCHAR || ' direct files; ' || (count(*) FILTER (archive_depth = 0 AND acquisition_status = 'failed'))::VARCHAR || ' failed'
FROM meta_file
UNION ALL
SELECT 'archive_extraction', CASE WHEN count(*) FILTER (extraction_status = 'failed') = 0 THEN 'PASS' ELSE 'WARN' END,
       (count(*) FILTER (extraction_status IS NOT NULL))::VARCHAR || ' archives; ' || (count(*) FILTER (extraction_status = 'failed'))::VARCHAR || ' failed'
FROM meta_file
UNION ALL
SELECT 'parsed_documents', CASE WHEN count(*) FILTER (parse_status IN ('failed', 'no_text')) = 0 THEN 'PASS' ELSE 'WARN' END,
       (count(*) FILTER (parse_status IN ('parsed', 'parsed_with_repair')))::VARCHAR || ' parsed; ' || (count(*) FILTER (parse_status = 'parsed_with_repair'))::VARCHAR || ' repaired; ' ||
       (count(*) FILTER (parse_status = 'no_text'))::VARCHAR || ' need OCR; ' || (count(*) FILTER (parse_status = 'unsupported'))::VARCHAR || ' unsupported; ' ||
       (count(*) FILTER (parse_status = 'office_lock'))::VARCHAR || ' Office locks; ' || (count(*) FILTER (parse_status = 'failed'))::VARCHAR || ' failed'
FROM meta_file WHERE archive_depth > 0 OR ext NOT IN ('zip', 'rar', '7z')
UNION ALL
SELECT 'empty_documents', CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'WARN' END, count(*)::VARCHAR || ' readable files with no tables or text'
FROM meta_file WHERE parse_status = 'parsed' AND n_tables = 0 AND n_text_blocks = 0
UNION ALL
SELECT 'unknown_document_language', 'PASS', count(*)::VARCHAR || ' parsed files with undetermined language'
FROM meta_file WHERE parse_status IN ('parsed', 'parsed_with_repair') AND source_lang = 'und'
UNION ALL
SELECT 'unknown_units', 'PASS', count(*)::VARCHAR || ' observations without a reliable unit'
FROM budget_observation WHERE unit_code = 'unknown'
UNION ALL
SELECT 'multiple_budget_contexts', 'PASS', count(*)::VARCHAR || ' root files linked to multiple budget years'
FROM (SELECT file_id FROM meta_file_context GROUP BY file_id HAVING count(*) > 1) AS multiple_contexts
UNION ALL
SELECT 'classification_codes', 'PASS',
       (SELECT count(*) FROM meta_table WHERE code_columns IS NOT NULL)::VARCHAR || ' tables with code columns; ' ||
       count(*) FILTER (row_code_path IS NOT NULL)::VARCHAR || ' observations with a code path; ' ||
       count(*) FILTER (row_code IS NOT NULL)::VARCHAR || ' on rows carrying their own code'
FROM budget_observation
UNION ALL
SELECT 'reference_periods', 'PASS',
       count(*) FILTER (reference_year IS NOT NULL)::VARCHAR || ' observations with a reference year (' ||
       count(*) FILTER (period_source = 'column')::VARCHAR || ' from column headers, ' ||
       count(*) FILTER (period_source = 'table')::VARCHAR || ' from table titles); ' ||
       count(*) FILTER (value_basis IS NOT NULL)::VARCHAR || ' with a value basis'
FROM budget_observation
UNION ALL
SELECT 'duplicates', 'PASS',
       (SELECT count(*) FROM meta_file WHERE duplicate_of_file_id IS NOT NULL)::VARCHAR || ' duplicate files; ' ||
       (SELECT count(*) FROM meta_table WHERE duplicate_of_file_id IS NOT NULL)::VARCHAR || ' duplicate tables; ' ||
       count(*) FILTER (is_duplicate)::VARCHAR || ' observations flagged is_duplicate'
FROM budget_observation
UNION ALL
SELECT 'raw_cells', 'PASS', count(*)::VARCHAR || ' cells' FROM raw_cell
UNION ALL
SELECT 'budget_observations', 'PASS', count(*)::VARCHAR || ' numeric observations' FROM budget_observation
UNION ALL
SELECT 'text_blocks', 'PASS', count(*)::VARCHAR || ' text blocks' FROM text_block
UNION ALL
SELECT 'translation_coverage', CASE WHEN count(*) FILTER (is_core AND (hy IS NULL OR en IS NULL OR ru IS NULL)) = 0 THEN 'PASS' ELSE 'WARN' END,
       count(*) FILTER (is_core)::VARCHAR || ' core labels; ' || (count(*) FILTER (is_core AND (hy IS NULL OR en IS NULL OR ru IS NULL)))::VARCHAR || ' incomplete; ' ||
       count(*) FILTER (NOT is_core)::VARCHAR || ' additional labels use available translations or source-text fallback'
FROM translation
UNION ALL
SELECT 'armscii_encoding_repair', 'PASS',
       (SELECT count(*) FROM raw_cell WHERE value_text_normalized IS NOT NULL)::VARCHAR || ' cells; ' ||
       (SELECT count(*) FROM text_block WHERE normalized_text IS NOT NULL)::VARCHAR || ' text blocks converted to Unicode with originals retained'
UNION ALL
SELECT 'observation_lineage', CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'ERROR' END,
       count(*)::VARCHAR || ' observations without raw cells'
FROM budget_observation o LEFT JOIN raw_cell r USING (file_id, table_index, row_num, col_num) WHERE r.file_id IS NULL;
