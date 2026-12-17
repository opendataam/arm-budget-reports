# Changelog

## 0.3.3

- Every NLLB-200 translation the database uses is translated again by TranslateGemma 12B: 42,490 fields of 25.6 thousand labels and 16.9 thousand components of hierarchical labels, which are composed again. NLLB-200 often answered a short Armenian label with an invented sentence ("Money (thousands of dollars)" for "Amount (thousand drams)", "What is the meaning of this?" for programme codes, a Bible verse for a company name). Database labels changed: 48,309 English (with composed hierarchical labels), 175 Armenian (from English sources) and 41 Russian; no label lost a translation, and no row label of an observation is turned into an unasked question any more (628 in 0.3.2).
- `make translate-lmstudio REDO=METHOD REDO_ALL=1` (`translate --redo-all-labels`) applies `REDO` to every label of the database and to the components of its hierarchical labels; outside the core and `MIN_OBSERVATIONS` scope only the fields of the `REDO` methods are translated again. A redo keeps the other fields of a label: the `proper_name_original` and `source_preserved_fragment` rules no longer replace a label's existing translations with its source when one of its fields is cleared.
- The hallucination check recognises Armenian questions, which carry the question mark `՞` over a word rather than at the end, start with an interrogative word or contain `արդյոք`; 70 of 74 fields that kept their source text, mostly questions in methodological documents, are translated.
- `make prune-translations` drops translation-memory rows the database no longer uses, left by earlier extractions: 390,326 of 555,264 rows, `labels.csv` 353 → 106 MB.

## 0.3.2

- `value_basis` matches its words from the start of a word. As bare substrings, «աճ» (growth) marked columns about anti-epidemic centres, job fairs, branch offices, auctions and cumulative quarters as `ratio`, «փաստ» (fact) and «կատարողական» (execution) marked programmes about documents, lawyers and the penitentiary system as `actual`, and «նախագծ» (draft) marked design works as `draft`. About 38 thousand non-duplicate observations lose a wrong basis (18 thousand `ratio`, 11 thousand `actual`, 8 thousand `draft`).
- README advises excluding the 2027 methodological templates (`family = 'methodology'`); the data quality notes describe percentages printed as fractions.
- The repository is prepared for GitHub: Parquet tables, the compressed database, the translation memory and the source archive are stored in Git LFS, and the source archive is skipped by default (`.lfsconfig`). README explains how to clone, restore the database and fetch the sources.
- Licenses: code under MIT (`LICENSE`), data and documentation under CC BY 4.0 (`LICENSE-DATA`); the source documents in `data/raw/` keep their publisher's rights.

## 0.3.1

- The core dictionary is complete again: the 3,204 core labels without a translation are translated locally by TranslateGemma 12B through LM Studio. Core English translations made by NLLB-200, which often turned short labels into invented questions ("What is the meaning of life?" for the town of Ashtarak), and core Russian translations made by TranslateGemma 4B were translated again by 12B; hierarchical labels are composed again from the new component translations. Row labels of observations translated into an unasked question: 15,704 → 628, none of them in the core dictionary.
- Labels outside the core dictionary used by at least 10 observations (56 thousand texts with the components of hierarchical labels) are translated by TranslateGemma 12B as well, replacing their NLLB-200 English and TranslateGemma 4B Russian translations (48 thousand fields). Non-duplicate observations whose row label outside the core had only an NLLB-200 English translation or none: 571 thousand → 91 thousand of 1.15 million; every label used by at least 10 observations now has English and Russian. Labels outside the core without a full translation: 64,575 → 41,673.
- The LM Studio translator defaults to `translategemma-12b-it` at `http://127.0.0.1:1234/v1` (the fallback model is optional). It rejects answers that turn a label into a question, repeat the prompt, are far longer than the label or are in the wrong script (Armenian output must be Armenian), keeps the source text with `source_text_kept_*` when the individual retry is rejected too, joins letter-spaced PDF words before translation, drops a full stop the label does not have and stress marks, and keeps the label's item number. `translate --redo METHOD` (`make translate-lmstudio REDO=METHOD`) translates the core fields of a method again; `--min-observations N` (`MIN_OBSERVATIONS=N`) extends translation to other labels used by at least N observations. `translate` composes hierarchical labels with the same rule as `--offline`, so labels with numeric components are no longer left empty.

## 0.3.0

- PDF tables (almost all data of 2008-2018) are rebuilt by `pdf_tables.py` instead of pdfplumber's defaults. Invisible white boxes behind text no longer act as table rules, so numbers are no longer cut into pieces and tables no longer have dozens of spurious columns; a rule never passes through a run of touching characters.
- A PDF table continued on following pages is one table; header rows and column numbering repeated on each page are dropped. Tables printed without row rules are split at each line of values, with wrapped labels attached to their line. Lines above a table (annex and table number, title, unit) and small ruled blocks such as "Section 08 / Unit: thousand drams" become its title rows. Rotated header text is read in its own direction. Repeated (faux bold) and hidden white characters are dropped.
- PDF fonts embedded without a ToUnicode table (most annexes of 2013-2017) are decoded from their glyph outlines with `glyph_outlines.json`, learnt from the collection's other PDFs by `scripts/build_glyph_map.py`; their Armenian labels no longer appear as `(cid:N)`.
- ArmSCII byte 0xA8 is read as the ligature «և» (it was an em dash), and the Greek mu reported for 0xB5 as «բ». Cached extractions are re-mapped without re-parsing.
- Table units: when no unit is stated above a PDF table, the only monetary unit named in a column header (e.g. "total of the class (thousand drams)") applies to the other amount columns, not to quantity columns or rows. A PDF table without a title of its own, or whose title numbers (table number, year) all appear in the preceding title (a wide table continued with other columns), takes the unit and year of the preceding table. A title naming several years uses the budget year when it is one of them. New `meta_table.table_year`.
- The parse cache signature depends on the source kind, so PDF changes do not invalidate other extractions; files to extract are processed in parallel at the start of the build (`ARM_BUDGET_WORKERS`).

## 0.2.0

- Table interpretation is recomputed from cached cells on every build; the parse cache is split into an extraction layer and an interpretation layer, so normalization changes no longer require re-parsing sources.
- Classification codes (section/group/class/program/measure, economic and procurement codes, inline "code:" pairs) are no longer observations; they become `row_code`, `row_code_path` and `row_code_level` with inherited hierarchy.
- Row labels no longer carry header text or "including" connectors; section headings are stored separately in `section_text_id`. Labels ending in a prompt ("Program name:") take the name from the next row.
- The column header band is detected explicitly (title rows, merged parent headers, column numbering rows, stray numbers above the header). Column labels exclude annex numbers, unit statements and connectors; `meta_table` stores `table_title`, `data_start_row`, `code_columns` and `table_unit`.
- `reference_year` and the new `value_basis` (actual, approved, revised, draft, forecast, ratio, share) come only from the column header, with the table-title year as a marked fallback (`period_source`). Half-years, n-month periods, abbreviated and year-roman quarters are recognized.
- A table unit is no longer cancelled by percent columns; units inside one column header apply only to that column; trailing units in row labels and unit columns are used.
- `is_total` no longer matches "general" (ընդհանուր). New `is_duplicate`, `meta_table.duplicate_of_*` and `meta_file.duplicate_of_file_id` flag repeated files and tables.
- Merged cells no longer shift columns in SpreadsheetML XLS (MergeAcross) and DOCX tables (gridSpan, gridBefore).

## 0.1.0

- Catalogued the Armenian, Russian and English state budget sections of Armenia's Ministry of Finance.
- Added reproducible download, safe archive extraction, lossless table/text extraction and DuckDB normalization.
- Added a persistent trilingual translation memory, official parallel page titles and quality checks.
- Defined a required core dictionary for document titles, table names and frequently used indicators, with source-text fallback for additional labels.
- Added documentation and executable Jupyter examples in Armenian, English and Russian.
