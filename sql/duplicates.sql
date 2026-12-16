-- Flag repeated publications so that aggregations can keep one copy.
-- Files: byte-identical content (same SHA-256). Canonical copy: earliest budget year, shallowest archive level, file_id.
-- Tables: the same ordered sequence of at least 10 values with at least 3 distinct values. Canonical copy:
-- spreadsheet before DOCX before PDF, Armenian before other languages, earliest budget year, file_id, table_index.

CREATE OR REPLACE TEMP TABLE file_duplicate AS
SELECT file_id,
       first_value(file_id) OVER w AS canonical_file_id,
       row_number() OVER w AS copy_number
FROM meta_file f JOIN v_source_file s USING (file_id)
WHERE f.sha256 IS NOT NULL AND f.parse_status IN ('parsed', 'parsed_with_repair')
WINDOW w AS (PARTITION BY f.sha256 ORDER BY s.budget_year NULLS LAST, f.archive_depth, file_id);

UPDATE meta_file SET duplicate_of_file_id = d.canonical_file_id
FROM file_duplicate d WHERE meta_file.file_id = d.file_id AND d.copy_number > 1;

CREATE OR REPLACE TEMP TABLE table_fingerprint AS
SELECT file_id, table_index, count(*) AS n_values,
       md5(string_agg(value::VARCHAR, ',' ORDER BY row_num, col_num)) AS fingerprint
FROM budget_observation
GROUP BY file_id, table_index
HAVING count(*) >= 10 AND count(DISTINCT value) >= 3;

CREATE OR REPLACE TEMP TABLE table_duplicate AS
SELECT t.file_id, t.table_index,
       first_value(t.file_id) OVER w AS canonical_file_id,
       first_value(t.table_index) OVER w AS canonical_table_index,
       row_number() OVER w AS copy_number
FROM table_fingerprint t
JOIN meta_file f USING (file_id)
JOIN v_source_file s USING (file_id)
WINDOW w AS (
    PARTITION BY t.fingerprint, t.n_values
    ORDER BY CASE WHEN f.ext IN ('xlsx', 'xls', 'csv') THEN 1 WHEN f.ext IN ('docx', 'pptx') THEN 2 WHEN f.ext = 'pdf' THEN 3 ELSE 4 END,
             f.source_lang = 'hy' DESC, s.budget_year NULLS LAST, t.file_id, t.table_index
);

UPDATE meta_table SET duplicate_of_file_id = d.canonical_file_id, duplicate_of_table_index = d.canonical_table_index
FROM table_duplicate d
WHERE meta_table.file_id = d.file_id AND meta_table.table_index = d.table_index AND d.copy_number > 1;

UPDATE budget_observation SET is_duplicate = true
FROM meta_table t
WHERE budget_observation.file_id = t.file_id AND budget_observation.table_index = t.table_index
  AND t.duplicate_of_file_id IS NOT NULL;

UPDATE budget_observation SET is_duplicate = true
FROM meta_file f
WHERE budget_observation.file_id = f.file_id AND f.duplicate_of_file_id IS NOT NULL AND NOT budget_observation.is_duplicate;

DROP TABLE file_duplicate;
DROP TABLE table_fingerprint;
DROP TABLE table_duplicate;
