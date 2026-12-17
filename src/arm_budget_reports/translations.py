import csv
import html
import logging
import re
import time
from collections import defaultdict

import duckdb

from . import config
from .http import Client
from .lmstudio_translations import LMStudioUnavailable
from .normalize import text_id as make_text_id
from .normalize import translation_record
from .utils import clean_text

log = logging.getLogger(__name__)
LABELS_PATH = config.TRANSLATIONS_DIR / "labels.csv"
OVERRIDES_PATH = config.TRANSLATIONS_DIR / "overrides.csv"
FIELDS = ("text_id", "source_lang", "source_text", "hy", "en", "ru", "method", "reviewed", "is_core")
ENDPOINT = "https://translate.googleapis.com/translate_a/single"
CID_TOKEN_RE = re.compile(r"\(cid:\d+\)")


def preserve_untranslatable(record: dict) -> None:
    text = record["source_text"]
    remainder = CID_TOKEN_RE.sub("", text)
    if len(CID_TOKEN_RE.findall(text)) >= 2 and not re.search(r"[^\W\d_]", remainder, re.UNICODE):
        for lang in config.LANGUAGES:
            record[lang] = text
        record.update(method="source_preserved_cid", reviewed=False)
    one_letter = len(re.findall(r"[^\W\d_]", text, re.UNICODE)) == 1
    year_label = bool(re.fullmatch(r"\s*(?:19|20)\d{2}\D*", text))
    missing = any(not record.get(lang) for lang in config.LANGUAGES)
    if missing and re.search(r"(?:ՓԲԸ|ՍՊԸ|ՊՈԱԿ|ՀՈԱԿ|ՁԼԲԸ)", text):
        for lang in config.LANGUAGES:
            record[lang] = text
        record.update(method="proper_name_original", reviewed=False)
        return
    if missing and one_letter and len(text) <= 20 and not year_label:
        for lang in config.LANGUAGES:
            record[lang] = text
        record.update(method="source_preserved_fragment", reviewed=False)


def read_csv(path) -> dict[str, dict]:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as stream:
        return {record["text_id"]: record for record in csv.DictReader(stream) if record.get("text_id")}


def translation_map() -> dict[str, dict]:
    records = read_csv(LABELS_PATH)
    for text_id, override in read_csv(OVERRIDES_PATH).items():
        if not override.get("source_text"):
            continue
        records[text_id] = {**override, "method": "manual_override", "reviewed": "true"}
    return records


def boolean(value) -> bool:
    return value is True or str(value).casefold() in ("1", "true", "yes")


def write_labels(records: dict[str, dict]) -> None:
    LABELS_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = LABELS_PATH.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        for record in sorted(records.values(), key=lambda item: (item.get("source_lang", ""), item.get("source_text", ""))):
            writer.writerow({field: record.get(field, "") for field in FIELDS})
    temporary.replace(LABELS_PATH)


def required_records() -> dict[str, dict]:
    if not config.DUCKDB_PATH.exists():
        raise FileNotFoundError("Run build before translate")
    connection = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    columns = {row[0] for row in connection.execute("DESCRIBE translation").fetchall()}
    scope = "is_core" if "is_core" in columns else "false AS is_core"
    rows = connection.execute(f"""
        SELECT text_id, source_lang, source_text, hy, en, ru, method, reviewed, {scope}
        FROM translation ORDER BY source_lang, source_text
    """).fetchall()
    if "is_core" not in columns:
        from .build import core_translation_ids
        core_ids = core_translation_ids(connection)
    else:
        core_ids = set()
    connection.close()
    records = {row[0]: dict(zip(FIELDS, row)) for row in rows}
    if core_ids:
        for text_id, record in records.items():
            record["is_core"] = text_id in core_ids
    return records


def decode_response(payload) -> str:
    return html.unescape("".join(segment[0] for segment in payload[0] if segment and segment[0]))


def chunks(items: list[tuple[str, dict]], size=30, max_chars=3000):
    batch = []
    length = 0
    for item in items:
        text = item[1]["source_text"]
        if batch and (len(batch) >= size or length + len(text) + 1 > max_chars):
            yield batch
            batch, length = [], 0
        batch.append(item)
        length += len(text) + 1
    if batch:
        yield batch


def request_translation(client: Client, source_lang: str, target_lang: str, texts: list[str]) -> list[str]:
    query = "\n".join(texts)
    for attempt in range(4):
        try:
            response = client.post(ENDPOINT, data={"client": "gtx", "sl": source_lang, "tl": target_lang, "dt": "t", "q": query})
            break
        except RuntimeError as error:
            response = getattr(error.__cause__, "response", None)
            if response is None or response.status_code != 429 or attempt == 3:
                raise
            time.sleep(60 * (attempt + 1))
    translated = decode_response(response.json()).split("\n")
    if len(translated) == len(texts) and all(clean_text(value) for value in translated):
        return [clean_text(value) for value in translated]
    if len(texts) == 1:
        value = clean_text(decode_response(response.json()))
        if not value:
            raise ValueError(f"Empty translation for {texts[0]!r}")
        return [value]
    output = []
    for text in texts:
        output.extend(request_translation(client, source_lang, target_lang, [text]))
    return output


def compose_paths(records: dict[str, dict]) -> int:
    """Fill hierarchical ' > ' labels whose components are all translated already."""
    composed = 0
    for record in records.values():
        if " > " not in record["source_text"]:
            continue
        components = [clean_text(component) for component in record["source_text"].split(" > ") if clean_text(component)]
        component_ids = [make_text_id(component, "und") if translation_record(component) is None else translation_record(component)["text_id"]
                         for component in components]
        for target in config.LANGUAGES:
            if record.get(target):
                continue
            parts = []
            for component, key in zip(components, component_ids):
                value = records.get(key, {}).get(target)
                if not value and translation_record(component) is None:
                    value = component  # numbers and symbols need no translation
                parts.append(value)
            if not all(parts):
                continue
            record[target] = " > ".join(parts)
            methods = {part for part in str(record.get("method") or "").split("+") if part and part != "original"}
            methods.add("composed_from_components")
            record["method"] = "+".join(sorted(methods))
            composed += 1
    return composed


def redo_methods(records: dict[str, dict], methods, in_scope=None, cleared_ids: set | None = None) -> int:
    """Clear the core (or otherwise in-scope) fields that the given machine-translation methods produced, so they are translated again.

    A method name ends with its language pair (``nllb200_ct2_int8_hy_en``); its target field is cleared and the record's id is added
    to ``cleared_ids`` when given.
    Hierarchical labels are cleared in the same languages and composed again from their components."""
    in_scope = in_scope or (lambda record: boolean(record.get("is_core")))
    cleared = 0
    languages = set()
    for record in records.values():
        if not in_scope(record) or " > " in record["source_text"]:
            continue
        parts = [part for part in str(record.get("method") or "").split("+") if part]
        for method in methods:
            target = method.rsplit("_", 1)[-1]
            if method in parts and target in config.LANGUAGES and target != record["source_lang"]:
                record[target] = ""
                parts.remove(method)
                record["method"] = "+".join(parts)
                languages.add(target)
                cleared += 1
                if cleared_ids is not None:
                    cleared_ids.add(record["text_id"])
    for record in records.values():
        methods = str(record.get("method") or "").split("+")
        if " > " in record["source_text"] and (boolean(record.get("is_core")) or "composed_from_components" in methods):
            for target in languages - {record["source_lang"]}:
                record[target] = ""
    return cleared


def labels_used_by(min_observations: int) -> set[str]:
    """Row and column labels used by at least ``min_observations`` numeric observations (counted as for the core)."""
    connection = duckdb.connect(str(config.DUCKDB_PATH), read_only=True)
    rows = connection.execute("""
        SELECT text_id FROM (
            SELECT row_text_id AS text_id, count(*) AS n FROM budget_observation WHERE row_text_id IS NOT NULL GROUP BY 1
            UNION ALL
            SELECT column_text_id AS text_id, count(*) AS n FROM budget_observation WHERE column_text_id IS NOT NULL GROUP BY 1
        ) GROUP BY text_id HAVING sum(n) >= ?
    """, [min_observations]).fetchall()
    connection.close()
    return {row[0] for row in rows}


def prune_labels() -> dict:
    """Drop translation-memory rows the database does not use: neither its labels nor components of its hierarchical labels.

    Rows left by earlier extractions otherwise stay in ``labels.csv`` for good; a label that comes back is translated again."""
    required = required_records()
    memory = read_csv(LABELS_PATH)
    keep = set(required)
    for record in required.values():
        if " > " not in record["source_text"]:
            continue
        for component in record["source_text"].split(" > "):
            component = clean_text(component)
            if component:
                component_record = translation_record(component)
                keep.add(component_record["text_id"] if component_record else make_text_id(component, "und"))
    kept = {text_id: record for text_id, record in memory.items() if text_id in keep}
    missing = len(required.keys() - memory.keys())
    if missing:
        raise RuntimeError(f"{missing} database labels are missing from {LABELS_PATH}; run translate --offline first")
    write_labels(kept)
    log.info("Kept %d of %d translation-memory rows", len(kept), len(memory))
    return {"memory_texts": len(memory), "kept": len(kept), "removed": len(memory) - len(kept)}


def translate(offline: bool = False, local: bool = False, lmstudio: bool = False, redo=(), min_observations: int | None = None,
              redo_all_labels: bool = False) -> dict:
    """Fill missing translations of the core dictionary; ``min_observations`` adds the other labels used that often.

    ``redo_all_labels`` extends ``redo`` to every label of the database: outside the core and ``min_observations`` scope,
    only the fields produced by the ``redo`` methods are translated again."""
    required = required_records()
    existing = translation_map()
    records = {text_id: {**record, "is_core": False} for text_id, record in existing.items() if text_id not in required}
    for text_id, required_record in required.items():
        record = {**required_record, **{key: value for key, value in existing.get(text_id, {}).items() if value not in (None, "")}}
        record.update(text_id=text_id, source_lang=required_record["source_lang"], source_text=required_record["source_text"],
                      is_core=boolean(required_record["is_core"]))
        record[record["source_lang"]] = record["source_text"]
        records[text_id] = record
    if offline:
        composed = compose_paths(records)
        write_labels(records)
        missing = sum(not records[text_id].get(lang) for text_id, record in required.items() if record["is_core"] for lang in config.LANGUAGES)
        return {"texts": len(required), "core_texts": sum(record["is_core"] for record in required.values()), "composed": composed, "missing": missing}

    scope = labels_used_by(min_observations) & records.keys() if min_observations else set()

    def in_scope(record: dict) -> bool:
        return boolean(record.get("is_core")) or record["text_id"] in scope

    path_records = [record for record in records.values() if " > " in record["source_text"]]
    scope_path_records = [record for record in path_records if in_scope(record)]
    for path_record in scope_path_records:
        for component in path_record["source_text"].split(" > "):
            component = clean_text(component)
            if not component:
                continue
            record = translation_record(component)
            if record is None:
                key = make_text_id(component, "und")
                record = {"text_id": key, "source_lang": "und", "source_text": component, "hy": component, "en": component, "ru": component,
                          "method": "original", "reviewed": False, "is_core": True}
            if record["text_id"] not in records:
                saved = existing.get(record["text_id"], {})
                record.update({key: value for key, value in saved.items() if value not in (None, "")})
                record[record["source_lang"]] = record["source_text"]
                records[record["text_id"]] = record
            if boolean(path_record.get("is_core")):
                records[record["text_id"]]["is_core"] = True
            else:
                scope.add(record["text_id"])
    redo_fields = {}
    if redo and redo_all_labels:
        candidates = set(required)
        for text_id in required:  # hierarchical labels are composed from components that may be memory records only
            source_text = records[text_id]["source_text"]
            if " > " not in source_text:
                continue
            for component in source_text.split(" > "):
                component_record = translation_record(clean_text(component))
                if component_record is not None and component_record["text_id"] in records:
                    candidates.add(component_record["text_id"])
        for text_id in candidates:
            record = records[text_id]
            parts = set(str(record.get("method") or "").split("+"))
            targets = {method.rsplit("_", 1)[-1] for method in redo if method in parts}
            if targets and not in_scope(record) and " > " not in record["source_text"]:
                redo_fields[text_id] = targets
        scope.update(redo_fields)
    redone = set()
    if redo:
        log.info("Cleared %d translations made by %s", redo_methods(records, redo, in_scope, redone), ", ".join(redo))

    pending = defaultdict(list)
    for record in records.values():
        if record["text_id"] not in redone:  # a redo translates the cleared fields again and keeps the others
            preserve_untranslatable(record)
        if not in_scope(record):
            methods = {part for part in str(record.get("method") or "").split("+") if part and part != "translation_pending_retry"}
            record["method"] = "+".join(sorted(methods))
    for text_id, record in records.items():
        if not in_scope(record) or " > " in record["source_text"]:
            continue
        for target in config.LANGUAGES:
            if not record.get(target) and target in redo_fields.get(text_id, config.LANGUAGES):
                pending[record["source_lang"], target].append((text_id, record))
    total = sum(len(items) for items in pending.values())
    core_count = sum(boolean(record.get("is_core")) for record in required.values())
    log.info("Translation memory: %d required texts, %d core texts, %d more texts in scope, %d memory texts, %d missing translations",
             len(required), core_count, len(scope), len(records), total)
    client = None if local or lmstudio else Client(delay=0.5)
    local_translator = None
    if lmstudio:
        from .lmstudio_translations import LMStudioTranslator
        local_translator = LMStudioTranslator()
    elif local:
        from .local_translations import create_local_translator
        local_translator = create_local_translator()
    completed = 0
    batches = 0
    failed_batches = 0
    try:
        def fill(groups) -> None:
            nonlocal completed, batches, failed_batches
            ordered_groups = sorted(groups.items(), key=lambda item: (item[0][1] != "en", item[0][0], item[0][1]))
            for (source_lang, target_lang), items in ordered_groups:
                if source_lang not in config.LANGUAGES:
                    raise ValueError(f"Unsupported source language: {source_lang}")
                for batch in chunks(items, size=256 if local else 64 if lmstudio else 30,
                                    max_chars=20000 if local else 8000 if lmstudio else 3000):
                    batches += 1
                    try:
                        if local or lmstudio:
                            translated = local_translator.translate_records(batch, source_lang, target_lang)
                        else:
                            translated = request_translation(client, source_lang, target_lang, [record["source_text"] for _, record in batch])
                    except LMStudioUnavailable:
                        raise
                    except Exception as error:
                        failed_batches += 1
                        log.error("Batch will be retried on the next run: %s", error)
                        for _, record in batch:
                            methods = {part for part in str(record.get("method") or "").split("+") if part and part != "original"}
                            methods.add("translation_pending_retry")
                            record["method"] = "+".join(sorted(methods))
                        continue
                    for (text_id, record), value in zip(batch, translated):
                        if not value:  # the local model gave no usable translation; keep the label untranslated
                            methods = {part for part in str(record.get("method") or "").split("+") if part and part != "original"}
                            methods.add("translation_pending_retry")
                            record["method"] = "+".join(sorted(methods))
                            continue
                        record[target_lang] = str(value)
                        methods = {part for part in str(record.get("method") or "").split("+") if part and part not in ("original", "translation_pending_retry")}
                        if local or lmstudio:  # a value with its own method is the source text kept after a rejected translation
                            methods.add(f"{getattr(value, 'method', local_translator.method_prefix)}_{source_lang}_{target_lang}")
                        else:
                            methods.add(f"google_{source_lang}_{target_lang}")
                        record["method"] = "+".join(sorted(methods))
                        record["reviewed"] = boolean(record.get("reviewed"))
                        completed += 1
                    if batches % 20 == 0 or completed == total:
                        write_labels(records)
                        log.info("Translated %d/%d missing strings", completed, total)

        fill(pending)
        composed = compose_paths(records)
        write_labels(records)
        fallback = defaultdict(list)
        for text_id in required:
            record = records[text_id]
            if not in_scope(record):
                continue
            for target in config.LANGUAGES:
                if not record.get(target) and target in redo_fields.get(text_id, config.LANGUAGES):
                    fallback[record["source_lang"], target].append((text_id, record))
        total += sum(len(items) for items in fallback.values())
        fill(fallback)
    finally:
        for record in records.values():
            if all(record.get(lang) for lang in config.LANGUAGES):
                methods = {part for part in str(record.get("method") or "").split("+") if part and part != "translation_pending_retry"}
                record["method"] = "+".join(sorted(methods))
        write_labels(records)
    missing = sum(not records[text_id].get(lang) for text_id, record in required.items() if record["is_core"] for lang in config.LANGUAGES)
    noncore_missing = sum(not records[text_id].get(lang) for text_id, record in required.items() if not record["is_core"] for lang in config.LANGUAGES)
    return {"texts": len(required), "core_texts": core_count, "component_texts": len(records), "translated": completed,
            "composed": composed, "missing": missing, "noncore_missing": noncore_missing, "failed_batches": failed_batches}
