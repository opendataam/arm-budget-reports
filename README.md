# Armenia state budget reports

**English** | [Հայերեն](README.hy.md) | [Русский](README.ru.md)

A reproducible collector, source archive, trilingual [DuckDB](https://duckdb.org/) database and executable Jupyter examples for state budget documents published by Armenia's Ministry of Finance in its [Budget section](https://minfin.am/hy/page/petakan_byuj/). The collection follows the Armenian annual pages and the available Russian and English versions, including direct attachments and ZIP/RAR/7z members.

## Deliverables

- `data/arm_budget_reports.duckdb` — source cells, text, normalized numeric observations, translations and quality checks;
- `data/raw/` — archived HTML, original downloads and safely extracted archive members;
- `data/catalog/` — versioned JSON manifests with URLs, titles, years, sizes and SHA-256 hashes;
- `data/translations/` — persistent translation memory and manual terminology overrides;
- `docs/en`, `docs/hy`, `docs/ru` — documentation, generated inventories and executed notebooks;
- `data/parquet/` and `data/arm_budget_reports.duckdb.zst` — portable snapshots produced by `make snapshot`; restore with `make clean && make decompress` (an existing database is never overwritten).

## Get the data

Data files are stored in [Git LFS](https://git-lfs.com/). The Parquet tables, the compressed database and the translation memory (about 0.9 GB) are downloaded with the clone; the database is restored locally:

```bash
git lfs install
git clone https://github.com/opendataam/arm-budget-reports.git
cd arm-budget-reports
make install
make decompress
```

The source archive `data/raw/` (about 1 GB) is not downloaded by default: the clone keeps only LFS pointers. Fetch it before rebuilding the database from the sources:

```bash
git lfs pull --include="data/raw/**" --exclude=""
```

Some archived paths are longer than 260 characters, so on Windows run `git config --global core.longpaths true` before cloning.

## Build

Python 3.10+ is required. RAR extraction needs `unrar`; legacy DOC extraction uses macOS `textutil` or `antiword`. On macOS, install the archiver with `brew install unrar`.

```bash
make install
make all
make qc
```

The full command catalogs, downloads, extracts, builds an initial database, fills missing translations, refreshes translation views transactionally, generates documentation, executes all three notebooks and exports snapshots. To rebuild an existing snapshot without contacting the Ministry:

```bash
make build
make translate OFFLINE=1
make docs
make notebook
```

The required translation scope is a core dictionary: all document and table titles, plus row/column labels used in at least 100 numeric observations. Units are always trilingual. `translation.is_core` marks required entries. Other labels retain any existing translations and otherwise use source-text fallback in `v_budget_observation`; `row_is_core` and `column_is_core` expose the distinction.

By default, translation calls use the public Google Translate endpoint only for missing public core labels, without credentials. If that service rate-limits a large update, run `make install-local-translate` once and then `make translate-local`: a pinned NLLB-200 distilled 600M model translates directly between hy, en and ru. The optional model is CC-BY-NC-4.0 (non-commercial); CTranslate2 int8 is prepared automatically and used on MPS or CPU. Keep the populated `data/translations/labels.csv` for fully offline work. With LM Studio's `lms` CLI and TranslateGemma 12B installed, `make translate-lmstudio` translates missing labels locally (an optional `LMSTUDIO_FALLBACK_MODEL` handles individual retries). It validates numbered batches, rejects wrong-language and hallucinated answers, retries individual strings and preserves all existing translations. `LMSTUDIO_MODEL`, `LMSTUDIO_FALLBACK_MODEL` and `LMSTUDIO_URL` can override the defaults. Official Russian and English titles from parallel Ministry pages take precedence. Exact normalized Armenian matches reuse the `arm-tax-stats` translation memory with its method and review status. `translation.method` identifies machine output, and `reviewed` is never set automatically for new machine translations.

## Query

```bash
.venv/bin/python - <<'PY'
import duckdb
con = duckdb.connect('data/arm_budget_reports.duckdb', read_only=True)
print(con.execute('''
    SELECT budget_year, family, count(*) AS files
    FROM v_source_file
    GROUP BY ALL ORDER BY budget_year, family
''').df())
con.close()
PY
```

Use `v_budget_observation` for numeric analysis. It provides trilingual row and column labels, the unscaled `value`, `unit_code`, and a separate `value_amd` only for known monetary units. Do not sum rows without accounting for hierarchy, totals, revisions and repeated annexes: filter `NOT is_duplicate`, use `row_code`/`row_code_path` for classification levels, `reference_year`, `value_basis` and `period_type` for the column's period and basis (actual, approved, draft …), and `is_total` for printed totals. Exclude `family = 'methodology'`: the 2027 methodological instructions are blank templates (147 thousand observations, 87% of them zeros).

## Communities and marzes

The budget annexes that allocate transfers community by community (equalization dotations, 2008–2027; subventions from environmental fees; participatory budgeting subventions) are read into `dim_marz` (ten marzes and Yerevan, ISO 3166-2:AM codes), `dim_community` (community names transliterated into English and Russian) and `v_community_transfer`. `v_community_transfer_annual` gives one annual amount per community from one source file per year, and `v_marz_transfer_annual` sums it by marz. Community budgets themselves (revenue, spending, execution) are not published in this collection. Communities enlarged in 2016–2022 keep the id of the settlement of the same name; see [database design](docs/en/database.md#communities-and-marzes). The enlarged communities of 2023–2027 are linked to the shared territory codes of [arm-territories](https://github.com/opendataam/arm-territories) (`data/links/arm-budget-reports.csv`), which also records the changes of composition: Nairi is budgeted as Yeghvard until 2025, and Khoy joined Vagharshapat in 2025.

```sql
SELECT budget_year, marz_name_en, community_name_en, amount_amd
FROM v_community_transfer_annual
WHERE transfer_type = 'equalization_dotation' AND budget_year = 2026
ORDER BY amount_amd DESC;
```

## Jupyter

- [Notebook in English](docs/en/examples.ipynb)
- [Նոթբուքը հայերեն](docs/hy/examples.ipynb)
- [Тетрадь на русском](docs/ru/examples.ipynb)

```bash
make lab LANG=en
make notebook
```

All notebooks connect read-only and demonstrate source coverage, formats, translations, monetary and percentage observations, narrative search, quality checks and lineage to the original cell.

## Repository layout

```
├── Makefile                 reproducible pipeline
├── pyproject.toml           package and dependencies
├── src/arm_budget_reports/  catalog, fetch, extraction, normalization, translation, build
├── sql/                     schema, views and quality checks
├── scripts/                 notebook templates and execution
├── data/                    sources, catalogs, translations and generated database
└── docs/                    English, Armenian and Russian documentation and notebooks
```

See [database design](docs/en/database.md), [sources](docs/en/sources.md), [source formats](docs/en/files.md), [data quality](docs/en/data_quality.md), [maintenance](docs/en/maintenance.md) and the [data dictionary](docs/data_dictionary.md).

## License

- Code (`src/`, `scripts/`, `sql/`, `Makefile` and the code cells of the notebooks) is licensed under the [MIT License](LICENSE).
- Data and documentation (the database and its snapshots, `data/catalog/`, `data/translations/` and `docs/`) are licensed under [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE-DATA). Credit them as: Armenia state budget reports, Open Data Armenia, <https://github.com/opendataam/arm-budget-reports>.
- The source documents in `data/raw/` are published by Armenia's Ministry of Finance and are not covered by these licenses: their rights remain with the publisher. This project preserves URLs and checksums and does not replace official publications.
