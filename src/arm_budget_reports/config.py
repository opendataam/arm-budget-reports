import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
CATALOG_DIR = DATA_DIR / "catalog"
RAW_DIR = DATA_DIR / "raw"
PAGES_DIR = RAW_DIR / "pages"
DOWNLOADS_DIR = RAW_DIR / "downloads"
EXTRACTED_DIR = RAW_DIR / "extracted"
TRANSLATIONS_DIR = DATA_DIR / "translations"
CACHE_DIR = DATA_DIR / "cache" / "parsed"
DOCS_DIR = ROOT / "docs"
SQL_DIR = ROOT / "sql"
DUCKDB_PATH = DATA_DIR / "arm_budget_reports.duckdb"

BASE_URL = "https://minfin.am"
START_PAGES = {
    "hy": f"{BASE_URL}/hy/page/petakan_byuj/",
    "ru": f"{BASE_URL}/ru/page/gosudarstvennyi_byudzhe/",
    "en": f"{BASE_URL}/en/page/state_budge",
}
LANGUAGES = ("hy", "en", "ru")
FILE_EXTENSIONS = {"zip", "rar", "7z", "pdf", "doc", "docx", "xls", "xlsx", "csv", "txt", "rtf"}
ARCHIVE_EXTENSIONS = {"zip", "rar", "7z"}
USER_AGENT = "arm-budget-reports/0.1 (public budget data archival; https://minfin.am)"
# Processes that extract source files in parallel during the build.
WORKERS = int(os.environ.get("ARM_BUDGET_WORKERS", max(1, min(8, (os.cpu_count() or 2) - 2))))
