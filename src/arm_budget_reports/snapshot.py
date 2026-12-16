import logging
import shutil

import duckdb
import zstandard

from . import config
from .utils import read_json, sha256_file, utc_now, write_json

log = logging.getLogger(__name__)


def export() -> dict:
    if not config.DUCKDB_PATH.exists():
        raise FileNotFoundError("Build the database first")
    output = config.DATA_DIR / "parquet"
    temporary = config.DATA_DIR / "parquet.building"
    if temporary.exists():
        shutil.rmtree(temporary)
    temporary.mkdir(parents=True)
    connection = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    objects = connection.execute("""
        SELECT table_name, 'table' AS kind FROM duckdb_tables() WHERE schema_name = 'main'
        UNION ALL
        SELECT view_name, 'view' FROM duckdb_views() WHERE schema_name = 'main' AND NOT internal
        ORDER BY 1
    """).fetchall()
    records = []
    for name, kind in objects:
        path = temporary / f"{name}.parquet"
        quoted = name.replace('"', '""')
        connection.execute(f'COPY (SELECT * FROM "{quoted}") TO ? (FORMAT PARQUET, COMPRESSION ZSTD)', [str(path)])
        expected = connection.execute(f'SELECT count(*) FROM "{quoted}"').fetchone()[0]
        actual = connection.execute("SELECT count(*) FROM read_parquet(?)", [str(path)]).fetchone()[0]
        difference = connection.execute(f'''
            SELECT count(*) FROM (
                SELECT * FROM "{quoted}" EXCEPT ALL SELECT * FROM read_parquet(?)
                UNION ALL
                SELECT * FROM read_parquet(?) EXCEPT ALL SELECT * FROM "{quoted}"
            )
        ''', [str(path), str(path)]).fetchone()[0]
        if expected != actual or difference:
            raise RuntimeError(f"Parquet verification failed for {name}")
        columns = [{"name": row[0], "type": row[1]} for row in connection.execute(f'DESCRIBE "{quoted}"').fetchall()]
        records.append({"name": name, "kind": kind, "rows": expected, "columns": columns, "size_bytes": path.stat().st_size, "sha256": sha256_file(path)})
    connection.close()
    source_hash = sha256_file(config.DUCKDB_PATH)
    compressed = config.DATA_DIR / "arm_budget_reports.duckdb.zst"
    temporary_compressed = compressed.with_suffix(".tmp")
    compressor = zstandard.ZstdCompressor(level=19)
    with config.DUCKDB_PATH.open("rb") as source, temporary_compressed.open("wb") as target:
        compressor.copy_stream(source, target)
    with temporary_compressed.open("rb") as stream:
        decompressor = zstandard.ZstdDecompressor()
        with decompressor.stream_reader(stream) as reader:
            import hashlib
            digest = hashlib.sha256()
            for chunk in iter(lambda: reader.read(1024 * 1024), b""):
                digest.update(chunk)
    if digest.hexdigest() != source_hash:
        raise RuntimeError("Compressed DuckDB verification failed")
    temporary_compressed.replace(compressed)
    manifest = {
        "created_at": utc_now(), "duckdb": {"path": config.DUCKDB_PATH.name, "size_bytes": config.DUCKDB_PATH.stat().st_size, "sha256": source_hash},
        "compressed_duckdb": {"path": compressed.name, "size_bytes": compressed.stat().st_size, "sha256": sha256_file(compressed), "compression": "zstd-19"},
        "objects": records,
    }
    write_json(temporary / "manifest.json", manifest)
    previous = config.DATA_DIR / "parquet.previous"
    if previous.exists():
        shutil.rmtree(previous)
    if output.exists():
        output.replace(previous)
    temporary.replace(output)
    if previous.exists():
        shutil.rmtree(previous)
    log.info("Exported %d objects and compressed the database", len(records))
    return {"objects": len(records), "duckdb_sha256": source_hash}


def decompress() -> None:
    compressed = config.DATA_DIR / "arm_budget_reports.duckdb.zst"
    manifest = read_json(config.DATA_DIR / "parquet" / "manifest.json", {})
    if config.DUCKDB_PATH.exists():
        raise FileExistsError("Refusing to overwrite an existing DuckDB; run make clean first")
    temporary = config.DATA_DIR / "arm_budget_reports.decompressing.duckdb"
    decompressor = zstandard.ZstdDecompressor()
    with compressed.open("rb") as source, temporary.open("wb") as target:
        decompressor.copy_stream(source, target)
    if sha256_file(temporary) != manifest["duckdb"]["sha256"]:
        temporary.unlink(missing_ok=True)
        raise RuntimeError("Restored DuckDB checksum does not match the manifest")
    temporary.replace(config.DUCKDB_PATH)
