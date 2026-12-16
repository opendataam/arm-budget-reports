# Data quality and interpretation

Run `make qc` and see `qc_summary`, [coverage](coverage.md) and [inventory](inventory.md) for the current snapshot. The checks are generated from the delivered database rather than copied from expected counts.

## What is checked

- Every direct source has a download status and, when available, a size and SHA-256. A build verifies size and checksum before parsing a downloaded or extracted file.
- Every archive has an extraction status; failures and unavailable downloads are retained in metadata.
- Every supported document has a parse status and counts of tables, numeric cells and text blocks. `no_text` usually identifies a scanned PDF that needs Armenian/Russian OCR; it is not silently treated as an empty publication.
- Every numeric observation must join back to its `raw_cell`; a violation is `ERROR`.
- Translation coverage lists missing `hy`, `en` or `ru` values in the core dictionary (`is_core`). The first pre-translation build can warn; the final snapshot should have no incomplete core labels. Additional labels may use available translations or source-text fallback.

## Known source limitations

- The Ministry's language coverage is asymmetric. Newer material is predominantly Armenian, and English/Russian links often lead to Armenian files. Website language and detected document language are therefore different fields.
- PDF text and table quality depends on the source layout. Tables are rebuilt from visible rules only: the invisible white boxes that the Word and Excel exports place behind text no longer cut numbers apart or multiply columns. A table continued on following pages is joined into one table (repeated header rows dropped), tables printed without row rules are split at each line of values, and fonts embedded without a Unicode map are decoded with a map of glyph outlines learnt from the other PDFs of the collection (`src/arm_budget_reports/glyph_outlines.json`, rebuilt by `scripts/build_glyph_map.py`); about 1% of such glyphs are not in the map and become U+FFFD. Scanned pages have no extractable text, and tables without any rules are not detected (their text stays in `text_block`). Original PDFs remain authoritative. Detected legacy [ArmSCII-8](https://www.mankier.com/7/armscii-8) text is converted to Unicode using its standard character table, except that byte 0xA8 is the ligature «և», as in the Arial Armenian and Times Armenian fonts of these documents; `source_text`/`value_text` retain the extracted form and `normalized_text`/`value_text_normalized` retain the repair.
- Legacy DOC preserves text but not a reliable table grid through `textutil`/`antiword`. Numbers in narrative DOC text are not promoted to observations without table coordinates.
- Generic column detection does not prove economic equivalence. Similar labels can occur in different annexes, institutional classifications or units. Numeric codes and year-like values are explicitly marked where possible but remain preserved.
- Repeated URLs, annexes, totals and subtotals are intentional. `count(*)` is a source-cell count, not an official budget aggregate. Never sum an entire sheet or year without selecting a logical level and unit. One archive is linked from both the 2009 and 2017 pages; all contexts remain in `meta_file_context`, while `v_source_file.budget_year` is the earliest and `budget_years` lists every context.
- `budget_year` is inherited from the publication page. `reference_year` is assigned only when explicit in labels. Neither should be silently substituted for the other in research without checking the table.
- `unit_code = 'unknown'` and `value_amd IS NULL` are safer than inferred scaling. Percentages are stored as printed: most percent columns use 0–100, but some sources print fractions (1.0 for 100%), about 250 columns or 9 thousand values; check the scale of a column before comparing percentages. Negative numbers in parentheses and decimal comma forms are normalized, while original strings remain in `raw_cell`.

## Translation quality

Official parallel titles and machine translations are distinguished by method. Machine translation can mishandle Armenian budget terminology, acronyms and long label paths. Use `overrides.csv` for reviewed terminology. Core labels are translated by TranslateGemma 12B (method `lmstudio_translategemma_12b_it_*`), official titles or earlier Google and terminology methods; isolated capitalised terms are its weakest point (ՏՈԿՈՍԱՎՃԱՐՆԵՐ, interest payments, may come out as "contributions"). Labels outside the core dictionary that are used by at least 10 observations are translated by TranslateGemma 12B too; it still sometimes translates a village name as an ordinary word (Ուռուտ as "Tumor"). Rarer labels keep earlier machine translations: about 25 thousand of them were translated into English by NLLB-200 (`nllb200_ct2_int8_hy_en`), which often answers a short Armenian label with an invented English sentence or question. They account for about 1% of observations by row label, but check such labels against the Armenian source. Where the model gave no acceptable translation, the field keeps the source text (method `source_text_kept_*`). Long laws and messages are not fully translated; their source text is searchable and traceable.

## Investigating an anomaly

Start with `v_budget_observation`, retain its file/table/row/column key, join `raw_cell` and `meta_table`, then open `local_path` or `url`. Inspect nearby cells and the original layout before correcting a value. Source anomalies are documented, not silently repaired.
