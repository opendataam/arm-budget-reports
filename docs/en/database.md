# Database design

`data/arm_budget_reports.duckdb` is both a document inventory and a lossless, traceable representation of published tables. It deliberately separates source preservation, generic numeric normalization and translations.

## Provenance and coverage

- `meta_page` stores the archived HTML and checksum of every Armenian, English and Russian catalogue or annual page.
- `meta_source_link` stores each content-area link and its official title in that page's language.
- `meta_file` contains one record per direct download and one per extracted archive member. `parent_file_id`, `root_file_id`, `archive_path` and `archive_depth` reconstruct nested archives. `url` always points to the root Ministry download.
- `meta_file_context` associates a root publication with a budget year and draft/final status. `meta_file_title` retains parallel official titles and marks generated fallbacks with `is_official = false`.
- `v_source_file` combines these objects for inventory queries.

A repeated URL is downloaded once but keeps all of its links and titles. Files with identical content at different URLs remain separate because their publication lineage differs.

## Tables and observations

`meta_table` describes every worksheet or extracted table. `raw_cell` is the lossless layer: one record per non-empty source cell, with source row/column coordinates, `cell_ref`, text, numeric or Boolean value and an XLSX formula when present. Empty cells are not materialized. For legacy ArmSCII-8 text, `value_text` retains the extracted characters and `value_text_normalized` stores the Unicode repair. Formatting, images and chart definitions are not represented as cells; original files remain in `data/raw`.

`budget_observation` contains one row per numeric data cell. Its primary key is `(file_id, table_index, row_num, col_num)`. Every table is read in three parts: title rows, the column header band (from the first row with at least two filled cells down to the first row with values; a merged parent header is spread over the sub-headers printed below it) and the data area. Numeric year headings, rows of column numbers (1 | 2 | 3 …) and classification codes are not observations. Each observation retains:

- `budget_year`: the publication's budget year inherited from the root page;
- `reference_year`, `period_type`, `reference_month`, `reference_quarter` and `period_source`: the period named in the column header (year, quarter, half-year, n months, month name, year words). A column without a year takes the single year of the table title (`period_source = 'table'`). Row labels are never used, and ranges such as 2025-2027 are not resolved;
- `value_basis`: what the column measures according to its header: `actual`, `approved`, `revised`, `draft`, `forecast`, `ratio` (growth or percent of another column) or `share`;
- `row_text_id`: the row's own label; `section_text_id`: the nearest preceding section heading inside the data area; `column_text_id`: the header path without annex numbers, unit statements and connectors. All three link to `translation`;
- `row_code`, `row_code_path`, `row_code_level`: classification codes. Columns headed as codes (Բաժին, Խումբ, Դաս, Ծրագիր, Միջոցառում, դասիչ, կոդ …) and inline pairs such as «Միջոցառման դասիչը` 11001» are read as a hierarchy, e.g. `row_code_path = '01/01/01/1001/11001'` for section/group/class/program/measure. `row_code` is set only on rows that print their own code; implementer and economic-item breakdown rows inherit the path with `row_code IS NULL`. A budget administrator row above a program starts a new branch without a path. Inheritance for rows without codes is heuristic;
- `value`: the published number, without scaling;
- `unit_code`: from the column header, otherwise from a trailing unit in the row label («… (հազ. դրամ)», «…, %»), otherwise the unit of the table (`meta_table.table_unit`): stated above the header band, or, in PDF, the only monetary unit named in a column header such as «Total of the class (thousand drams)», or that of the preceding table of the file when this one continues it; quantity columns and rows («number of…») do not take it;
- `value_kind`: `amount`, `percentage`, `year`, `code` or `number`;
- `value_amd`: an explicit derived value only when a known AMD unit and `amount` are present;
- `is_total`: the row label contains ընդամենը, итого, всего or total;
- `is_duplicate`: the table repeats a canonical copy (the same ordered sequence of at least 10 values) or the whole file is byte-identical to another one; `meta_table.duplicate_of_*` and `meta_file.duplicate_of_file_id` point to the kept copy.

`meta_table` also stores `table_title`, `data_start_row`, `code_columns`, `table_unit` and `table_year`, which show how a table was read. A PDF table continued on following pages is one table (`table_name` such as «Pages 4-22, table 1»).

`v_budget_observation` joins translations of row, section and column labels, table titles, units and source lineage. Filter `NOT is_duplicate` before aggregating. The model does not decide whether two similarly labelled cells are economically identical and does not remove totals or subtotals: to sum one classification level, select rows with `row_code IS NOT NULL` at that level, or use the totals printed in the source.

## Communities and marzes

Three kinds of annexes allocate state budget transfers community by community: equalization dotations under the Law on Financial Equalization (every budget year from 2008 to 2027; the law annex gives the annual amounts and their parts, the government decision annex the cumulative quarters), subventions financed by environmental fees (2008-2027) and participatory budgeting subventions (2026-2027). `communities.py` recognizes these tables by their titles and reads their rows in order: a marz heading («ՀՀ ԱՐԱԳԱԾՈՏՆԻ ՄԱՐԶ»), its communities and often a marz total, after a grand total. The marz of a community therefore comes from the source table, not from its name. These are transfers from the state budget: the budgets of the communities themselves (their revenue, spending and execution) are not part of this collection.

- `dim_marz`: the ten marzes and Yerevan, keyed by ISO 3166-2:AM codes (`AG`, `AR`, `AV`, `ER`, `GR`, `KT`, `LO`, `SH`, `SU`, `TV`, `VD`), with short and full names in three languages.
- `dim_community`: one community per marz and name, with the budget years in which it appears. Identity is the name within the marz. Alternative or former names in parentheses are ignored when matching («Վաղարշապատ (Էջմիածին)» and «Վաղարշապատ» are one community); former-district qualifiers are kept («Ագարակ (Աշտարակի շրջ.)»); before 2017, when a town and a village of the same marz shared a name, the town keeps the name, so that it continues into the enlarged community, and the village is marked «գյուղ». Communities enlarged by the 2016-2022 amalgamations keep the id of the settlement of the same name, so the 71 communities of 2023 cannot be compared with the roughly 900 of 2008 without regard to territory. English and Russian names are transliterations, not translations: established forms come from `data/translations/toponyms.csv` (`name_method = 'toponym_manual'`), the others from rules (`toponym_rules`).
- `community_table`, `community_row`, `community_cell`: the recognized tables; every row with its role (`grand_total`, `marz`, `marz_total`, `community`, `detail`, `unallocated`, `connector`, `continuation`, `unlabelled`, `other`); every value with its component (`total`, `equalization`, `compensation`, `capital_subvention`, `current_subvention`, `equal_share`, `proportional_share`, `other`) and cumulative period (`q1`, `h1`, `9m`, `year`). PDF damage is repaired and marked in `community_row.label_source`: a label wrapped over several lines (`joined`), several names merged into one cell while their amounts stay on unlabelled rows (`split`, checked against the communities of the marz), a lost label recovered from the community with the same annual amount in the other annex of the year (`matched`), the last columns of a row wrapped onto the next line (`continued`). `community_table.total_gap` compares the communities' sum with the printed grand total. Annexes that state no unit take thousand drams, the unit of all the others (`community_cell.unit_inferred`).
- `v_community_transfer`: every value with its marz, community, row role, component, period, unit and source.
- `v_community_transfer_annual`: one annual amount per budget year, transfer type and community, all taken from one source file per year and transfer type: adopted before draft, adding up to its printed total, law annex before government decision annex, original before copy, spreadsheet before PDF. `n_sources` and `source_spread_amd` compare the other files of the year. For every year from 2008 to 2026 the selected dotation annex adds up to its printed grand total.
- `v_marz_transfer_annual`: the same amounts summed by marz (Yerevan is one community).

The same step gives community and marz labels in `translation` their transliterated English and Russian names (methods `toponym_rules` and `toponym_manual`) when the label is used mostly in these tables. Machine translation had turned names into words: Արևուտ into "West", ԵՐԵՎԱՆ ՔԱՂԱՔ into "ЕРЕВАН СИТИ".

## Text

`text_block` preserves DOC/DOCX paragraphs, PDF page text, plain text and narrative DOCX table cells in reading order. `source_location` gives the paragraph, page or table-cell location. PDF table cells are also available in `raw_cell`. `v_text_block` adds source metadata and translations where a short significant block was selected for translation. Long narrative is preserved in its original language; the project does not claim a full translation of every law or budget message.

## Translations and units

`translation` is keyed by a stable hash of source language and normalized source text. It contains `hy`, `en`, `ru`, `method`, `reviewed` and `is_core`. The required core dictionary covers all document and table titles and row/column labels used by at least 100 numeric observations. Other labels retain available translations; localized observation columns fall back to the original source text when no translation exists, with `row_is_core` and `column_is_core` indicating the scope. Methods distinguish original text, official parallel Ministry titles, machine translation, `budget_terminology` rules and manual overrides. Hierarchical ` > ` paths can be composed from translated components (`composed_from_components`), with whole-label translation as fallback. Machine, composed and terminology-rule values are not marked as human-reviewed.

`dim_unit` provides labels in three languages and AMD multipliers. AMD, thousand/million/billion AMD, USD, EUR and their detected scales are distinct units. Foreign-currency amounts have no AMD multiplier and therefore `value_amd IS NULL`. Published values are never overwritten by converted values. `unknown` is preferable to guessing a unit. Percentages remain percentages, not fractions.

## Quality and snapshots

`qc_summary` reports failed downloads/extractions, files without extractable text, translation coverage and observation-to-cell integrity. `WARN` is used for source limitations that must remain visible; structural lineage failures are `ERROR`.

After `make snapshot`, every table and view is also available in `data/parquet/`. Its `manifest.json` contains schemas, row counts and SHA-256 hashes. `data/arm_budget_reports.duckdb.zst` is a verified ZStandard-compressed copy of the complete database.
