"""Ruled tables and page text from PDF files.

The budget annexes of 2008-2018 exist only as PDF printed from Word and Excel. Read naively, their page graphics
break tables apart, so tables are rebuilt here from the characters and the visible rules:

* invisible shapes (white boxes behind text, used by the Word and Excel exports) are not table rules, and white text
  that is not printed on a dark background is not read;
* a rule never passes through a run of touching characters: where one would cut a number or a word, the rule is
  interrupted for that line and the text stays in one cell spanning both columns;
* rotated header text is read in the direction given by each glyph's matrix, not top to bottom;
* the lines printed above a table on its page (annex and table number, title, unit) become its first rows;
* a table continued on the following page with the same columns is joined to its first part, and header rows
  repeated at the top of the continuation are dropped;
* tables printed without row rules are split into rows at each line of values (see ``split_band``);
* fonts embedded without a Unicode map get their characters back from their glyph outlines (``pdf_fonts``).
"""

import logging
import re
from bisect import bisect_left
from pathlib import Path

import pdfplumber
from pdfplumber import utils as plumber
from pdfplumber.table import TableFinder

from . import pdf_fonts
from .armscii import normalize_armscii
from .normalize import parse_number

log = logging.getLogger(__name__)
COLUMN_TOLERANCE = 2.5  # points: the same column of a table on consecutive pages starts within this distance
RUN_GAP = 1.0  # points: characters closer than this belong to one run of text that a table rule cannot cross
TITLE_LINES = 8  # at most this many lines above a table are kept as its title rows
HEADER_BLOCK_ROWS = 12  # a ruled block of at most this many rows without values above a table is part of its title
FINDER_SETTINGS = {
    "vertical_strategy": "explicit", "horizontal_strategy": "explicit", "snap_tolerance": 3, "join_tolerance": 3,
    "intersection_tolerance": 3, "edge_min_length": 3,
}
FURNITURE_RE = re.compile(r"[\d\s\-–—./()]*")
SPACE_RE = re.compile(r"\s+")
DASHES = {"-", "\u2013", "\u2014", "\u2212"}


def is_white(color) -> bool:
    if isinstance(color, (int, float)):
        values = [color]
    elif isinstance(color, (list, tuple)) and color and all(isinstance(value, (int, float)) for value in color):
        values = list(color)
    else:
        return False
    if len(values) == 4:
        return all(value <= 0.05 for value in values)
    return all(value >= 0.95 for value in values)


def visible(obj: dict) -> bool:
    """False for vector shapes that paint nothing visible: white fills without a stroke, white strokes."""
    kind = obj.get("object_type")
    if kind not in ("line", "rect", "curve"):
        return True
    stroked = obj.get("stroke", kind == "line") and not is_white(obj.get("stroking_color"))
    filled = obj.get("fill") and not is_white(obj.get("non_stroking_color"))
    return bool(stroked or filled)


def duplicate_ids(chars: list[dict], tolerance: float = 1.0) -> set[int]:
    """Characters printed again on top of an identical one (a way to fake bold type), found in linear time."""
    seen: dict[tuple, list[dict]] = {}
    duplicates = set()
    for char in chars:
        key = (char["text"], char.get("fontname"), round(char.get("size") or 0, 1))
        column, row = int(char["x0"] // tolerance), int(char["top"] // tolerance)
        neighbours = (other for dx in (-1, 0, 1) for dy in (-1, 0, 1) for other in seen.get((key, column + dx, row + dy), ()))
        if any(abs(other["x0"] - char["x0"]) <= tolerance and abs(other["top"] - char["top"]) <= tolerance for other in neighbours):
            duplicates.add(id(char))
        else:
            seen.setdefault((key, column, row), []).append(char)
    return duplicates


def hidden_ids(page) -> set[int]:
    """White characters that are not printed on a dark background (hidden text such as repeated codes)."""
    white = [char for char in page.chars if is_white(char.get("non_stroking_color"))]
    if not white:
        return set()
    backgrounds = [(obj["x0"], obj["top"], obj["x1"], obj["bottom"]) for obj in page.rects + page.curves
                   if obj.get("fill") and not is_white(obj.get("non_stroking_color")) and obj["width"] > 3 and obj["height"] > 3]
    return {id(char) for char in white if not any(inside(char, box) for box in backgrounds)}


def text_runs(page) -> list[dict]:
    """Runs of touching upright characters, such as one number; a table rule never passes through one."""
    words = page.extract_words(x_tolerance=RUN_GAP, y_tolerance=2, keep_blank_chars=False, use_text_flow=False, extra_attrs=["upright"])
    return [word for word in words if word["upright"] and len(word["text"]) >= 2]


def vertical_segment(edge: dict, top: float, bottom: float) -> dict:
    return {**edge, "object_type": "cut_edge", "orientation": "v", "top": top, "bottom": bottom, "height": bottom - top,
            "doctop": edge.get("doctop", edge["top"]) + (top - edge["top"])}


def horizontal_segment(edge: dict, x0: float, x1: float) -> dict:
    return {**edge, "object_type": "cut_edge", "orientation": "h", "x0": x0, "x1": x1, "width": x1 - x0}


def interrupt(start: float, end: float, crossings: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Parts of the interval from start to end outside the crossing intervals, at least 1 point long."""
    parts = []
    for low, high in sorted(crossings):
        if low - start >= 1:
            parts.append((start, low))
        start = max(start, high)
    if end - start >= 1:
        parts.append((start, end))
    return parts


def table_edges(page, runs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Visible rule edges of the page, interrupted where they would cut a run of text."""
    vertical, horizontal = [], []
    for edge in page.edges:
        if edge.get("orientation") == "v" and abs(edge["x1"] - edge["x0"]) < 1:
            x = (edge["x0"] + edge["x1"]) / 2
            crossings = [(run["top"], run["bottom"]) for run in runs if run["x0"] < x - 1 and run["x1"] > x + 1
                         and run["top"] < edge["bottom"] - 1 and run["bottom"] > edge["top"] + 1]
            vertical.extend(vertical_segment(edge, top, bottom) for top, bottom in interrupt(edge["top"], edge["bottom"], crossings))
        elif edge.get("orientation") == "h" and abs(edge["bottom"] - edge["top"]) < 1:
            y = (edge["top"] + edge["bottom"]) / 2
            crossings = [(run["x0"], run["x1"]) for run in runs if run["top"] < y - 1 and run["bottom"] > y + 1
                         and run["x0"] < edge["x1"] - 1 and run["x1"] > edge["x0"] + 1]
            horizontal.extend(horizontal_segment(edge, x0, x1) for x0, x1 in interrupt(edge["x0"], edge["x1"], crossings))
    return vertical, horizontal


def rotated_text(chars: list[dict], rising: bool) -> str:
    """Text of glyphs turned by 90 degrees.

    Rising text is read bottom to top with its lines stacked left to right; falling text top to bottom with its
    lines stacked right to left.
    """
    if not chars:
        return ""
    ordered = sorted(chars, key=lambda char: (char["x0"] + char["x1"]) / 2)
    lines: list[list[dict]] = []
    center = None
    for char in ordered:
        middle = (char["x0"] + char["x1"]) / 2
        size = (char["x1"] - char["x0"]) or char.get("size") or 8
        if lines and abs(middle - center) <= 0.4 * size:
            lines[-1].append(char)
            center = sum((item["x0"] + item["x1"]) / 2 for item in lines[-1]) / len(lines[-1])
        else:
            lines.append([char])
            center = middle
    if not rising:
        lines.reverse()
    texts = []
    for line in lines:
        line.sort(key=lambda char: -char["bottom"] if rising else char["top"])
        size = max((char["x1"] - char["x0"]) for char in line) or 8
        text = ""
        previous = None
        for char in line:
            if previous is not None:
                gap = previous["top"] - char["bottom"] if rising else char["top"] - previous["bottom"]
                if gap > 0.2 * size and not text.endswith(" ") and char["text"] != " ":
                    text += " "
            text += char["text"]
            previous = char
        texts.append(text.strip())
    return "\n".join(text for text in texts if text)


def chars_text(chars: list[dict]) -> str:
    """Text of characters in reading order; rotated glyphs are read along their own direction."""
    upright = [char for char in chars if char.get("upright", True)]
    rotated = [char for char in chars if not char.get("upright", True)]
    parts = [plumber.extract_text(upright)] if upright else []
    parts.append(rotated_text([char for char in rotated if char["matrix"][1] > 0], rising=True))
    parts.append(rotated_text([char for char in rotated if char["matrix"][1] <= 0], rising=False))
    return "\n".join(part.strip() for part in parts if part and part.strip())


def inside(char: dict, bbox) -> bool:
    x0, top, x1, bottom = bbox
    middle_x = (char["x0"] + char["x1"]) / 2
    middle_y = (char["top"] + char["bottom"]) / 2
    return x0 <= middle_x < x1 and top <= middle_y < bottom


def squash(value: str | None) -> str:
    return SPACE_RE.sub(" ", value or "").strip()


def is_furniture(line: str) -> bool:
    """Page numbers and similar marks that do not start a new table."""
    text = squash(line)
    return len(text) <= 2 or bool(FURNITURE_RE.fullmatch(text))


def row_key(values: list[str | None]) -> tuple[str, ...]:
    """Cell texts of a row without any spacing, which letter-spaced headers vary from page to page."""
    return tuple(SPACE_RE.sub("", value or "") for value in values)


def title_key(line: str) -> str:
    return re.sub(r"\bN\b|\W", "", line)


def number_groups(line: str) -> set[str]:
    """Numbers in a title line such as 03-01-01 in "Table N 03-01-01", without separators (or letter spacing)."""
    return {re.sub(r"\D", "", group) for group in re.findall(r"\d[\d\-–./]*\d|\d", SPACE_RE.sub("", line))}


def is_numbering(values: list[str | None]) -> bool:
    numbers = []
    for value in values:
        text = squash(value)
        if not text:
            continue
        if not re.fullmatch(r"\d{1,3}", text):
            return False
        numbers.append(int(text))
    return len(numbers) >= 3 and numbers == list(range(numbers[0], numbers[0] + len(numbers)))


def is_amount(text: str) -> bool:
    """A number that is not a code: it has a decimal or thousands separator, or more than four digits."""
    text = squash(text)
    return parse_number(text) is not None and (bool(re.search(r"[.,]", text)) or len(re.sub(r"\D", "", text)) > 4)


def is_data_row(values: list[str | None]) -> bool:
    if is_numbering(values):
        return False
    texts = [squash(value) for value in values if squash(value)]
    return any(parse_number(text) is not None for text in texts[1:])


def is_value(text: str) -> bool:
    return parse_number(text) is not None or squash(text) in DASHES


def text_lines(chars: list[dict]) -> list[dict]:
    """Lines of text in one cell, top to bottom; rotated text forms one more line."""
    upright = sorted((char for char in chars if char.get("upright", True)), key=lambda char: char["top"] + char["bottom"])
    groups: list[list[dict]] = []
    middle = None
    for char in upright:
        position = (char["top"] + char["bottom"]) / 2
        if groups and abs(position - middle) <= 0.5 * ((char["bottom"] - char["top"]) or 8):
            groups[-1].append(char)
            middle += (position - middle) / len(groups[-1])
        else:
            groups.append([char])
            middle = position
    lines = []
    for group in groups:
        text = squash(plumber.extract_text(group))
        if text:
            lines.append({"top": min(char["top"] for char in group), "bottom": max(char["bottom"] for char in group),
                          "middle": sum(char["top"] + char["bottom"] for char in group) / 2 / len(group), "text": text,
                          "numeric": is_value(text)})
    rotated = [char for char in chars if not char.get("upright", True)]
    text = "\n".join(part for part in (rotated_text([char for char in rotated if char["matrix"][1] > 0], rising=True),
                                         rotated_text([char for char in rotated if char["matrix"][1] <= 0], rising=False)) if part)
    if text:
        lines.append({"top": min(char["top"] for char in rotated), "bottom": max(char["bottom"] for char in rotated),
                      "middle": sum(char["top"] + char["bottom"] for char in rotated) / 2 / len(rotated), "text": text, "numeric": False})
        lines.sort(key=lambda line: line["middle"])
    return lines


def overlap(line: dict, other: dict) -> bool:
    """Whether two lines share at least 30% of the height of the first: the same row of a table."""
    shared = min(line["bottom"], other["bottom"]) - max(line["top"], other["top"])
    return shared >= 0.3 * max(line["bottom"] - line["top"], 1)


def band_anchors(cells: list[tuple[int, list[dict]]]) -> list[dict]:
    """Lines of values in one band of a table: numeric lines of any column printed at the same height."""
    anchors: list[dict] = []
    for line in sorted((line for _, lines in cells for line in lines if line["numeric"]), key=lambda line: line["top"]):
        if anchors and (overlap(line, anchors[-1]) or overlap(anchors[-1], line)):
            anchors[-1]["bottom"] = max(anchors[-1]["bottom"], line["bottom"])
        else:
            anchors.append({"top": line["top"], "bottom": line["bottom"]})
    for anchor in anchors:
        anchor["middle"] = (anchor["top"] + anchor["bottom"]) / 2
    return anchors


def anchor_of(line: dict, anchors: list[dict]) -> dict | None:
    return next((anchor for anchor in anchors if overlap(line, anchor)), None)


def starts_lowercase(text: str, armscii: bool) -> bool:
    text = normalize_armscii(text, force=armscii)[0]
    first = next((char for char in text if char.isalpha()), "")
    return first.islower()


def adjacent(first: dict, second: dict) -> bool:
    height = max(first["bottom"] - first["top"], second["bottom"] - second["top"], 1)
    return abs(second["middle"] - first["middle"]) <= 1.9 * height


def alignment(bands: list[list[tuple[int, list[dict]]]], armscii: bool) -> str:
    """Whether wrapped labels hang below the line of their values ("top") or end on it ("bottom").

    A line starting with a small letter continues the line above it, so it shows which of the two holds the
    values; so does a band with one line of values beside a label of several lines.
    """
    votes = {"top": 0, "bottom": 0}
    for cells in bands:
        anchors = band_anchors(cells)
        if not anchors:
            continue
        for _, lines in cells:
            texts = [line for line in lines if not line["numeric"]]
            if len(texts) < 2:
                continue
            anchored = [anchor_of(line, anchors) is not None for line in texts]
            if len(anchors) == 1 and anchored[0] != anchored[-1]:
                votes["top" if anchored[0] else "bottom"] += 1
            for index in range(1, len(texts)):
                if anchored[index - 1] != anchored[index] and starts_lowercase(texts[index]["text"], armscii):
                    votes["top" if anchored[index - 1] else "bottom"] += 1
    return "bottom" if votes["bottom"] > votes["top"] else "top"


def split_band(cells: list[tuple[int, list[dict]]], mode: str, width: int) -> list[list[str | None]]:
    """Rows of one band between table rules.

    Tables printed without row rules hold many rows in one band. Each line of values is a row; a wrapped label
    line joins the label line it continues (below it for "top", above it for "bottom"); other text lines, such as
    headings, are rows of their own.
    """
    anchors = band_anchors(cells)
    if len(anchors) <= 1:
        values: list[str | None] = [None] * width
        for position, lines in cells:
            values[position] = "\n".join(line["text"] for line in lines)
        return [values]
    rows: dict[tuple[str, float], dict[int, list[dict]]] = {}
    free: list[dict] = []
    for position, lines in cells:
        previous_key = previous_line = None
        for line in (lines if mode == "top" else list(reversed(lines))):
            anchor = anchor_of(line, anchors)
            if anchor is not None:
                key = ("anchor", anchor["middle"])
            elif (previous_key is not None and previous_key[0] == "anchor" and not previous_line["numeric"]
                  and adjacent(previous_line, line)):
                key = previous_key
            else:
                row = next((row for row in free if overlap(line, row) or overlap(row, line)), None)
                if row is None:
                    row = line
                    free.append(row)
                key = ("free", row["middle"])
            rows.setdefault(key, {}).setdefault(position, []).append(line)
            previous_key, previous_line = key, line
    result = []
    for key in sorted(rows, key=lambda item: item[1]):
        values = [None] * width
        for position, lines in rows[key].items():
            values[position] = "\n".join(line["text"] for line in sorted(lines, key=lambda line: line["middle"]))
        result.append(values)
    return result


class PageTable:
    """One ruled table found on one page, as rows of cell texts aligned to the table's column starts."""

    def __init__(self, page_number: int, index: int, table, chars: list[dict], armscii: bool):
        """``chars`` must be sorted by their vertical middle."""
        self.page_number = page_number
        self.index = index
        self.bbox = table.bbox
        self.columns = sorted({cell[0] for cell in table.cells})
        bands = []
        band_bounds = []
        middles = [(char["top"] + char["bottom"]) / 2 for char in chars]
        for row in table.rows:
            row_chars = chars[bisect_left(middles, row.bbox[1]):bisect_left(middles, row.bbox[3])]
            cells = []
            for position, cell in enumerate(row.cells):
                if cell is not None:
                    cells.append((position, text_lines([char for char in row_chars if inside(char, cell)])))
            bands.append(cells)
            present = [cell for cell in row.cells if cell is not None]
            band_bounds.append([cell[0] for cell in present] + ([max(cell[2] for cell in present)] if present else []))
        mode = alignment(bands, armscii)
        self.rows: list[list[str | None]] = []
        self.bounds: list[list[float]] = []
        for cells, bounds in zip(bands, band_bounds):
            for values in split_band(cells, mode, len(self.columns)):
                self.rows.append(values)
                self.bounds.append(bounds)
        self.title: list[str] = []
        self.text_below = False

    def is_empty(self) -> bool:
        filled = {position for values in self.rows for position, value in enumerate(values) if squash(value)}
        return len(filled) < 2

    def grid_columns(self) -> list[float]:
        """Starts of all columns of the table and its right edge."""
        return self.columns + [self.bbox[2]]

    def is_header_block(self) -> bool:
        """A few rows holding no amounts, only texts and codes such as a section number."""
        return len(self.rows) <= HEADER_BLOCK_ROWS and not any(
            is_amount(line) for values in self.rows for value in values for line in (value or "").splitlines())

    def widest(self, rows: list[int]) -> list[float]:
        """Column boundaries of the row with the most cells among ``rows`` (a full data row, not a merged heading)."""
        return max((self.bounds[row] for row in rows), key=len, default=[])

    def first_rows(self) -> list[int]:
        data = [position for position, values in enumerate(self.rows) if is_data_row(values)]
        start = data[0] if data else 0
        return list(range(start, min(start + 5, len(self.rows))))

    def last_rows(self) -> list[int]:
        return list(range(max(0, len(self.rows) - 5), len(self.rows)))


def same_columns(first: list[float], second: list[float]) -> bool:
    return len(first) == len(second) >= 3 and all(abs(a - b) <= COLUMN_TOLERANCE for a, b in zip(first, second))


class LogicalTable:
    """A table assembled from one or more page tables."""

    def __init__(self, part: PageTable, page_width: float):
        self.first = part
        self.last = part
        self.page_width = page_width
        self.columns = list(part.columns)
        self.title = list(part.title)
        self.rows: list[dict[int, str]] = [self._aligned(part, values) for values in part.rows]
        header_end = next((position for position, values in enumerate(part.rows) if is_data_row(values)), len(part.rows))
        self.header = {row_key(values) for values in part.rows[:header_end]}

    def _aligned(self, part: PageTable, values: list[str | None]) -> dict[int, str]:
        aligned = {}
        for position, value in enumerate(values):
            text = (value or "").strip()
            if not text:
                continue
            x = part.columns[position]
            column = min(range(len(self.columns)), key=lambda index: abs(self.columns[index] - x))
            if abs(self.columns[column] - x) > COLUMN_TOLERANCE:
                column = max((index for index, start in enumerate(self.columns) if start <= x), default=0)
            aligned[column] = f"{aligned[column]}\n{text}" if column in aligned else text
        return aligned

    def continues(self, part: PageTable, page_width: float) -> bool:
        """Whether ``part``, the first table of the next page, is the continuation of this table.

        It must have the same columns, no header of its own (only repeated header rows or column numbers above
        its values) and no new title: lines above it may only repeat this table's title or its table number.
        """
        if part.page_number != self.last.page_number + 1 or self.last.text_below or abs(page_width - self.page_width) > 1:
            return False
        if not (same_columns(self.last.widest(self.last.last_rows()), part.widest(part.first_rows()))
                or same_columns(self.last.grid_columns(), part.grid_columns())):
            return False
        for values in part.rows[:part.first_rows()[0] if part.rows else 0]:
            if not any(squash(value) for value in values) or is_numbering(values) or row_key(values) in self.header:
                continue
            # The first row that does not repeat the header: a section heading continues the table, a row of
            # several column titles starts a new one.
            if sum(bool(squash(value)) for value in values) >= 3:
                return False
            break
        titles = {title_key(line) for line in self.title}
        numbers = {number for line in self.title for number in number_groups(line)}
        for line in part.title:
            groups = number_groups(line)
            if title_key(line) in titles:
                continue
            if len(squash(line)) <= 40 and groups and groups <= numbers:
                continue
            return False
        return True

    def append(self, part: PageTable) -> None:
        position = 0
        while position < len(part.rows):
            values = part.rows[position]
            if row_key(values) in self.header or is_numbering(values) or not any(squash(value) for value in values):
                position += 1
                continue
            break
        self.rows.extend(self._aligned(part, values) for values in part.rows[position:])
        self.last = part

    def name_and_location(self) -> tuple[str, str]:
        pages = str(self.first.page_number) if self.first.page_number == self.last.page_number else f"{self.first.page_number}-{self.last.page_number}"
        label = "Page" if self.first.page_number == self.last.page_number else "Pages"
        return f"{label} {pages}, table {self.first.index}", f"page:{pages};table:{self.first.index}"

    def grid(self) -> dict[int, dict[int, str]]:
        used = sorted({column for row in self.rows for column in row})
        renumber = {column: number for number, column in enumerate(used, 1)}
        result: dict[int, dict[int, str]] = {}
        row_num = 0
        for line in self.title:
            row_num += 1
            result[row_num] = {1: squash(line)}
        for row in self.rows:
            row_num += 1
            if row:
                result[row_num] = {renumber[column]: text for column, text in row.items()}
        return result


def page_tables(page, page_number: int) -> tuple[list[PageTable], str]:
    """Ruled tables of one page, with the title lines printed above each of them, and the page text."""
    hidden = duplicate_ids(page.chars) | hidden_ids(page)
    page = page.filter(lambda obj: id(obj) not in hidden and visible(obj))
    chars = page.chars
    text = chars_text(chars)
    vertical, horizontal = table_edges(page, text_runs(page))
    if len(vertical) < 2 or len(horizontal) < 2:
        return [], text
    finder = TableFinder(page, {**FINDER_SETTINGS, "explicit_vertical_lines": vertical, "explicit_horizontal_lines": horizontal})
    found = sorted(finder.tables, key=lambda table: (table.bbox[1], table.bbox[0]))
    tables = []
    armscii = normalize_armscii(text)[1]
    by_height = sorted(chars, key=lambda char: char["top"] + char["bottom"])
    for table in found:
        part = PageTable(page_number, len(tables) + 1, table, by_height, armscii)
        if not part.is_empty():
            tables.append(part)
    upright = [char for char in chars if char.get("upright", True)]
    upper = page.bbox[1]
    for position, part in enumerate(tables):
        above = [char for char in upright if upper <= (char["top"] + char["bottom"]) / 2 < part.bbox[1]
                 and not any(inside(char, other.bbox) for other in tables)]
        lines = [line for line in plumber.extract_text(above).splitlines() if squash(line)] if above else []
        part.title = [line for line in lines if not is_furniture(line)][-TITLE_LINES:]
        lower = tables[position + 1].bbox[1] if position + 1 < len(tables) else page.bbox[3]
        below = [char for char in upright if part.bbox[3] <= (char["top"] + char["bottom"]) / 2 < lower]
        part.text_below = any(not is_furniture(line) for line in plumber.extract_text(below).splitlines()) if below else False
        upper = part.bbox[3]
    # A small ruled block without values above a table (section code, unit of measure) belongs to its title.
    merged: list[PageTable] = []
    for part in tables:
        if merged and merged[-1].is_header_block():
            block = merged.pop()
            part.title = block.title + [squash(value) for values in block.rows for value in values if squash(value)] + part.title
            part.index = block.index
        merged.append(part)
    return merged, text


def parse_pdf(path: Path, result) -> None:
    """Add the tables and page texts of a PDF to ``result`` (an ``extractors.ParsedDocument``)."""
    logical: list[LogicalTable] = []
    with pdfplumber.open(path) as document:
        try:
            fonts = pdf_fonts.missing_text(document)
        except Exception as error:
            log.warning("Unable to read the fonts of %s: %s", path.name, error)
            fonts = {}
        for page_number, page in enumerate(document.pages, 1):
            if fonts:
                pdf_fonts.repair_chars(page.chars, fonts)
            try:
                tables, text = page_tables(page, page_number)
            except Exception as error:
                log.warning("PDF table extraction failed on %s page %d: %s", path.name, page_number, error)
                tables, text = [], page.extract_text() or ""
            if text.strip():
                result.add_block("pdf_page", f"page:{page_number}", text)
            for part in tables:
                previous = logical[-1] if logical else None
                if part.index == 1 and previous is not None and previous.continues(part, page.width):
                    previous.append(part)
                else:
                    logical.append(LogicalTable(part, page.width))
            page.close()
    for table in logical:
        rows = table.grid()
        if rows:
            name, location = table.name_and_location()
            result.add_table(name, "pdf", location, rows)
