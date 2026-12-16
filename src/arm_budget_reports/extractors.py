import csv
import logging
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import xlrd
from lxml import etree

from .normalize import parse_number
from .xlsx import Workbook

log = logging.getLogger(__name__)
W_NS = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
W = f"{{{W_NS['w']}}}"
A_NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


@dataclass
class ParsedDocument:
    tables: list[dict] = field(default_factory=list)
    blocks: list[dict] = field(default_factory=list)
    status: str = "parsed"

    def add_table(self, name: str, source_kind: str, location: str, rows: dict[int, dict[int, object]]) -> None:
        self.tables.append({"name": name, "source_kind": source_kind, "source_location": location, "rows": rows})

    def add_block(self, source_kind: str, location: str, text: str) -> None:
        if text and text.strip():
            self.blocks.append({"source_kind": source_kind, "source_location": location, "source_text": text.strip()})


def decode_xls_cell(book, cell):
    if cell.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK):
        return None
    if cell.ctype == xlrd.XL_CELL_DATE:
        try:
            parts = xlrd.xldate.xldate_as_tuple(cell.value, book.datemode)
            return f"{parts[0]:04d}-{parts[1]:02d}-{parts[2]:02d}" + (f" {parts[3]:02d}:{parts[4]:02d}:{parts[5]:02d}" if any(parts[3:]) else "")
        except (ValueError, OverflowError):
            return cell.value
    if cell.ctype == xlrd.XL_CELL_BOOLEAN:
        return bool(cell.value)
    if cell.ctype == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(cell.value, str(cell.value))
    return cell.value


def parse_xlsx(path: Path) -> ParsedDocument:
    result = ParsedDocument()
    with Workbook(path) as workbook:
        for sheet in workbook.sheets:
            rows: dict[int, dict[int, object]] = {}
            formulas: dict[tuple[int, int], str] = {}
            for cell in workbook.iter_cells(sheet):
                if cell.value is not None or cell.formula:
                    rows.setdefault(cell.row, {})[cell.col] = cell.value
                if cell.formula:
                    formulas[cell.row, cell.col] = cell.formula
            result.add_table(sheet["name"], "xlsx", f"sheet:{sheet['name']}", rows)
            result.tables[-1]["formulas"] = formulas
    return result


def parse_spreadsheetml(path: Path) -> ParsedDocument:
    ns = {"ss": "urn:schemas-microsoft-com:office:spreadsheet"}
    key = f"{{{ns['ss']}}}"
    result = ParsedDocument()
    root = etree.parse(str(path)).getroot()
    for sheet in root.xpath(".//ss:Worksheet", namespaces=ns):
        name = sheet.get(key + "Name") or f"Sheet {len(result.tables) + 1}"
        rows = {}
        formulas = {}
        row_num = 0
        for row in sheet.xpath("./ss:Table/ss:Row", namespaces=ns):
            row_num = int(row.get(key + "Index", row_num + 1))
            col_num = 0
            for cell in row.findall("ss:Cell", ns):
                col_num = int(cell.get(key + "Index", col_num + 1))
                start = col_num
                # A merged cell occupies MergeAcross further columns; the next cell without ss:Index starts after them.
                col_num += int(cell.get(key + "MergeAcross", 0) or 0)
                data = cell.find("ss:Data", ns)
                if data is None:
                    continue
                value_type = data.get(key + "Type")
                raw = "".join(data.itertext())
                if value_type == "Number":
                    value = float(raw)
                elif value_type == "Boolean":
                    value = raw == "1"
                else:
                    value = raw
                rows.setdefault(row_num, {})[start] = value
                formula = cell.get(key + "Formula")
                if formula:
                    formulas[row_num, start] = formula
        result.add_table(name, "xls", f"sheet:{name}", rows)
        result.tables[-1]["formulas"] = formulas
    return result


def parse_xls(path: Path) -> ParsedDocument:
    result = ParsedDocument()
    book = xlrd.open_workbook(path, on_demand=True)
    try:
        for sheet in book.sheets():
            rows = {}
            for row_num in range(sheet.nrows):
                for col_num in range(sheet.ncols):
                    value = decode_xls_cell(book, sheet.cell(row_num, col_num))
                    if value not in (None, ""):
                        rows.setdefault(row_num + 1, {})[col_num + 1] = value
            result.add_table(sheet.name, "xls", f"sheet:{sheet.name}", rows)
    finally:
        book.release_resources()
    return result


def word_text(node) -> str:
    paragraphs = [node] if node.tag == W + "p" else node.xpath(".//w:p", namespaces=W_NS)
    output = []
    for paragraph in paragraphs:
        parts = []
        for item in paragraph.iter():
            if item.tag == W + "t":
                parts.append(item.text or "")
            elif item.tag == W + "tab":
                parts.append("\t")
            elif item.tag in (W + "br", W + "cr"):
                parts.append("\n")
        output.append("".join(parts))
    return "\n".join(output).strip()


def parse_docx(path: Path) -> ParsedDocument:
    result = ParsedDocument()
    with zipfile.ZipFile(path) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    body = root.find("w:body", W_NS)
    paragraph_index = 0
    for child in body:
        if child.tag == W + "p":
            text = word_text(child)
            if text:
                paragraph_index += 1
                result.add_block("docx_paragraph", f"paragraph:{paragraph_index}", text)
        elif child.tag == W + "tbl":
            table_index = len(result.tables) + 1
            rows = {}
            for row_index, row in enumerate(child.findall("w:tr", W_NS), 1):
                # Grid columns: gridBefore skips leading columns and gridSpan widens a merged cell.
                col_index = 1 + int(row.xpath("string(./w:trPr/w:gridBefore/@w:val)", namespaces=W_NS) or 0)
                for cell in row.findall("w:tc", W_NS):
                    span = int(cell.xpath("string(./w:tcPr/w:gridSpan/@w:val)", namespaces=W_NS) or 1)
                    text = word_text(cell)
                    if text:
                        rows.setdefault(row_index, {})[col_index] = text
                        if parse_number(text) is None:
                            result.add_block("docx_table_cell", f"table:{table_index};cell:{row_index},{col_index}", text)
                    col_index += max(span, 1)
            result.add_table(f"Table {table_index}", "docx", f"table:{table_index}", rows)
    return result


def parse_pptx(path: Path) -> ParsedDocument:
    import re

    result = ParsedDocument()
    with zipfile.ZipFile(path) as archive:
        slides = sorted((name for name in archive.namelist() if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)), key=lambda name: int(re.search(r"\d+", Path(name).stem).group()))
        for slide_index, name in enumerate(slides, 1):
            root = etree.fromstring(archive.read(name))
            texts = [clean for node in root.xpath(".//a:p", namespaces=A_NS) if (clean := "".join(node.xpath(".//a:t/text()", namespaces=A_NS)).strip())]
            if texts:
                result.add_block("pptx_slide", f"slide:{slide_index}", "\n".join(texts))
            for table_index, table in enumerate(root.xpath(".//a:tbl", namespaces=A_NS), 1):
                rows = {}
                for row_index, row in enumerate(table.findall("a:tr", A_NS), 1):
                    for col_index, cell in enumerate(row.findall("a:tc", A_NS), 1):
                        value = "".join(cell.xpath(".//a:t/text()", namespaces=A_NS)).strip()
                        if value:
                            rows.setdefault(row_index, {})[col_index] = value
                if rows:
                    result.add_table(f"Slide {slide_index}, table {table_index}", "pptx", f"slide:{slide_index};table:{table_index}", rows)
    if not result.blocks and not result.tables:
        result.status = "no_text"
    return result


def parse_pdf(path: Path) -> ParsedDocument:
    """Page texts and ruled tables of a PDF (see ``pdf_tables``)."""
    from .pdf_tables import parse_pdf as parse_pdf_tables

    result = ParsedDocument()
    parse_pdf_tables(path, result)
    if not result.blocks and not result.tables:
        result.status = "no_text"
    return result


def parse_csv(path: Path) -> ParsedDocument:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-16", "cp1251"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = {}
    for row_index, row in enumerate(csv.reader(text.splitlines(), dialect), 1):
        for col_index, value in enumerate(row, 1):
            if value.strip():
                rows.setdefault(row_index, {})[col_index] = value.strip()
    result = ParsedDocument()
    result.add_table(path.stem, "csv", "file", rows)
    return result


def parse_text(path: Path, extension: str) -> ParsedDocument:
    result = ParsedDocument()
    if extension in ("doc", "rtf"):
        executable = shutil.which("textutil")
        if executable:
            completed = subprocess.run([executable, "-convert", "txt", "-stdout", str(path)], capture_output=True, timeout=300, check=False)
            if completed.returncode:
                raise RuntimeError(completed.stderr.decode("utf-8", errors="replace"))
            text = completed.stdout.decode("utf-8", errors="replace")
        else:
            executable = shutil.which("antiword") if extension == "doc" else None
            if not executable:
                raise RuntimeError(f"{extension.upper()} extraction requires macOS textutil or antiword")
            completed = subprocess.run([executable, str(path)], capture_output=True, timeout=300, check=False)
            if completed.returncode:
                raise RuntimeError(completed.stderr.decode("utf-8", errors="replace"))
            text = completed.stdout.decode("utf-8", errors="replace")
    else:
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1251", errors="replace")
    for index, block in enumerate(text.split("\n\n"), 1):
        cleaned = "\n".join(line.strip() for line in block.splitlines()).strip()
        if cleaned:
            result.add_block("text", f"block:{index}", cleaned)
    if not result.blocks:
        result.status = "no_text"
    return result


def parse_document(path: Path, extension: str) -> ParsedDocument:
    with path.open("rb") as stream:
        signature = stream.read(8)
    if signature.startswith(b"PK") and zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
        if "word/document.xml" in names:
            return parse_docx(path)
        if "xl/workbook.xml" in names:
            return parse_xlsx(path)
        if "ppt/presentation.xml" in names:
            return parse_pptx(path)
    if not extension and signature.startswith(b"%PDF"):
        return parse_pdf(path)
    if extension == "xls":
        if signature.startswith(b"\xef\xbb\xbf"):
            signature = signature[3:]
        if signature.lstrip().startswith((b"<?xml", b"<Workbook")):
            return parse_spreadsheetml(path)
        return parse_xls(path)
    if extension == "pdf":
        return parse_pdf(path)
    if extension in ("doc", "rtf", "txt"):
        return parse_text(path, extension)
    if extension == "csv":
        return parse_csv(path)
    result = ParsedDocument(status="unsupported")
    return result
