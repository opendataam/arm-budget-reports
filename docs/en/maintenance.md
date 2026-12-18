# Maintenance and reproducibility

## Routine update

```bash
make install
make all
```

The pipeline is ordered so a first database exposes missing labels, translation fills them, and `refresh-translations` transactionally publishes complete views without reprocessing unchanged numbers. A subsequent full `make build` remains available for independent reconstruction. Downloads and translation memory are incremental. Existing source files with a known SHA-256 are retained. The database is written to a temporary file and atomically replaced after structural quality checks.

For a fully offline rebuild, keep `data/raw`, `data/catalog` and `data/translations/labels.csv`, then run:

```bash
make build
make docs
make notebook
make snapshot
```

`make translate OFFLINE=1` is useful only to refresh missing-label placeholders; an offline build cannot invent missing translations.

The per-file cache in `data/cache/parsed` has two layers. Extraction (tables, `raw_cell`, `text_block`) is keyed by the source SHA-256 and the extractor modules (`extractors.py`, `xlsx.py`, `cells.py`, `normalize.py`, `armscii.py`, and for PDF also `pdf_tables.py`, `pdf_fonts.py` and `glyph_outlines.json`). At the start of `make build`, files whose extraction is missing or outdated are extracted in parallel (`ARM_BUDGET_WORKERS` processes, by default up to 8); extractions cached with an older ArmSCII table are re-mapped instead of re-parsed. Interpretation (observations, labels, codes, periods, units) is keyed by `tables.py` and `postprocess.py` and is recomputed from cached cells, so changing it never requires re-parsing the sources. Keep the extraction cache: legacy DOC files can be re-parsed only with macOS `textutil` or `antiword`.

## Updating source documents

1. Run `make catalog` and review changes in `data/catalog` and archived HTML.
2. Run `make fetch`; inspect `download_status` and `download_error` in `files.json`.
3. Run `make extract`; inspect archive statuses and extracted member paths.
4. Run `make build`, inspect `parse_status = 'failed'` and `no_text`, then run `make translate`.
5. Rebuild and execute `make qc`, `make docs`, `make notebook` and `make snapshot`.

Do not delete an apparently duplicate source merely because its content matches another file. URL and page lineage are part of the dataset. Do not change a file ID manually: IDs are stable hashes of canonical URLs or archive paths.

## Translation providers and review

With LM Studio and the TranslateGemma 12B GGUF model installed, `make translate-lmstudio` is the preferred local path. It starts the server (default `http://127.0.0.1:1234/v1`), loads one instance of `translategemma-12b-it` and translates only missing core fields; `LMSTUDIO_FALLBACK_MODEL` optionally adds a second model for individual retries. Two workers send numbered batches of up to 16 strings. Marker or empty-output failures fall back to individual translation. Output must be in the target script (Armenian for hy, Cyrillic for hy→ru). An answer that turns a label into a question, repeats the prompt ("I am a professional translator…") or is longer than three times the label plus 30 characters, such as a guessed expansion of an abbreviation, is rejected as a hallucination. A label counts as a question when it contains `?` or the Armenian question mark `՞` (written over a word, not at the end), starts with an interrogative word (`ինչ…`, `ով…`, `ում`, `որքան`, `որտեղ`, `երբ`) or contains `արդյոք`. When the individual retry is rejected too, the field keeps the source text with `source_text_kept_<source>_<target>`, so `refresh-translations` replaces an older wrong value and `REDO=source_text_kept_hy_ru` can try again later; a string whose request fails stays untranslated with `translation_pending_retry`. The model input joins letter-spaced PDF words (`Ա ղ յո ւ ս ա կ 0 1 - 0 6` → `Աղյուսակ 01-06`), the prompt asks to transliterate place and organisation names, and the output drops a full stop that the source label does not have and keeps the label's item number. Methods identify the model and any fallback. `make translate-lmstudio REDO=<method>` (CLI `translate --redo <method>`, repeatable) clears the core fields produced by that method, e.g. `nllb200_ct2_int8_hy_en`, and translates them again; hierarchical labels are composed again from the new component translations. `MIN_OBSERVATIONS=N` (`--min-observations N`) extends both the missing-field translation and `REDO` to labels outside the core dictionary used by at least N observations, together with the components of such hierarchical labels. `REDO_ALL=1` (`--redo-all-labels`) applies `REDO` to every label of the database and to the components of its hierarchical labels; outside the core and `MIN_OBSERVATIONS` scope only the fields produced by the `REDO` methods are translated again, so `REDO="nllb200_ct2_int8_hy_en …" REDO_ALL=1` replaces every NLLB-200 translation the database uses. `make prune-translations` drops translation-memory rows the database no longer uses, left by earlier extractions, and keeps its labels and the components of its hierarchical labels; a label that comes back later is translated again. CID-only PDF font placeholders are preserved verbatim in all three languages with `source_preserved_cid`; isolated one-letter fragments use `source_preserved_fragment`, while completed abbreviations remain unchanged. Incomplete official organization names containing Armenian legal forms (`ՓԲԸ`, `ՍՊԸ`, `ՊՈԱԿ`, `ՀՈԱԿ`, `ՁԼԲԸ`) retain the original with `proper_name_original`, as in `arm-tax-stats`. This rule and `source_preserved_fragment` apply to labels translated for the first time: `REDO` translates the cleared fields of a label again and keeps its other fields. Failed batches are marked `translation_pending_retry` without stopping other work; reruns resume them, and `refresh-translations` blocks publication until all required core fields are complete. CID tokens in mixed text are removed only from model input, never from the stored source. Model loading is repeat-safe and does not accumulate duplicate instances. Override `LMSTUDIO_MODEL`, `LMSTUDIO_FALLBACK_MODEL`, `LMSTUDIO_URL` or `LMSTUDIO_WORKERS` when needed. TranslateGemma uses the Gemma licence.

`make translate` uses the public Google endpoint and stops on persistent HTTP 429 after backoff. `make install-local-translate` installs optional PyTorch/Transformers/CTranslate2 dependencies. `make translate-local` prepares an int8 CTranslate2 model when absent and uses the pinned `facebook/nllb-200-distilled-600M` revision for direct hy/en/ru pairs. MPS uses float16 computation over the int8 model; CPU uses int8. The model is cached under `data/cache/` and public labels remain local. **The model is CC-BY-NC-4.0, including a non-commercial restriction; this is not a licence claim on source data or repository code.** Long labels are split by measured token count and rejoined, not silently truncated. Empty generations are retried with beam 4 and then quote-normalized input; an unresolved empty result aborts with the source text instead of inventing a translation. `translation.method` distinguishes PyTorch from CTranslate2 output.

Machine output is a starting point, not reviewed terminology. The required scope is the core dictionary marked by `translation.is_core`: document titles, table names and row/column labels used in at least 100 numeric observations. Hierarchical core labels are translated as reusable components and composed, with whole-label fallback; additional labels retain existing translations or expose the original text through the views. `budget_terminology` supplies non-reviewed budget terms. Add reviewed terms to `data/translations/overrides.csv`, using the same `text_id`, `source_lang` and exact normalized `source_text` as `labels.csv`. Fill `hy`, `en`, `ru`; `method` and `reviewed` are set by the loader. Rebuild and rerun translation coverage checks.

Official parallel titles from the Ministry are retained independently in `meta_file_title`. Proper names and long narrative are not automatically presented as reviewed translations.

Community and marz names in the per-community tables are transliterated by `toponyms.py`. To fix a name, add its Armenian form with the English and Russian forms to `data/translations/toponyms.csv`; a former-district qualifier is entered as «Աշտարակի շրջ.» with its adjectival Russian form («Аштаракский район»). `communities.py` runs at the end of `make build` and `make refresh-translations`, so a refresh applies the change.

## Adding a parser

Keep extraction and normalization separate. An extractor should produce source tables/cells and ordered text blocks without budget-specific assumptions. `tables.py` assigns label context, periods, units and observations. Add comments to `sql/schema.sql` for every new object, expose user-facing lineage in a view, extend `qc.sql`, regenerate documentation and execute all notebooks.

The project intentionally has no speculative database server, API or translation-provider abstraction. DuckDB, local files and the existing pipeline are the supported lifecycle.

## Verification and generated files

```bash
make lint
make qc
make notebook
make snapshot
```

The snapshot exporter verifies every Parquet object by a two-sided `EXCEPT ALL` comparison and streams the compressed DuckDB back through SHA-256. `make clean` removes only the working uncompressed database and temporary DuckDB files; it retains raw sources, catalogs, translations and snapshots.
