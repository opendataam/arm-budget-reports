import logging
import re
from urllib.parse import unquote, urldefrag, urljoin, urlparse, urlunparse

from lxml import html

from . import config
from .http import Client
from .utils import clean_text, read_json, sha256_bytes, stable_id, utc_now, write_json

log = logging.getLogger(__name__)
YEAR_RE = re.compile(r"(?:19|20)\d{2}")


def canonical_url(url: str, base: str | None = None) -> str:
    url = urldefrag(urljoin(base or config.BASE_URL, url.strip()))[0]
    parsed = urlparse(url)
    host = parsed.netloc.lower().removeprefix("www.")
    return urlunparse(("https", host, unquote(parsed.path), parsed.params, parsed.query, ""))


def original_filename(url: str) -> str:
    return unquote(urlparse(url).path.rsplit("/", 1)[-1])


def page_year(title: str, url: str) -> int | None:
    match = YEAR_RE.search(title) or YEAR_RE.search(url)
    return int(match.group()) if match else None


def infer_family(title: str) -> str:
    value = title.casefold()
    if "մեթոդական" in value or "методическ" in value or "methodolog" in value:
        return "methodology"
    if "ուսումնասիր" in value or "presentation" in value or "презентац" in value:
        return "study"
    if any(word in value for word in ("կատարումն ապահով", "катарումն ապահով", "мероприят", "implementation")):
        return "implementation"
    if "ուղերձ" in value or "послан" in value or "message" in value:
        return "budget_message_annexes" if any(word in value for word in ("հավելված", "прилож", "annex")) else "budget_message"
    if any(word in value for word in ("բացատր", "поясн", "explanatory")):
        return "explanatory_annexes" if any(word in value for word in ("հավելված", "прилож", "annex")) else "explanatory_note"
    if any(word in value for word in ("օրենք", "закон", "law")):
        return "budget_law_annexes" if any(word in value for word in ("հավելված", "прилож", "annex")) else "budget_law"
    if any(word in value for word in ("հավելված", "прилож", "annex")):
        return "annexes"
    if "hamarot" in value or "համառոտ" in value or "кратк" in value or "summary" in value:
        return "citizens_budget"
    return "other"


def content_tree(page: bytes, url: str):
    try:
        tree = html.fromstring(page, base_url=url)
    except Exception as error:
        raise ValueError(f"Invalid HTML at {url}: {error}") from error
    content = tree.xpath("//div[contains(concat(' ', normalize-space(@class), ' '), ' content ')]")
    if not content:
        raise ValueError(f"Main content container not found: {url}")
    return tree, content[0]


def crawl(client: Client | None = None) -> dict:
    client = client or Client()
    queue = [(lang, url, None) for lang, url in config.START_PAGES.items()]
    queued = {(lang, canonical_url(url)) for lang, url, _ in queue}
    pages: dict[tuple[str, str], dict] = {}
    links: dict[str, dict] = {}
    files: dict[str, dict] = {}
    contexts: dict[str, dict] = {}

    while queue:
        lang, url, parent_id = queue.pop(0)
        url = canonical_url(url)
        page_id = stable_id("page", url)
        response = client.get(url)
        raw = response.content
        tree, content = content_tree(raw, url)
        title = clean_text(" ".join(tree.xpath("//title/text()")))
        heading = clean_text(" ".join(content.xpath(".//h1[1]//text()"))) or title
        year = page_year(heading if parent_id else "", url) if parent_id else None
        is_draft = bool(parent_id and re.search(r"նախագիծ|проект|draft", heading, re.IGNORECASE))
        page_path = config.PAGES_DIR / f"{lang}_{page_id}.html"
        page_path.parent.mkdir(parents=True, exist_ok=True)
        page_path.write_bytes(raw)
        pages[lang, url] = {
            "page_id": page_id, "lang": lang, "url": url, "parent_page_id": parent_id,
            "title": heading, "budget_year": year, "is_draft": is_draft,
            "fetched_at": utc_now(), "sha256": sha256_bytes(raw),
            "local_path": page_path.relative_to(config.ROOT).as_posix(),
        }
        log.info("Catalogued %s: %s", lang, heading or url)

        for order, anchor in enumerate(content.xpath(".//a[@href]"), 1):
            target = canonical_url(anchor.get("href"), url)
            link_title = clean_text(" ".join(anchor.itertext()))
            parsed = urlparse(target)
            if parsed.netloc != "minfin.am":
                continue
            extension = unquote(parsed.path).rsplit(".", 1)[-1].lower() if "." in parsed.path.rsplit("/", 1)[-1] else ""
            if extension in config.FILE_EXTENSIONS:
                file_id = stable_id("file", target)
                filename = original_filename(target)
                old_files = read_json(config.CATALOG_DIR / "files.json", [])
                old = next((item for item in old_files if item["file_id"] == file_id), {})
                files[file_id] = {
                    "file_id": file_id, "url": target, "original_filename": filename,
                    "ext": extension, "size_bytes": old.get("size_bytes"), "sha256": old.get("sha256"),
                    "downloaded_at": old.get("downloaded_at"), "download_status": old.get("download_status", "pending"),
                    "download_error": None, "local_path": f"data/raw/downloads/{file_id}.{extension}",
                }
                link_id = stable_id("link", f"{page_id}|{order}|{target}")
                links[link_id] = {
                    "link_id": link_id, "page_id": page_id, "file_id": file_id, "link_order": order,
                    "title": link_title, "family": infer_family(link_title or filename),
                }
                context_year = year or page_year(link_title, filename)
                context_id = stable_id("context", f"{file_id}|{context_year}|{is_draft}")
                contexts[context_id] = {
                    "context_id": context_id, "file_id": file_id, "budget_year": context_year,
                    "is_draft": is_draft or bool(re.search(r"նախագիծ|проект|draft", link_title, re.IGNORECASE)),
                }
            elif "/page/" in parsed.path and parent_id is None and YEAR_RE.search(link_title + " " + parsed.path):
                key = (lang, target)
                if key not in queued:
                    queue.append((lang, target, page_id))
                    queued.add(key)

    write_json(config.CATALOG_DIR / "pages.json", sorted(pages.values(), key=lambda item: (item["lang"], item["budget_year"] or 0, item["url"])))
    write_json(config.CATALOG_DIR / "links.json", sorted(links.values(), key=lambda item: item["link_id"]))
    write_json(config.CATALOG_DIR / "files.json", sorted(files.values(), key=lambda item: item["file_id"]))
    write_json(config.CATALOG_DIR / "contexts.json", sorted(contexts.values(), key=lambda item: item["context_id"]))
    result = {"pages": len(pages), "links": len(links), "files": len(files), "contexts": len(contexts)}
    log.info("Catalogue complete: %s", result)
    return result
