CREATE OR REPLACE VIEW v_community_transfer AS
SELECT t.transfer_type, o.budget_year, o.is_draft, t.has_quarters, t.is_report, t.is_partial, t.total_gap,
       r.row_role, r.label_source, r.marz_code,
       m.name_hy AS marz_name_hy, m.name_en AS marz_name_en, m.name_ru AS marz_name_ru,
       r.community_id,
       d.name_hy AS community_name_hy, d.name_en AS community_name_en, d.name_ru AS community_name_ru,
       r.row_label,
       c.component, c.period, o.period_type, o.reference_year, o.value_basis,
       ct.source_text AS column_label_original,
       coalesce(ct.hy, ct.source_text) AS column_label_hy,
       coalesce(ct.en, ct.source_text) AS column_label_en,
       coalesce(ct.ru, ct.source_text) AS column_label_ru,
       c.unit_code, c.unit_inferred, o.value,
       CASE WHEN c.unit_inferred THEN o.value * u.multiplier_to_amd ELSE o.value_amd END AS value_amd,
       o.is_duplicate OR mt.duplicate_of_file_id IS NOT NULL OR f.duplicate_of_file_id IS NOT NULL AS is_duplicate,
       o.file_id, o.table_index, o.row_num, o.col_num,
       f.ext, f.original_filename, f.archive_path, f.url, mt.table_title
FROM community_cell c
JOIN community_row r USING (file_id, table_index, row_num)
JOIN community_table t USING (file_id, table_index)
JOIN budget_observation o USING (file_id, table_index, row_num, col_num)
JOIN meta_file f ON f.file_id = c.file_id
LEFT JOIN meta_table mt ON mt.file_id = c.file_id AND mt.table_index = c.table_index
LEFT JOIN dim_unit u ON u.unit_code = c.unit_code
LEFT JOIN dim_marz m ON m.marz_code = r.marz_code
LEFT JOIN dim_community d ON d.community_id = r.community_id
LEFT JOIN translation ct ON ct.text_id = o.column_text_id;
COMMENT ON VIEW v_community_transfer IS 'Every value of the per-community transfer tables (equalization dotations, environmental-fee and participatory subventions) with its marz, community, row role, column component and cumulative period. Sum only row_role = ''community'' and one component, period and source file; filter NOT is_duplicate. v_community_transfer_annual already makes these choices.';

CREATE OR REPLACE VIEW v_community_transfer_annual AS
WITH sources AS (
    SELECT t.budget_year, t.transfer_type, t.file_id,
           bool_or(t.is_draft) AS is_draft, max(t.total_gap) AS total_gap, bool_or(t.has_quarters) AS has_quarters,
           bool_or(mt.duplicate_of_file_id IS NOT NULL OR f.duplicate_of_file_id IS NOT NULL) AS is_copy,
           any_value(f.ext) AS ext, sum(t.n_communities) AS n_communities
    FROM community_table t
    JOIN meta_file f USING (file_id)
    JOIN meta_table mt USING (file_id, table_index)
    WHERE NOT t.is_report AND NOT t.is_partial
    GROUP BY ALL
), ranked AS (
    SELECT *, row_number() OVER (
        PARTITION BY budget_year, transfer_type
        ORDER BY is_draft, CASE WHEN total_gap = 0 THEN 0 WHEN total_gap IS NULL THEN 1 ELSE 2 END, has_quarters, is_copy,
                 CASE WHEN ext IN ('xlsx', 'xls', 'csv') THEN 1 ELSE 2 END, n_communities DESC, file_id
    ) AS source_rank
    FROM sources
), totals AS (
    SELECT budget_year, transfer_type, file_id, community_id,
           any_value(marz_code) AS marz_code, sum(value) AS amount, any_value(unit_code) AS unit_code,
           bool_or(unit_inferred) AS unit_inferred, sum(value_amd) AS amount_amd, count(*) AS n_rows
    FROM (
        SELECT *, row_number() OVER (PARTITION BY file_id, table_index, row_num ORDER BY col_num) AS column_rank
        FROM v_community_transfer
        WHERE row_role = 'community' AND component = 'total' AND period = 'year'
          AND coalesce(value_basis, '') NOT IN ('actual', 'revised', 'ratio', 'share', 'forecast')
    ) WHERE column_rank = 1
    GROUP BY ALL
), comparison AS (
    SELECT t.budget_year, t.transfer_type, t.community_id,
           count(DISTINCT t.file_id) AS n_sources, max(t.amount_amd) - min(t.amount_amd) AS source_spread_amd
    FROM totals t
    JOIN ranked s USING (budget_year, transfer_type, file_id)
    JOIN ranked best ON best.budget_year = t.budget_year AND best.transfer_type = t.transfer_type AND best.source_rank = 1
    WHERE s.is_draft = best.is_draft AND NOT s.is_copy
    GROUP BY ALL
)
SELECT t.budget_year, s.is_draft, t.transfer_type, t.marz_code,
       m.name_hy AS marz_name_hy, m.name_en AS marz_name_en, m.name_ru AS marz_name_ru,
       t.community_id, d.name_hy AS community_name_hy, d.name_en AS community_name_en, d.name_ru AS community_name_ru,
       t.amount, t.unit_code, t.unit_inferred, t.amount_amd, t.n_rows,
       coalesce(c.n_sources, 1) AS n_sources, coalesce(c.source_spread_amd, 0) AS source_spread_amd,
       t.file_id, f.original_filename, f.url
FROM totals t
JOIN ranked s USING (budget_year, transfer_type, file_id)
JOIN meta_file f ON f.file_id = t.file_id
LEFT JOIN comparison c USING (budget_year, transfer_type, community_id)
LEFT JOIN dim_marz m ON m.marz_code = t.marz_code
LEFT JOIN dim_community d ON d.community_id = t.community_id
WHERE s.source_rank = 1;
COMMENT ON VIEW v_community_transfer_annual IS 'Annual allocation per budget year, transfer type and community, all taken from one source file per year and transfer type: adopted budgets before drafts, files whose communities add up to their printed grand total before the others, the law annex (annual amounts) before the government decision annex (cumulative quarters), originals before copies, spreadsheets before PDF. Execution reports and partial copies are excluded. n_sources and source_spread_amd compare the other files of the year (same draft status) that give the community a value.';

CREATE OR REPLACE VIEW v_marz_transfer_annual AS
SELECT budget_year, transfer_type, a.marz_code,
       m.name_hy AS marz_name_hy, m.name_en AS marz_name_en, m.name_ru AS marz_name_ru,
       count(*) AS n_communities,
       -- An exact decimal sum: a floating-point sum depends on the order of a parallel aggregation.
       sum(CAST(amount_amd AS DECIMAL(18, 2)))::DOUBLE AS amount_amd,
       bool_or(is_draft) AS is_draft, bool_or(unit_inferred) AS unit_inferred
FROM v_community_transfer_annual a
JOIN dim_marz m USING (marz_code)
GROUP BY ALL;
COMMENT ON VIEW v_marz_transfer_annual IS 'Annual transfers summed over the communities of each marz (Yerevan as one community), from v_community_transfer_annual.';
