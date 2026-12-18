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
;
INSERT INTO qc_summary
SELECT 'community_tables', 'PASS',
       (SELECT count(*) FROM community_table)::VARCHAR || ' per-community tables (' ||
       (SELECT string_agg(transfer_type || ' ' || n, ', ' ORDER BY transfer_type) FROM (SELECT transfer_type, count(*) AS n FROM community_table GROUP BY 1)) ||
       ') in budget years ' || (SELECT min(budget_year) || '-' || max(budget_year) FROM community_table) || '; ' ||
       (SELECT count(*) FROM dim_community)::VARCHAR || ' communities in ' || (SELECT count(DISTINCT marz_code) FROM dim_community)::VARCHAR || ' marzes; ' ||
       count(*) FILTER (row_role = 'community')::VARCHAR || ' community rows, ' ||
       count(*) FILTER (row_role = 'community' AND label_source <> 'cell')::VARCHAR || ' of them with a repaired PDF label (' ||
       count(*) FILTER (label_source = 'joined')::VARCHAR || ' joined, ' || count(*) FILTER (label_source = 'split')::VARCHAR || ' split, ' ||
       count(*) FILTER (label_source = 'matched')::VARCHAR || ' matched by amount, ' || count(*) FILTER (label_source = 'continued')::VARCHAR || ' continued, ' ||
       count(*) FILTER (label_source = 'detail')::VARCHAR || ' from a programme line)'
FROM community_row
UNION ALL
SELECT 'community_unlabelled_rows', CASE WHEN count(*) = 0 THEN 'PASS' ELSE 'WARN' END,
       count(*)::VARCHAR || ' rows with non-zero amounts inside a marz but without a community name' ||
       coalesce(': ' || string_agg(DISTINCT t.budget_year::VARCHAR || ' ' || t.transfer_type, ', '), '')
FROM community_row r JOIN community_table t USING (file_id, table_index)
WHERE r.row_role = 'unlabelled' AND r.marz_code IS NOT NULL
  AND EXISTS (SELECT 1 FROM budget_observation o WHERE o.file_id = r.file_id AND o.table_index = r.table_index AND o.row_num = r.row_num AND o.value <> 0)
UNION ALL
SELECT 'community_totals', CASE WHEN count(*) FILTER (total_gap > 0) = 0 THEN 'PASS' ELSE 'WARN' END,
       count(*) FILTER (total_gap IS NOT NULL)::VARCHAR || ' files print a grand total; ' ||
       count(*) FILTER (total_gap > 0)::VARCHAR || ' do not add up beyond rounding' ||
       coalesce(': ' || string_agg(budget_year::VARCHAR || ' ' || transfer_type || ' ' || original_filename || ' (' || round(total_gap, 1)::VARCHAR || ')', '; ' ORDER BY budget_year) FILTER (total_gap > 0), '')
FROM (SELECT DISTINCT t.file_id, t.budget_year, t.transfer_type, t.total_gap, f.original_filename
      FROM community_table t JOIN meta_file f USING (file_id) WHERE NOT t.is_report AND NOT t.is_partial AND f.duplicate_of_file_id IS NULL)
UNION ALL
SELECT 'community_annual', CASE WHEN count(*) FILTER (t.total_gap > 0) = 0 THEN 'PASS' ELSE 'WARN' END,
       count(*)::VARCHAR || ' community-years in ' || count(DISTINCT a.budget_year || a.transfer_type)::VARCHAR || ' budget years and transfer types; ' ||
       count(*) FILTER (a.source_spread_amd > 1000)::VARCHAR || ' where another file of the year differs by more than 1,000 AMD; ' ||
       count(*) FILTER (a.unit_inferred)::VARCHAR || ' with the unit inferred; ' ||
       count(*) FILTER (t.total_gap > 0)::VARCHAR || ' taken from a file that does not add up to its printed total'
FROM v_community_transfer_annual a
JOIN (SELECT file_id, max(total_gap) AS total_gap FROM community_table GROUP BY 1) t USING (file_id);
