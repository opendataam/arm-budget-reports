import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

NS = {
    "m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "pr": "http://schemas.openxmlformats.org/package/2006/relationships",
}
MAIN = f"{{{NS['m']}}}"
CELL_REF = re.compile(r"([A-Z]+)(\d+)")


@dataclass(frozen=True)
class Cell:
    row: int
    col: int
    value: object
    formula: str | None = None
    cell_type: str | None = None


def col_to_index(letters: str) -> int:
    result = 0
    for char in letters:
        result = result * 26 + ord(char) - 64
    return result


def index_to_col(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def node_text(node) -> str:
    return "".join(node.itertext())


class Workbook:
    def __init__(self, path: str | Path):
        self.archive = zipfile.ZipFile(path)
        self.shared_strings = self._load_shared_strings()
        self.sheets = self._load_sheets()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self) -> None:
        self.archive.close()

    def _load_shared_strings(self) -> list[str]:
        try:
            raw = self.archive.read("xl/sharedStrings.xml")
        except KeyError:
            return []
        root = etree.fromstring(raw)
        return [node_text(node) for node in root.findall("m:si", NS)]

    def _load_sheets(self) -> list[dict]:
        workbook = etree.fromstring(self.archive.read("xl/workbook.xml"))
        relationships = etree.fromstring(self.archive.read("xl/_rels/workbook.xml.rels"))
        targets = {node.get("Id"): node.get("Target") for node in relationships.findall("pr:Relationship", NS)}
        sheets = []
        for index, node in enumerate(workbook.find("m:sheets", NS).findall("m:sheet", NS), 1):
            target = targets[node.get(f"{{{NS['r']}}}id")].lstrip("/")
            if not target.startswith("xl/"):
                target = "xl/" + target
            sheets.append({"name": node.get("name"), "index": index, "state": node.get("state") or "visible", "target": target})
        return sheets

    def iter_cells(self, sheet: dict):
        with self.archive.open(sheet["target"]) as stream:
            for _, row in etree.iterparse(stream, tag=MAIN + "row"):
                for node in row.iterfind(MAIN + "c"):
                    cell = self._decode_cell(node)
                    if cell is not None:
                        yield cell
                row.clear()
                parent = row.getparent()
                while row.getprevious() is not None:
                    del parent[0]

    def _decode_cell(self, node) -> Cell | None:
        cell_type = node.get("t")
        value_node = node.find(MAIN + "v")
        formula_node = node.find(MAIN + "f")
        formula = formula_node.text if formula_node is not None and formula_node.text else None
        if cell_type == "s" and value_node is not None:
            value = self.shared_strings[int(value_node.text)]
        elif cell_type == "inlineStr":
            inline = node.find(MAIN + "is")
            value = node_text(inline) if inline is not None else None
        elif cell_type in ("str", "e"):
            value = value_node.text if value_node is not None else None
        elif cell_type == "b":
            value = bool(int(value_node.text)) if value_node is not None else None
        else:
            value = float(value_node.text) if value_node is not None and value_node.text not in (None, "") else None
        if value is None and formula_node is None:
            return None
        match = CELL_REF.match(node.get("r"))
        return Cell(int(match.group(2)), col_to_index(match.group(1)), value, formula, cell_type)
