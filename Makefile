VENV ?= .venv
VENV_BIN = $(if $(wildcard $(VENV)/Scripts/python.exe),$(VENV)/Scripts,$(VENV)/bin)
PY ?= $(if $(wildcard $(VENV_BIN)/python.exe),$(VENV_BIN)/python.exe,$(if $(wildcard $(VENV_BIN)/python),$(VENV_BIN)/python,python))
UV := $(shell command -v uv 2>/dev/null)
RUN = PYTHONPATH=src $(PY) -m arm_budget_reports
NOTEBOOK_LANG := $(if $(filter en hy ru,$(LANG)),$(LANG),en)
LMSTUDIO_MODEL ?= translategemma-12b-it
LMSTUDIO_FALLBACK_MODEL ?=
LMSTUDIO_URL ?= http://127.0.0.1:1234/v1
LMSTUDIO_WORKERS ?= 2

.PHONY: help install install-local-translate prepare-local-translate all catalog fetch extract build translate translate-local translate-lmstudio refresh-translations prune-translations docs notebooks-generate notebook lab snapshot decompress qc lint clean

help:
	@echo "make install    create $(VENV) and install the package"
	@echo "make all        catalog -> fetch -> extract -> build -> translate -> translation refresh -> docs -> notebooks -> snapshot"
	@echo "make catalog    archive the three Ministry pages and collect file URLs"
	@echo "make fetch      download every catalogued source file"
	@echo "make extract    safely extract ZIP, RAR and 7z members"
	@echo "make build      rebuild DuckDB from the local source snapshot"
	@echo "make translate  fill missing core hy/en/ru translations; use OFFLINE=1 for a local-only run"
	@echo "make translate-local fill core translations with pinned local NLLB-200 / CTranslate2"
	@echo "make translate-lmstudio fill core translations with LM Studio TranslateGemma 12B; REDO=<method> translates fields of that method again, MIN_OBSERVATIONS=N adds labels used N+ times, REDO_ALL=1 applies REDO to every label"
	@echo "make prune-translations drop translation-memory rows the database no longer uses"
	@echo "make docs       generate inventories, coverage tables and the data dictionary"
	@echo "make notebook   execute and save docs/{en,hy,ru}/examples.ipynb"
	@echo "make lab        open a notebook (LANG=en, hy or ru)"
	@echo "make snapshot   export tables/views to Parquet and compress DuckDB"
	@echo "make qc         show database quality checks"

install:
ifdef UV
	$(UV) venv --allow-existing --python 3.12 $(VENV)
	$(UV) pip install --python "$(PY)" -e '.[dev,notebook]'
else
	python -m venv $(VENV)
	$(PY) -m pip install -e '.[dev,notebook]'
endif

install-local-translate:
ifdef UV
	$(UV) pip install --python "$(PY)" -e '.[local-translate]'
else
	$(PY) -m pip install -e '.[local-translate]'
endif

all: catalog fetch extract build translate refresh-translations docs notebook snapshot qc

catalog:
	$(RUN) catalog

fetch:
	$(RUN) fetch

extract:
	$(RUN) extract

build:
	$(RUN) build

translate:
	$(RUN) translate $(if $(filter 1 true yes,$(OFFLINE)),--offline,)

prepare-local-translate:
	test -f data/cache/ct2/nllb-200-distilled-600M/model.bin || HF_HOME="$(CURDIR)/data/cache/huggingface" $(VENV_BIN)/ct2-transformers-converter --model facebook/nllb-200-distilled-600M --revision f8d333a098d19b4fd9a8b18f94170487ad3f821d --output_dir "$(CURDIR)/data/cache/ct2/nllb-200-distilled-600M" --quantization int8

translate-local: prepare-local-translate
	$(RUN) translate --local

translate-lmstudio:
	lms server start
	-lms unload $(LMSTUDIO_MODEL)
	$(if $(LMSTUDIO_FALLBACK_MODEL),-lms unload $(LMSTUDIO_FALLBACK_MODEL),)
	lms load $(LMSTUDIO_MODEL) --parallel $(LMSTUDIO_WORKERS) --ttl 86400
	$(if $(LMSTUDIO_FALLBACK_MODEL),lms load $(LMSTUDIO_FALLBACK_MODEL) --parallel 2 --ttl 86400,)
	LMSTUDIO_MODEL=$(LMSTUDIO_MODEL) LMSTUDIO_FALLBACK_MODEL=$(LMSTUDIO_FALLBACK_MODEL) LMSTUDIO_URL=$(LMSTUDIO_URL) LMSTUDIO_WORKERS=$(LMSTUDIO_WORKERS) $(RUN) translate --lmstudio $(foreach method,$(REDO),--redo $(method)) $(if $(MIN_OBSERVATIONS),--min-observations $(MIN_OBSERVATIONS),) $(if $(filter 1 true yes,$(REDO_ALL)),--redo-all-labels,)

refresh-translations:
	$(RUN) refresh-translations

prune-translations:
	$(RUN) prune-translations

docs:
	$(RUN) docs

notebooks-generate:
	$(PY) scripts/generate_notebooks.py

notebook:
	$(PY) scripts/run_notebook.py

lab:
	$(VENV_BIN)/jupyter trust docs/$(NOTEBOOK_LANG)/examples.ipynb
	$(VENV_BIN)/jupyter lab --config scripts/jupyter_lab_config.py docs/$(NOTEBOOK_LANG)/examples.ipynb

snapshot:
	$(RUN) snapshot

decompress:
	$(RUN) decompress

qc:
	$(RUN) qc

lint:
	$(PY) -m ruff check src scripts

clean:
	rm -f data/arm_budget_reports.duckdb data/*.building.duckdb data/*.decompressing.duckdb data/*.duckdb.wal
