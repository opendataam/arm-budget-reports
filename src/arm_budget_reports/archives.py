import logging
import shutil
import stat
import subprocess
import zipfile
from pathlib import Path, PurePosixPath

import py7zr

from . import config
from .utils import read_json, sha256_file, stable_id, write_json

log = logging.getLogger(__name__)


def safe_member_name(name: str) -> str:
    normalized = name.replace("\\", "/")
    path = PurePosixPath(normalized)
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError(f"Unsafe archive member path: {name!r}")
    if any(":" in part for part in path.parts):
        raise ValueError(f"Unsupported archive member path: {name!r}")
    return path.as_posix()


def extract_zip(path: Path, destination: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"Symbolic links are not accepted in archives: {info.filename}")
            member = safe_member_name(info.filename)
            target = destination / member
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)


def extract_rar(path: Path, destination: Path) -> None:
    executable = shutil.which("unrar")
    if not executable:
        raise RuntimeError("RAR extraction requires `unrar` on PATH (for example, `brew install unrar`)")
    result = subprocess.run([executable, "x", "-idq", "-o+", str(path), str(destination) + "/"], capture_output=True, text=True, timeout=600, check=False)
    if result.returncode:
        raise RuntimeError(f"unrar failed for {path}: {result.stdout} {result.stderr}")


def extract_7z(path: Path, destination: Path) -> None:
    with py7zr.SevenZipFile(path) as archive:
        for name in archive.getnames():
            safe_member_name(name)
        archive.extractall(destination)


def unpack(path: Path, extension: str, destination: Path) -> None:
    if destination.exists():
        shutil.rmtree(destination)
    destination.mkdir(parents=True, exist_ok=True)
    if extension == "zip":
        extract_zip(path, destination)
    elif extension == "rar":
        extract_rar(path, destination)
    elif extension == "7z":
        extract_7z(path, destination)
    else:
        raise ValueError(f"Unsupported archive extension: {extension}")


def extract_all() -> dict:
    direct = read_json(config.CATALOG_DIR / "files.json", [])
    if not direct:
        raise RuntimeError("The source catalogue is empty; run catalog and fetch first")
    direct_by_id = {record["file_id"]: record for record in direct}
    members: dict[str, dict] = {}
    archive_records: dict[str, dict] = {}
    queue = []
    for record in direct:
        if record["ext"] not in config.ARCHIVE_EXTENSIONS:
            continue
        if record.get("download_status") != "downloaded":
            archive_records[record["file_id"]] = {"file_id": record["file_id"], "status": "unavailable", "error": record.get("download_error"), "member_count": 0}
            continue
        queue.append((record["file_id"], record["file_id"], record["file_id"], record["url"], config.ROOT / record["local_path"], record["ext"], "", 0))

    while queue:
        archive_id, parent_id, root_id, source_url, path, extension, parent_archive_path, depth = queue.pop(0)
        destination = config.EXTRACTED_DIR / archive_id
        record = {"file_id": archive_id, "status": "extracted", "error": None, "member_count": 0}
        archive_records[archive_id] = record
        try:
            if depth > 5:
                raise ValueError("Maximum nested archive depth exceeded")
            unpack(path, extension, destination)
            extracted_files = sorted(item for item in destination.rglob("*") if item.is_file())
            for extracted in extracted_files:
                if extracted.is_symlink() or not extracted.resolve().is_relative_to(destination.resolve()):
                    raise ValueError(f"Unsafe extracted path: {extracted}")
                member_name = extracted.relative_to(destination).as_posix()
                member_id = stable_id("member", f"{archive_id}/{member_name}")
                member_extension = extracted.suffix.lower().lstrip(".")
                archive_path = f"{parent_archive_path}/{member_name}" if parent_archive_path else member_name
                root = direct_by_id[root_id]
                members[member_id] = {
                    "file_id": member_id, "parent_file_id": parent_id, "root_file_id": root_id,
                    "url": source_url, "original_filename": extracted.name, "ext": member_extension,
                    "archive_path": archive_path, "archive_depth": depth + 1,
                    "size_bytes": extracted.stat().st_size, "sha256": sha256_file(extracted),
                    "local_path": extracted.relative_to(config.ROOT).as_posix(),
                    "family": root.get("family"),
                }
                record["member_count"] += 1
                if member_extension in config.ARCHIVE_EXTENSIONS:
                    queue.append((member_id, member_id, root_id, source_url, extracted, member_extension, archive_path, depth + 1))
            log.info("Extracted %s: %d members", path.name, record["member_count"])
        except Exception as error:
            record.update(status="failed", error=str(error))
            log.error("Archive %s: %s", path, error)

    write_json(config.CATALOG_DIR / "members.json", sorted(members.values(), key=lambda item: item["file_id"]))
    write_json(config.CATALOG_DIR / "archives.json", sorted(archive_records.values(), key=lambda item: item["file_id"]))
    return {"archives": len(archive_records), "members": len(members), "failures": sum(item["status"] == "failed" for item in archive_records.values())}
