"""Lossless cell layer: the part of table processing whose output is stored in the extraction cache.

The functions here must stay behaviourally stable. Changing them changes every cached ``raw_cell``;
add the module to ``cache.EXTRACTION_MODULES`` (it already is) and expect a full re-parse.
Interpretation of cells (labels, codes, periods, units) lives in ``tables.py`` and is recomputed on every build.
"""

from .armscii import normalize_armscii
from .normalize import clean_text, parse_number


def index_to_col(number: int) -> str:
    result = ""
    while number:
        number, remainder = divmod(number - 1, 26)
        result = chr(65 + remainder) + result
    return result


def build_cells(table: dict) -> tuple[dict, list[dict]]:
    """Return ``(metadata, cells)`` for one extracted table; ``rows`` values are original source values."""
    source_rows = table["rows"]
    string_sample = " ".join(str(value) for columns in source_rows.values() for value in columns.values() if isinstance(value, str))
    _, use_armscii = normalize_armscii(string_sample)
    rows = {}
    for row_num, columns in source_rows.items():
        for col_num, source in columns.items():
            normalized, _ = normalize_armscii(source, force=use_armscii)
            rows.setdefault(row_num, {})[col_num] = normalized
    cells = []
    for row_num in sorted(rows):
        for col_num, source in sorted(rows[row_num].items()):
            parsed = parse_number(source)
            cell = {
                "table_index": table["table_index"], "row_num": row_num, "col_num": col_num,
                "cell_ref": f"{index_to_col(col_num)}{row_num}", "value_text": None, "value_text_normalized": None,
                "value_number": None, "value_bool": None, "formula": table.get("formulas", {}).get((row_num, col_num)),
            }
            if isinstance(source, bool):
                cell["value_bool"] = source
            elif parsed and not isinstance(source, str):
                cell["value_number"] = parsed[0]
            elif isinstance(source, str):
                original = source_rows[row_num][col_num]
                cell["value_text"] = original
                if original != source:
                    cell["value_text_normalized"] = source
                if parsed:
                    cell["value_number"] = parsed[0]
            elif source is not None:
                cell["value_text"] = clean_text(source)
            cells.append(cell)
    metadata = {
        "table_index": table["table_index"], "table_name": table["name"], "source_kind": table["source_kind"],
        "source_location": table["source_location"], "n_rows": max(rows, default=0),
        "n_cols": max((max(columns) for columns in rows.values() if columns), default=0),
        "n_cells": len(cells), "numeric_cells": 0, "parse_status": "parsed",
    }
    return metadata, cells


def rows_from_cells(cells: list[dict]) -> dict[int, dict[int, object]]:
    """Rebuild the ArmSCII-normalized source grid from stored cells (inverse of ``build_cells``)."""
    rows: dict[int, dict[int, object]] = {}
    for cell in cells:
        if cell.get("value_bool") is not None:
            value = bool(cell["value_bool"])
        elif cell.get("value_text_normalized") is not None:
            value = cell["value_text_normalized"]
        elif cell.get("value_text") is not None:
            value = cell["value_text"]
        elif cell.get("value_number") is not None:
            value = float(cell["value_number"])
        else:
            value = None
        rows.setdefault(int(cell["row_num"]), {})[int(cell["col_num"])] = value
    return rows
