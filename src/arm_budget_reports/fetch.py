import logging
import zipfile

from . import config
from .http import Client
from .utils import read_json, utc_now, write_json

log = logging.getLogger(__name__)


def validate_download(path, extension: str) -> None:
    with path.open("rb") as stream:
        signature = stream.read(8)
    if signature.lstrip().lower().startswith(b"<!doctype") or signature.lstrip().lower().startswith(b"<html"):
        raise ValueError(f"HTML error page saved as {extension}: {path}")
    if extension == "zip" and not zipfile.is_zipfile(path):
        raise ValueError(f"Invalid ZIP archive: {path}")
    if extension == "xlsx" and not zipfile.is_zipfile(path):
        raise ValueError(f"Invalid XLSX package: {path}")
    if extension == "rar" and not (signature.startswith(b"Rar!")):
        raise ValueError(f"Invalid RAR archive: {path}")
    if extension == "pdf" and not signature.startswith(b"%PDF"):
        raise ValueError(f"Invalid PDF document: {path}")


def download_all(client: Client | None = None) -> dict:
    client = client or Client()
    files = read_json(config.CATALOG_DIR / "files.json", [])
    if not files:
        raise RuntimeError("The source catalogue is empty; run catalog first")
    config.DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    failures = []
    for index, record in enumerate(files, 1):
        path = config.ROOT / record["local_path"]
        if path.exists() and record.get("sha256"):
            record["download_status"] = "downloaded"
            log.info("[%d/%d] kept %s", index, len(files), record["original_filename"])
            continue
        try:
            size, checksum = client.download(record["url"], path)
            validate_download(path, record["ext"])
            record.update(size_bytes=size, sha256=checksum, downloaded_at=utc_now(), download_status="downloaded", download_error=None)
            log.info("[%d/%d] downloaded %.1f MiB %s", index, len(files), size / 1024 / 1024, record["original_filename"])
        except Exception as error:
            record.update(download_status="failed", download_error=str(error))
            failures.append(record["url"])
            log.error("[%d/%d] %s", index, len(files), error)
        write_json(config.CATALOG_DIR / "files.json", files)
    log.info("Downloaded source collection: %d files, %d failures", len(files) - len(failures), len(failures))
    return {"files": len(files), "failures": failures}
