# Source formats and extraction rules

| Format | Extracted content | Important limits |
|---|---|---|
| XLSX | Every non-empty worksheet cell, cached numeric/text/Boolean value and formula definition | Styles, images and chart XML remain only in the original package |
| XLS (OLE2) | Every non-empty worksheet cell; Excel dates decoded using the workbook date mode | Legacy formula definitions are not exposed by `xlrd`; cached values remain |
| XLS (SpreadsheetML XML) | Worksheets, explicit row/column indexes, typed data and formulas | Detected from XML content. Invalid XML control references are removed only in a cached copy; such files are marked `parsed_with_repair` |
| DOCX | Paragraphs in document order and table grids with row/column coordinates | Floating text boxes and visual layout are not guaranteed |
| DOC | Paragraph text through macOS `textutil` or `antiword` | A reliable table grid cannot be reconstructed, so narrative numbers are not promoted to observations |
| PDF | Page text and ruled tables rebuilt from characters and visible rules: a table continued on following pages is one table, rows without rules are split at each line of values, rotated headers are read in their own direction and the lines above a table (annex number, title, unit) are kept as its title; fonts without a `ToUnicode` map are decoded from their glyph outlines | Scans have no text layer; tables without any rules are not detected; about 1% of glyphs of fonts without a `ToUnicode` map are unknown and become U+FFFD |
| PPTX | Slide text and DrawingML tables in slide order | Charts, speaker notes and visual placement are not normalized |
| CSV | Delimiter/encoding detection, cells and numeric observations | Source formatting and formulas do not exist |
| TXT/RTF | Ordered text blocks | No table structure is inferred from plain narrative |

OOXML packages (DOCX, XLSX, PPTX) are identified by their internal members, so a wrong extension does not cause data loss. A PDF with an empty filename extension is detected by its `%PDF` signature.

## Legacy Armenian encoding

Older sources can display correctly only with an Armenian legacy font and extract as Latin-1-looking characters such as `Ð³Û³ëï³ÝÇ`. The pipeline detects the ArmSCII-8 pattern at document/table level and applies the standard mapping to Unicode. It stores both forms:

- `raw_cell.value_text` and `text_block.source_text`: the extracted text;
- `raw_cell.value_text_normalized` and `text_block.normalized_text`: the Unicode repair when conversion occurred;
- `v_text_block.text`: the repaired text when present, otherwise the extracted text.

This is a deterministic character conversion, not OCR or a semantic rewrite. The original document is always retained for verification.

## Archive and non-document members

ZIP is extracted with path checks; RAR uses `unrar`; 7z uses `py7zr`. Absolute paths, traversal, symbolic links and excessive nesting are rejected. Every member receives a stable ID and SHA-256. `Thumbs.db` remains `unsupported`; Office owner-lock files beginning with `~$` are marked `office_lock`. Neither is counted as a parsed budget document.

## Text and numeric layers

Only numeric cells in extracted table grids become `budget_observation`. Narrative numbers without a table coordinate remain searchable text. Year-like headers are excluded from observations and used as column context. Values with decimal commas, thousands separators, percentages and parenthesized negatives are parsed while the original cell text remains available.

See [database design](database.md), [data quality](data_quality.md) and the generated [inventory](inventory.md).
