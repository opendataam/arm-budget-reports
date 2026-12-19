# Государственные бюджеты Армении: документы и DuckDB

[English](README.md) | [Հայերեն](README.hy.md) | **Русский**

Воспроизводимый сборщик, архив источников, трёхъязычная база [DuckDB](https://duckdb.org/) и Jupyter-примеры для документов государственного бюджета, опубликованных Министерством финансов Республики Армения в разделе [«Бюджет»](https://minfin.am/hy/page/petakan_byuj/). Охвачены годовые страницы на армянском, а также доступные русская и английская версии, вложения и файлы внутри ZIP/RAR/7z.

## Результаты

- `data/arm_budget_reports.duckdb` — рабочая база с исходными ячейками, текстом, нормализованными числами, переводами и проверками качества;
- `data/raw/` — HTML-страницы, исходные загрузки и безопасно распакованные вложения;
- `data/catalog/` — JSON-манифесты с URL, названиями, годами, размерами и SHA-256;
- `data/translations/` — постоянная память переводов и ручная терминология;
- `docs/en`, `docs/hy`, `docs/ru` — документация, инвентари и выполненные тетрадки на трёх языках;
- `data/parquet/`, `data/arm_budget_reports.duckdb.zst` — переносимые слепки после `make snapshot`; восстановление — `make clean && make decompress` (существующая база не перезаписывается).

## Получение данных

Файлы данных хранятся в [Git LFS](https://git-lfs.com/). Таблицы Parquet, сжатая база и память переводов (около 0,9 ГБ) скачиваются вместе с клоном, а базу нужно восстановить локально:

```bash
git lfs install
git clone https://github.com/opendataam/arm-budget-reports.git
cd arm-budget-reports
make install
make decompress
```

Архив исходников `data/raw/` (около 1 ГБ) по умолчанию не скачивается: в клоне остаются только LFS-указатели. Он нужен, чтобы пересобрать базу из исходников:

```bash
git lfs pull --include="data/raw/**" --exclude=""
```

Некоторые пути в архиве длиннее 260 символов, поэтому в Windows перед клонированием выполните `git config --global core.longpaths true`.

## Сборка

Требуются Python 3.10+, `unrar` для RAR и macOS `textutil` либо `antiword` для старых DOC. На macOS RAR-распаковщик устанавливается командой `brew install unrar`. Python-зависимости устанавливает `make install`.

```bash
make install
make all
make qc
```

`make all` последовательно обновляет каталог, загружает файлы, распаковывает архивы, создаёт первую базу, дополняет переводы, транзакционно обновляет языковые представления, создаёт документацию и выполняет все тетрадки. Для локальной пересборки уже собранного снимка без обращений к Минфину:

```bash
make build
make translate OFFLINE=1
make docs
make notebook
```

Обязательный охват перевода — основной словарь: все названия документов и таблиц, а также подписи строк и столбцов, встречающиеся не менее чем в 100 числовых наблюдениях. Единицы всегда представлены на трёх языках. Обязательные записи отмечены `translation.is_core`. Для остальных подписей сохраняются уже имеющиеся переводы, а при их отсутствии `v_budget_observation` возвращает исходный текст; признаки `row_is_core` и `column_is_core` позволяют различить эти случаи.

По умолчанию `translate` использует открытый endpoint Google Translate только для отсутствующих публичных строк основного словаря, без учётных данных. При rate limit большого обновления выполните `make install-local-translate` один раз, затем `make translate-local`: закреплённая NLLB-200 distilled 600M переводит напрямую между hy, en и ru. Модель имеет некоммерческую лицензию CC-BY-NC-4.0; CTranslate2 int8 подготавливается автоматически и использует MPS или CPU. Для полностью автономной работы сохраните заполненный `data/translations/labels.csv`. При установленных LM Studio `lms` и TranslateGemma 12B команда `make translate-lmstudio` переводит отсутствующие строки локально (необязательная `LMSTUDIO_FALLBACK_MODEL` используется для одиночных повторов). Нумерованные пакеты проверяются, ответы на другом языке и галлюцинации отбрасываются, одиночные строки повторяются, существующие переводы сохраняются. Параметры можно переопределить через `LMSTUDIO_MODEL`, `LMSTUDIO_FALLBACK_MODEL`, `LMSTUDIO_URL`. Официальные русские и английские названия с параллельных страниц Минфина имеют приоритет. Для точных совпадений нормализованных армянских строк используется память `arm-tax-stats` с сохранением метода и статуса проверки. Машинный перевод обозначен в `translation.method`; для новых машинных переводов `reviewed` автоматически не выставляется.

## Первый запрос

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

Основное аналитическое представление — `v_budget_observation`. Поля `row_label_hy/en/ru`, `column_label_hy/en/ru` содержат подписи строки и столбца; `value` сохраняет опубликованное значение, `unit_code` — исходную единицу, `value_amd` — отдельное пересчитанное значение только для известных денежных единиц. Не суммируйте строки без учёта иерархии, итогов, редакций и повторяющихся приложений: фильтруйте `NOT is_duplicate`, уровни классификации выбирайте по `row_code`/`row_code_path`, период и тип показателя столбца (факт, утверждено, проект …) — по `reference_year`, `value_basis` и `period_type`, напечатанные итоги — по `is_total`. Исключайте `family = 'methodology'`: методические указания 2027 года — незаполненные шаблоны (147 тыс. наблюдений, 87% из них нули).

## Общины и марзы

Приложения к бюджету, распределяющие трансферты по общинам (выравнивающие дотации за 2008–2027 годы, субвенции за счёт экологических платежей, субвенции на партисипативное бюджетирование), разобраны в `dim_marz` (десять марзов и Ереван, коды ISO 3166-2:AM), `dim_community` (названия общин транслитерированы на английский и русский) и `v_community_transfer`. `v_community_transfer_annual` даёт одну годовую сумму на общину из одного файла-источника за год, `v_marz_transfer_annual` суммирует её по марзам. Собственные бюджеты общин (доходы, расходы, исполнение) в коллекцию не входят. Общины, укрупнённые в 2016–2022 годах, получают идентификатор одноимённого поселения; подробнее в [описании базы](docs/ru/database.md#общины-и-марзы). Укрупнённые общины 2023–2027 годов связаны с общими кодами территорий [arm-territories](https://github.com/opendataam/arm-territories) (`data/links/arm-budget-reports.csv`); там же записаны изменения состава: Наири до 2025 года значится в бюджете как Егвард, Хой в 2025 году вошёл в Вагаршапат.

```sql
SELECT budget_year, marz_name_ru, community_name_ru, amount_amd
FROM v_community_transfer_annual
WHERE transfer_type = 'equalization_dotation' AND budget_year = 2026
ORDER BY amount_amd DESC;
```

## Jupyter

- [Тетрадь на русском](docs/ru/examples.ipynb)
- [Notebook in English](docs/en/examples.ipynb)
- [Նոթբուքը հայերեն](docs/hy/examples.ipynb)

```bash
make lab LANG=ru
make notebook   # выполнить все три без браузера и сохранить результаты
```

Тетрадки открывают базу только для чтения и показывают инвентарь, форматы, переводы, денежные и процентные наблюдения, поиск по тексту, проверки качества и переход к исходной ячейке.

## Структура

```
├── Makefile
├── pyproject.toml
├── src/arm_budget_reports/
│   ├── catalog.py       страницы и ссылки → JSON-каталог
│   ├── fetch.py         потоковая загрузка и проверка форматов
│   ├── archives.py      безопасное извлечение ZIP/RAR/7z
│   ├── extractors.py    XLSX/XLS/DOCX/DOC/PDF/CSV/TXT
│   ├── xlsx.py          потоковое чтение XLSX и формул
│   ├── tables.py        контекст строк/столбцов и длинный формат
│   ├── normalize.py     языки, числа, периоды и единицы
│   ├── translations.py  память hy/en/ru и ручные исправления
│   ├── build.py         атомарная сборка DuckDB
│   ├── cache.py         кэш по SHA-256 и сигнатуре разборщиков
│   ├── postprocess.py   согласованные валюты, единицы и value_amd
│   ├── local_translations.py локальная NLLB-200 / CTranslate2
│   ├── lmstudio_translations.py TranslateGemma через LM Studio
│   ├── refresh.py       транзакционное обновление переводов
│   ├── communities.py   общины, марзы и трансферты по общинам
│   ├── toponyms.py      транслитерация армянских топонимов
│   ├── docs.py          инвентари и словарь данных
│   └── snapshot.py      Parquet и ZStandard
├── sql/                 схема, представления и проверки качества
├── scripts/             генерация и выполнение тетрадок
├── data/                источники, каталоги, переводы и база
└── docs/                документация и тетрадки на трёх языках
```

Подробнее: [база данных](docs/ru/database.md), [источники](docs/ru/sources.md), [форматы файлов](docs/ru/files.md), [качество](docs/ru/data_quality.md), [сопровождение](docs/ru/maintenance.md), [словарь данных](docs/data_dictionary.md).

## Лицензия

- Код (`src/`, `scripts/`, `sql/`, `Makefile` и ячейки с кодом в тетрадках) распространяется по [лицензии MIT](LICENSE).
- Данные и документация (база и её слепки, `data/catalog/`, `data/translations/` и `docs/`) распространяются по лицензии [Creative Commons Attribution 4.0 International (CC BY 4.0)](LICENSE-DATA). При использовании указывайте: Armenia state budget reports, Open Data Armenia, <https://github.com/opendataam/arm-budget-reports>.
- Исходные документы в `data/raw/` опубликованы Министерством финансов Армении, и эти лицензии на них не распространяются: права на них принадлежат издателю. Проект сохраняет ссылки и контрольные суммы и не заменяет официальные публикации.
