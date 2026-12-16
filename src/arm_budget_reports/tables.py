"""Interpretation of extracted tables: header band, classification codes, labels, periods and units.

Input is the ArmSCII-normalized cell grid (``cells.rows_from_cells``); output is one observation per
numeric data cell. Everything here is recomputed on every build, so it can change without re-parsing sources.
"""

import math
import re
from itertools import pairwise

from .normalize import display_value, multiplier, parse_number, translation_record
from .postprocess import MONETARY_UNITS, has_percent, monetary_units, resolved_unit
from .utils import clean_text

YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
YEAR_RANGE_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}\s*(?:թթ?\.?|гг?\.?)?\s*[-–—]\s*(?:19|20)\d{2}(?!\d)")
YEAR_QUARTER_RE = re.compile(r"(?<!\d)(?:19|20)\d{2}\s*(?:թ\.?|г\.?)?\s*[-–—]\s*(iv|iii|ii|i)(?![\w])", re.IGNORECASE)
TOTAL_RE = re.compile(r"ընդամենը|\bитого\b|\bвсего\b|\btotal\b", re.IGNORECASE)
CONNECTOR_RE = re.compile(r"(?:այդ\s*թվում|որից|в\s+том\s+числе|из\s+них|including|of\s+which)\s*[`՝:'’.]*", re.IGNORECASE)
ANNEX_RE = re.compile(r"(?:հավելված|աղյուսակ|приложение|таблица|annex|appendix|table)\s*(?:n|№|nn)?\s*[\w.\-–/ ]{0,12}", re.IGNORECASE)
UNIT_ONLY_RE = re.compile(
    r"[\s(/\[]*(?:(?:հազար|հազ|միլիոն|մլն|միլիարդ|մլրդ|тыс|тысяч\w*|млн|миллион\w*|млрд|миллиард\w*|thousands?|millions?|billions?)\.?\s*)?"
    r"(?:ՀՀ\s*|ԱՄՆ\s*|сша\s*|us\s*)?(?:դրամ\w*|драм\w*|դոլար\w*|доллар\w*|եվրո\w*|евро|drams?|dollars?|euros?|amd|usd|eur|%|տոկոս\w*|процент\w*|percent)"
    r"[\s)/\]\s.,]*(?:ով|ներով)?[\s)/\].]*",
    re.IGNORECASE,
)
CODE_WORDS = {
    "բաժին", "խումբ", "դաս", "ծրագիր", "միջոցառում", "հոդված", "ենթահոդված", "կոդ", "կոդը", "դասիչ", "դասիչը",
    "раздел", "группа", "класс", "программа", "мероприятие", "статья", "подстатья", "код", "шифр",
    "section", "group", "class", "program", "programme", "measure", "article", "code",
}
CODE_LABEL_RE = re.compile(r"դասիչ|(?<![^\W\d_])կոդ|\bкод(?:ы|а)?\b|\bшифр|\bcodes?\b", re.IGNORECASE)
ORDINAL_WORDS = {"n", "№", "nn", "#", "հ/հ", "հհ", "h/h", "п/п", "№п/п", "n/n", "no", "n/п", "ը/կ", "nը/կ", "nnը/կ", "№ը/կ"}
CODE_TEXT_RE = re.compile(r"\d{1,12}(?:[\s.\-/]+\d{1,12})*")
PROMPT_RE = re.compile(r"[:`՝']\s*$")
QUANTITY_RE = re.compile(
    r"քանակ|\bթիվ|թվաքանակ|\bհատ\b|տոկոս|%|\bմիավոր(?:ը|ի|ներ|ների)?\b|\bկմ\b|տոննա|\bքմ\b|\bմ[23²³]|\bժամ\b|"
    r"quantity|number of|count|\bunits?\b|percent|колич|числ|штук|процент|единиц",
    re.IGNORECASE,
)
UNIT_HEADER_RE = re.compile(r"(?:չափման\s+)?միավոր(?:ը)?|ед(?:\.|иница)\s*изм(?:\.|ерения)?|единица|units?(?:\s+of\s+measure)?", re.IGNORECASE)
# Basis words are matched from the start of a word: as bare substrings «աճ» (growth) matched «հակահամաճարակային»
# (anti-epidemic), «տոնավաճառ» (fair) and «աճողական» (cumulative), «փաստ» (fact) matched «փաստաթուղթ» (document)
# and «կատարողական» (execution) matched «քրեակատարողական» (penitentiary).
RATIO_RE = re.compile(
    r"\bնկատմամբ|\bաճ(?:ը|ն|ի|ին|ից|ով|ում|ել|եց|ի՝)?\b|\bփոփոխ|\bշեղում|по\s+отношению|\bотносительно|в\s*%\s*к\b|"
    r"\b(?:при)?рост|\bизменени|\bотклонени|"
    r"\bcompared|relative\s+to|\bvs\.?(?!\w)|\bgrowth|\bchange|\bincrease|\bdeviation", re.IGNORECASE)
SHARE_RE = re.compile(r"\bկշիռ|\bտեսակարար|\bдоля\b|\bудельн|\bshare\b|\bweight\b", re.IGNORECASE)
BASIS_PATTERNS = [
    ("revised", r"\bճշտված|\bճշգրտված|\bуточн|\brevised|\bamended"),
    ("approved", r"\bհաստատված|\bутвержд|\bapproved|\benacted"),
    ("actual", r"\bփաստ(?:ացի|ական|ը|ի|ով)?(?!\w)|\bկատարողական|\bկատարում|\bфакт|\bисполнен|\bactual|\bexecut|\boutturn"),
    ("draft", r"\bնախագ(?:իծ|իծը|ծի|ծով|ծում)(?!\w)|\bпроект(?:а|е|ом|у|ы|ов)?(?!\w)|\bdraft|\bproposed"),
    ("forecast", r"\bկանխատես|\bпрогноз|\bforecast|\bproject(?:ed|ion)"),
]
MONTHS = {
    "հունվար": 1, "փետրվար": 2, "մարտ": 3, "ապրիլ": 4, "մայիս": 5, "հունիս": 6,
    "հուլիս": 7, "օգոստոս": 8, "սեպտեմբեր": 9, "հոկտեմբեր": 10, "նոյեմբեր": 11, "դեկտեմբեր": 12,
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "мая": 5, "май": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
MONTH_COUNT_WORDS = {"երեք": 3, "վեց": 6, "ինն": 9, "տասներկու": 12, "три": 3, "шесть": 6, "девять": 9, "двенадцать": 12,
                     "three": 3, "six": 6, "nine": 9, "twelve": 12}
ORDINALS = [("առաջին", 1), ("երկրորդ", 2), ("երրորդ", 3), ("չորրորդ", 4), ("перв", 1), ("втор", 2), ("трет", 3), ("четверт", 4),
            ("first", 1), ("second", 2), ("third", 3), ("fourth", 4)]
ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
QUARTER_WORD = r"(?:եռամսյակ|եռ(?![^\W\d_])\.?|квартал|кв(?![^\W\d_])\.?|quarter)"
MAX_ITERATIONS = 4


def title_numbers(text: str) -> set[str]:
    """Numbers of a title such as 01-01-01 in "Table 0 1 - 0 1 - 0 1", without separators or letter spacing."""
    return {re.sub(r"\D", "", group) for group in re.findall(r"\d[\d\-\u2013./]*\d|\d", re.sub(r"\s+", "", text))}


def compact(text: str) -> str:
    return re.sub(r"[\s.`՝:'’()\[\]]+", "", clean_text(text)).casefold()


CODE_KEYS = {compact(word) for word in CODE_WORDS}
ORDINAL_KEYS = {compact(word) for word in ORDINAL_WORDS}


def unique_path(values, limit: int = 5) -> str:
    output = []
    for value in values:
        text = clean_text(value)
        if text and (not output or output[-1] != text) and text not in output:
            output.append(text)
    return " > ".join(output[-limit:])


def is_noise_component(text: str) -> bool:
    """Header fragments that are not part of a column's meaning: units, annex numbers, connectors, numbering."""
    text = clean_text(text)
    return (not text or bool(UNIT_ONLY_RE.fullmatch(text)) or bool(ANNEX_RE.fullmatch(text))
            or bool(CONNECTOR_RE.fullmatch(text)) or (bool(re.fullmatch(r"[\d\s.,]+", text)) and not YEAR_RE.fullmatch(text)))


def code_text(value) -> str | None:
    """Normalized classification code for a cell, or None when the value does not look like a code."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        if math.isnan(number) or number < 0 or not number.is_integer() or number >= 1e12:
            return None
        return str(int(number))
    text = clean_text(value)
    if CODE_TEXT_RE.fullmatch(text):
        return re.sub(r"\s+", " ", text)
    return None


def code_shape(code: str) -> tuple[int, ...]:
    return tuple(len(part) for part in re.findall(r"\d+", code))


def is_year_header(row: int, col: int, value: float, rows: dict[int, dict[int, object]]) -> bool:
    if not float(value).is_integer() or not 1900 <= value <= 2100:
        return False
    if row > min(rows) + 12:
        return False
    same_row_years = 0
    for other in rows[row].values():
        parsed = parse_number(other)
        if parsed and parsed[0].is_integer() and 1900 <= parsed[0] <= 2100:
            same_row_years += 1
    if same_row_years >= 2:
        return True
    below = 0
    for lower_row, cells in rows.items():
        if lower_row > row and col in cells and parse_number(cells[col]):
            below += 1
            if below >= 3:
                break
    return below >= 3 and any(isinstance(value, str) and value.strip() for cells in rows.values() for key, value in cells.items() if key < col)


def is_numbering_row(columns: dict[int, object]) -> bool:
    """A row of column numbers such as 1 | 2 | 3 | 4 printed under the header."""
    values = []
    for col_num in sorted(columns):
        source = columns[col_num]
        if not clean_text(source):
            continue
        parsed = parse_number(source)
        if parsed is None or not parsed[0].is_integer():
            return False
        values.append(int(parsed[0]))
    return len(values) >= 3 and values[0] == 1 and all(b == a + 1 for a, b in pairwise(values))


def single_years(text: str) -> list[int]:
    """Years named in the text, excluding ranges such as 2025-2027."""
    stripped = YEAR_RANGE_RE.sub(" ", text)
    return [int(match.group(1)) for match in YEAR_RE.finditer(stripped)]


def value_basis(components: list[str]) -> str | None:
    combined = " ".join(components)
    if RATIO_RE.search(combined):
        return "ratio"
    if SHARE_RE.search(combined):
        return "share"
    for component in reversed(components):
        for basis, pattern in BASIS_PATTERNS:
            if re.search(pattern, component, re.IGNORECASE):
                return basis
    return None


def column_period(components: list[str], basis: str | None) -> tuple[int | None, str, int | None, int | None]:
    """(reference_year, period_type, reference_month, reference_quarter) from column header components only."""
    year = None
    ordered = components if basis in ("ratio", "share") else list(reversed(components))
    for component in ordered:
        years = single_years(component)
        if years:
            year = years[0]
            break
    folded = clean_text(" ".join(components)).casefold()
    roman_quarter = YEAR_QUARTER_RE.search(folded)
    if roman_quarter:
        return year, "quarter", None, ROMAN[roman_quarter.group(1).casefold()]
    if re.search(rf"{QUARTER_WORD}|\bq[1-4]\b", folded):
        quarter = None
        numeric = re.search(rf"(?<!\d)([1-4])\s*(?:-?[^\W\d_]{{0,4}})?\s*{QUARTER_WORD}|\bq([1-4])\b", folded)
        roman = re.search(rf"\b(iv|iii|ii|i)\b\s*{QUARTER_WORD}", folded)
        if numeric:
            quarter = int(numeric.group(1) or numeric.group(2))
        elif roman:
            quarter = ROMAN[roman.group(1)]
        else:
            quarter = next((number for word, number in ORDINALS if word in folded), None)
        return year, "quarter", None, quarter
    if re.search(r"կիսամյակ|полугод|half", folded):
        second = bool(re.search(r"երկրորդ|втор|second|\b2\b|\bii\b", folded))
        return year, "half_year", 12 if second else 6, 4 if second else 2
    count = re.search(r"(?<!\d)(\d{1,2})\s*(?:ամս|ամիս|месяц|month)", folded)
    months = int(count.group(1)) if count else next(
        (number for word, number in MONTH_COUNT_WORDS.items() if re.search(rf"{word}\s*(?:ամս|ամիս|месяц|month)", folded)), None)
    if months and 1 <= months <= 12:
        return year, "ytd", months, (months - 1) // 3 + 1
    is_ytd = bool(re.search(r"нарастающ|с начала года|year.to.date|\bytd\b|կուտակ|աճողական|հունվար\w*\s*[-–—]|январ\w*\s*[-–—]|january\s*[-–—]", folded))
    found = [(folded.find(name), month) for name, month in MONTHS.items() if name in folded]
    if found:
        month = max(found)[1]
        return year, "ytd" if is_ytd else "month", month, (month - 1) // 3 + 1 if is_ytd else None
    if year is not None or re.search(r"տարի|տարեկան|\bгод|\bannual|\byear", folded):
        return year, "year", None, None
    return year, "unknown", None, None


def observation_kind(unit_code: str, row_label: str, column_label: str, value: float, number_kind: str) -> str:
    if number_kind == "percent" or unit_code == "percent":
        return "percentage"
    if CODE_LABEL_RE.search(column_label):
        return "code"
    if re.search(r"տարի|год|\byear\b", f"{row_label} {column_label}", re.IGNORECASE) and float(value).is_integer() and 1900 <= value <= 2100:
        return "year"
    if unit_code in MONETARY_UNITS:
        return "amount"
    return "number"


def row_unit(label: str) -> str | None:
    """Unit stated at the end of a row label, e.g. "expenditure (thousand AMD)" or "share, %".

    Only a trailing unit phrase counts: Armenian "տոկոս" also means interest, and amounts such as
    "up to 100 thousand drams" inside a label are not units.
    """
    text = clean_text(label)
    tails = []
    bracket = re.search(r"[(/]([^()/]*)[)/]\s*[.:]?\s*$", text)
    if bracket:
        tails.append(bracket.group(1))
    if "," in text:
        tails.append(text.rsplit(",", 1)[1])
    for tail in tails:
        tail = tail.strip()
        if not tail or not UNIT_ONLY_RE.fullmatch(tail):
            continue
        if has_percent(tail):
            return "percent"
        units = monetary_units(tail)
        if len(units) == 1:
            return units[0]
    return None


def nonempty(columns: dict[int, object]) -> dict[int, object]:
    return {col: value for col, value in columns.items() if clean_text(value)}


class TableLayout:
    """Header band, code columns and inline codes of one table, found iteratively."""

    def __init__(self, rows: dict[int, dict[int, object]]):
        self.rows = rows
        self.parsed = {}
        for row_num, columns in rows.items():
            for col_num, source in columns.items():
                parsed = parse_number(source)
                if parsed:
                    self.parsed[row_num, col_num] = parsed
        self.numbering_rows = {row_num for row_num, columns in rows.items() if is_numbering_row(columns)}
        self.year_headers = {(row_num, col_num) for (row_num, col_num), parsed in self.parsed.items()
                             if row_num not in self.numbering_rows and is_year_header(row_num, col_num, parsed[0], rows)}
        self.code_columns: dict[int, str] = {}
        self.ordinal_columns: set[int] = set()
        self.inline_codes: dict[tuple[int, int], str] = {}
        self.data_start = None
        self.body_start = None
        self.header_start = None
        self.band: list[int] = []
        self.title_rows: list[int] = []
        self.components: dict[int, list[str]] = {}
        self._solve()

    def candidates(self) -> set[tuple[int, int]]:
        return {key for key in self.parsed if key[0] not in self.numbering_rows and key not in self.year_headers
                and key[1] not in self.code_columns and key[1] not in self.ordinal_columns and key not in self.inline_codes}

    def _band(self) -> None:
        before = [row_num for row_num in sorted(self.rows) if self.data_start is None or row_num < self.data_start]
        self.header_start = next((row_num for row_num in before if len(nonempty(self.rows[row_num])) >= 2), before[-1] if before else None)
        self.title_rows = [row_num for row_num in before if self.header_start is not None and row_num < self.header_start]
        self.band = []
        self.body_start = self.data_start
        for row_num in before:
            if self.header_start is None or row_num < self.header_start:
                continue
            if row_num in self.numbering_rows:
                # Rows between the column numbering and the first values are section headings, not header text.
                self.body_start = next((later for later in before if later > row_num), self.data_start)
                break
            self.band.append(row_num)
        filled: dict[int, dict[int, str]] = {}
        max_col = max((max(columns) for columns in self.rows.values() if columns), default=0)
        for position, row_num in enumerate(self.band):
            columns = nonempty(self.rows[row_num])
            values = {col: display_value(value) for col, value in columns.items()}
            deeper = {col for later in self.band[position + 1:] for col in nonempty(self.rows[later])}
            carry = None
            for col_num in range(1, max_col + 1):
                if col_num in values:
                    carry = values[col_num]
                elif carry is not None and col_num in deeper:
                    # A merged parent header spans the sub-headers printed below it.
                    values[col_num] = carry
            filled[row_num] = values
        self.components = {}
        for row_num in self.band:
            for col_num, text in filled[row_num].items():
                self.components.setdefault(col_num, []).append(text)

    def _detect_codes(self) -> bool:
        changed = False
        data_rows = [row_num for row_num in self.rows if self.data_start is not None and row_num >= self.data_start]
        for col_num, components in self.components.items():
            if col_num in self.code_columns or col_num in self.ordinal_columns:
                continue
            meaningful = [text for text in components if not is_noise_component(text)]
            if not meaningful:
                continue
            deepest = meaningful[-1]
            values = [self.rows[row_num][col_num] for row_num in data_rows if clean_text(self.rows[row_num].get(col_num))]
            numeric = [value for value in values if parse_number(value) is not None]
            if compact(deepest) in ORDINAL_KEYS:
                if numeric and all(parse_number(value)[0].is_integer() for value in numeric):
                    self.ordinal_columns.add(col_num)
                    changed = True
                continue
            if not (compact(deepest) in CODE_KEYS or CODE_LABEL_RE.search(deepest)):
                continue
            codes = [value for value in values if code_text(value)]
            numeric_codes = [value for value in numeric if code_text(value)]
            # A code column holds mostly codes; texts in it are level markers such as a budget administrator name.
            if codes and len(codes) / len(values) >= 0.3 and (not numeric or len(numeric_codes) / len(numeric) >= 0.9):
                self.code_columns[col_num] = clean_text(deepest)
                changed = True
        for (row_num, col_num) in list(self.parsed):
            if (row_num, col_num) in self.inline_codes or col_num in self.code_columns:
                continue
            columns = self.rows[row_num]
            left = [col for col in columns if col < col_num and clean_text(columns[col])]
            if not left:
                continue
            label = columns[max(left)]
            code = code_text(columns[col_num])
            if code and isinstance(label, str) and parse_number(label) is None and CODE_LABEL_RE.search(label) and len(clean_text(label)) <= 80:
                self.inline_codes[row_num, col_num] = clean_text(label)
                changed = True
        return changed

    def _is_header_row(self, row_num: int) -> bool:
        cells = nonempty(self.rows[row_num])
        return len(cells) >= 3 and all(parse_number(value) is None for value in cells.values())

    def _data_start(self, candidates: set[tuple[int, int]]) -> int | None:
        """First row with values; a lone number above a text header row (e.g. a stray 0) does not start the data."""
        counts: dict[int, int] = {}
        for row_num, _ in candidates:
            counts[row_num] = counts.get(row_num, 0) + 1
        ordered = sorted(self.rows)
        for row_num in sorted(counts):
            following = [later for later in ordered if later > row_num][:3]
            if counts[row_num] == 1 and any(self._is_header_row(later) for later in following):
                continue
            return row_num
        return min(counts, default=None)

    def _solve(self) -> None:
        for _ in range(MAX_ITERATIONS):
            self.data_start = self._data_start(self.candidates())
            self._band()
            if not self._detect_codes():
                break
        self.data_start = self._data_start(self.candidates())
        self._band()

    def observation_cells(self) -> set[tuple[int, int]]:
        return {key for key in self.candidates() if self.data_start is not None and key[0] >= self.data_start}

    def title_text(self, table_name: str | None) -> str:
        texts = [display_value(value) for row_num in self.title_rows for _, value in sorted(nonempty(self.rows[row_num]).items())]
        return clean_text(" ".join(text for text in texts if not is_noise_component(text)))

    def unit_cells(self) -> list[str]:
        """Unit-only cells above the data, such as "thousand AMD", which apply to the whole table."""
        texts = [display_value(value) for row_num in self.title_rows + self.band for value in nonempty(self.rows[row_num]).values()]
        return [text for text in texts if UNIT_ONLY_RE.fullmatch(text) and monetary_units(text)]


def table_unit(layout: TableLayout, table_name: str | None) -> str:
    units = list(dict.fromkeys(resolved_unit(text, allow_percent=False) for text in layout.unit_cells()))
    units = [unit for unit in units if unit != "unknown"]
    if len(units) == 1:
        return units[0]
    if units:
        return "unknown"
    title = " ".join(display_value(value) for row_num in layout.title_rows for value in nonempty(layout.rows[row_num]).values())
    return resolved_unit(table_name if table_name else "", title, allow_percent=False)


def derive_table(rows: dict[int, dict[int, object]], table: dict, budget_year: int | None, is_draft: bool,
                 previous: dict | None = None) -> dict:
    """Observations, label translations and extra metadata for one table grid.

    ``previous`` is the metadata of the preceding table of the same file. A PDF table without a title of its own,
    or with the same title (a wide table continued on further pages with other columns), takes the year and unit
    stated for that table when it states none.
    """
    layout = TableLayout(rows)
    source_kind = table["source_kind"]
    table_name = table.get("table_name")
    title = layout.title_text(table_name)
    title_years = list(dict.fromkeys(single_years(title)))
    # A title naming several years (e.g. "revenue losses of 2013 compensated by the budget of 2015") refers to the
    # budget year when it is one of them.
    table_year = title_years[0] if len(title_years) == 1 else budget_year if budget_year in title_years else None
    unit_of_table = table_unit(layout, table_name if source_kind in ("xlsx", "xls", "csv") else None)
    # Only PDF tables continue each other; worksheets and DOCX tables are separate by design. A continuation
    # repeats the title, often without the annex number, so every number of its title (table number, year) must
    # appear in the preceding title.
    continued = source_kind == "pdf" and previous is not None and (
        not title or compact(title) == compact(previous.get("table_title") or "")
        or bool(title_numbers(title)) and title_numbers(title) <= title_numbers(previous.get("table_title") or ""))
    if continued and table_year is None and not title_years:
        table_year = previous.get("table_year")
    observations_cells = layout.observation_cells()
    first_observation_row = {}
    for row_num, col_num in observations_cells:
        first_observation_row[col_num] = min(row_num, first_observation_row.get(col_num, row_num))
    column_info = {}
    for col_num in sorted(first_observation_row):
        raw = list(layout.components.get(col_num, []))
        if layout.data_start is not None:
            for row_num in sorted(rows):
                if layout.data_start <= row_num < first_observation_row[col_num] and clean_text(rows[row_num].get(col_num)):
                    raw.append(display_value(rows[row_num][col_num]))
        meaningful = [text for text in raw if not is_noise_component(text)]
        label = unique_path(meaningful, limit=4) or unique_path(raw, limit=4)
        basis = value_basis(meaningful)
        reference_year, period_type, reference_month, reference_quarter = column_period(meaningful, basis)
        period_source = "column" if reference_year is not None else None
        if reference_year is None and table_year is not None and meaningful:
            reference_year, period_source = table_year, "table"
            if period_type == "unknown":
                period_type = "year"
        if has_percent(*raw):
            unit = "percent"
        else:
            units = monetary_units(*raw)
            unit = units[0] if len(units) == 1 else ("unknown" if units else None)
        column_info[col_num] = {
            "label": label, "basis": basis, "reference_year": reference_year, "period_type": period_type,
            "reference_month": reference_month, "reference_quarter": reference_quarter, "period_source": period_source, "unit": unit,
        }

    # Columns such as "unit" / "միավոր" that state the unit of each row.
    unit_columns = {col for col, components in layout.components.items()
                    if any(UNIT_HEADER_RE.fullmatch(clean_text(text)) for text in components if not is_noise_component(text))}
    # PDF budget annexes often state the unit once, in the header of their total column ("total of the class
    # (thousand drams)"); it then holds for the other amount columns too, but not for counts or percentages.
    # Worksheets are left alone: their unlabeled columns are as likely to hold codes or counts.
    header_units = {info["unit"] for info in column_info.values() if info["unit"] not in (None, "unknown", "percent")}
    header_unit = (next(iter(header_units)) if source_kind == "pdf" and len(header_units) == 1 and not unit_columns
                   and unit_of_table == "unknown" else None)
    if continued and unit_of_table == "unknown" and not header_units and not unit_columns and previous.get("table_unit") not in (None, "unknown"):
        header_unit = previous["table_unit"]
    inline_by_row: dict[int, list[tuple[int, str]]] = {}
    for (code_row, code_col), label in sorted(layout.inline_codes.items()):
        inline_by_row.setdefault(code_row, []).append((code_col, label))

    level_order: list[tuple] = []
    level_names: dict[tuple, str] = {}
    state: dict[tuple, str] = {}

    def order_key(key: tuple) -> tuple:
        if key[0] == "column":
            return (0, key[1], level_order.index(key))
        return (1, 0, level_order.index(key))

    def set_level(key: tuple, code: str, name: str) -> None:
        if key not in level_order:
            level_order.append(key)
            level_names[key] = name
        position = order_key(key)
        for other in list(state):
            if order_key(other) > position:
                del state[other]
        state[key] = code

    def clear_from_column(col_num: int) -> None:
        for other in list(state):
            if other[0] == "inline" or other[1] >= col_num:
                del state[other]

    sorted_rows = sorted(rows)
    values_by_row: dict[int, dict[int, float]] = {}
    for row_num, col_num in observations_cells:
        values_by_row.setdefault(row_num, {})[col_num] = layout.parsed[row_num, col_num][0]
    code_rows = {row_num: {col for col in layout.code_columns if code_text(rows[row_num].get(col))} for row_num in sorted_rows}
    top_code_column = min(layout.code_columns, default=None)

    def compare(mine: dict[int, float], theirs: dict[int, float] | None) -> tuple[bool, bool]:
        """(mine covers theirs, mine equals theirs) over the common value columns."""
        common = [col for col in mine if theirs and col in theirs]
        if not common:
            return False, False
        covers = all(abs(mine[col]) + 0.01 >= abs(theirs[col]) for col in common)
        equal = all(math.isclose(mine[col], theirs[col], rel_tol=1e-6, abs_tol=0.01) for col in common)
        return covers, equal

    def opens_next_block(position: int, row_num: int, parent: dict[int, float] | None) -> bool:
        """Whether a row without codes aggregates the next top-level block (a budget administrator) instead of
        breaking down the current coded row (an implementer or an economic item)."""
        mine = values_by_row[row_num]
        following_values = None
        for following in sorted_rows[position + 1:]:
            if not values_by_row.get(following) and not code_rows[following]:
                continue
            if top_code_column not in code_rows[following]:
                return False
            following_values = values_by_row.get(following)
            break
        covers_next, equals_next = compare(mine, following_values)
        fits_parent, equals_parent = compare(parent, mine) if parent else (False, False)
        if equals_parent and not equals_next:
            return False
        next_row = rows.get(sorted_rows[position + 1]) if position + 1 < len(sorted_rows) else None
        connector_follows = bool(next_row) and all(
            CONNECTOR_RE.fullmatch(clean_text(value)) for value in next_row.values() if clean_text(value))
        return covers_next and (not fits_parent or equals_next or connector_follows)

    observations = []
    translations = {}
    section = None
    parent_values = None
    for index, row_num in enumerate(sorted_rows):
        if layout.body_start is None or row_num < layout.body_start:
            continue
        columns = rows[row_num]
        has_values = bool(values_by_row.get(row_num))
        own_codes = []
        marker = False
        for col_num in sorted(layout.code_columns):
            value = columns.get(col_num)
            if not clean_text(value):
                continue
            code = code_text(value)
            if code:
                key = ("column", col_num, code_shape(code))
                set_level(key, code, layout.code_columns[col_num])
                own_codes.append(key)
            elif has_values:
                # Text with values in a code column (e.g. a budget administrator) starts a new branch.
                clear_from_column(col_num)
                marker = True
        if has_values and not own_codes and not marker and state and top_code_column is not None \
                and opens_next_block(index, row_num, parent_values):
            state.clear()
            section = None
        if own_codes or marker:
            parent_values = values_by_row.get(row_num)
        for col_num, label in inline_by_row.get(row_num, []):
            key = ("inline", compact(label))
            set_level(key, code_text(columns[col_num]), clean_text(PROMPT_RE.sub("", label)))
            own_codes.append(key)
        inline_label_cols = {max(col for col in columns if col < code_col and clean_text(columns[col]))
                             for code_col, _ in inline_by_row.get(row_num, [])}
        texts = []
        for col_num, value in sorted(columns.items()):
            if col_num in layout.ordinal_columns or col_num in inline_label_cols or (row_num, col_num) in layout.inline_codes:
                continue
            if col_num in layout.code_columns and code_text(value):
                continue
            if parse_number(value) is None and clean_text(value):
                texts.append((col_num, display_value(value)))
        observation_cols = sorted(col for col in columns if (row_num, col) in observations_cells)
        stated_unit = None
        for col_num in unit_columns:
            text = clean_text(columns.get(col_num))
            if text and UNIT_ONLY_RE.fullmatch(text):
                units = monetary_units(text)
                stated_unit = "percent" if has_percent(text) else units[0] if len(units) == 1 else None
        if own_codes:
            section = None
        if not observation_cols:
            if not own_codes and not marker and texts:
                candidate = max((text for _, text in texts), key=len)
                if len(candidate) <= 500 and not CONNECTOR_RE.fullmatch(candidate):
                    section = candidate
            continue
        own_key = max(own_codes, key=order_key) if own_codes else None
        code_path = "/".join(state[key] for key in sorted(state, key=order_key)) or None
        section_record = translation_record(section) if section else None
        if section_record:
            translations[section_record["text_id"]] = section_record
        next_texts = {}
        for following in sorted_rows[index + 1:index + 2]:
            if not any((following, col) in observations_cells for col in rows[following]):
                next_texts = {col: display_value(value) for col, value in rows[following].items()
                              if parse_number(value) is None and clean_text(value)}
        for col_num in observation_cols:
            source = columns[col_num]
            value, number_kind = layout.parsed[row_num, col_num]
            left = [(text_col, text) for text_col, text in texts if text_col < col_num]
            labels = [text for _, text in left]
            if left and PROMPT_RE.search(left[-1][1]) and len(left[-1][1]) <= 60 and next_texts.get(left[-1][0]):
                labels[-1] = next_texts[left[-1][0]]
            row_label = unique_path(labels)
            if not row_label:
                fallback = section or title or (table_name if source_kind in ("xlsx", "xls", "csv") else "")
                row_label = unique_path([fallback])
            info = column_info[col_num]
            unit_code = info["unit"] or stated_unit or row_unit(row_label) or unit_of_table
            if unit_code == "unknown" and header_unit and not info["unit"] and not QUANTITY_RE.search(f"{info['label']} {row_label}"):
                unit_code = header_unit
            if isinstance(source, str) and source.strip().endswith("%"):
                unit_code, number_kind = "percent", "percent"
            kind = observation_kind(unit_code, row_label, info["label"], value, number_kind)
            scale = multiplier(unit_code)
            row_record = translation_record(row_label)
            column_record = translation_record(info["label"])
            for record in (row_record, column_record):
                if record:
                    translations[record["text_id"]] = record
            observations.append({
                "table_index": table["table_index"], "row_num": row_num, "col_num": col_num,
                "budget_year": budget_year, "is_draft": bool(is_draft),
                "reference_year": info["reference_year"], "period_type": info["period_type"],
                "reference_month": info["reference_month"], "reference_quarter": info["reference_quarter"],
                "period_source": info["period_source"], "value_basis": info["basis"],
                "row_text_id": row_record["text_id"] if row_record else None,
                "section_text_id": section_record["text_id"] if section_record else None,
                "column_text_id": column_record["text_id"] if column_record else None,
                "row_code": state.get(own_key) if own_key else None,
                "row_code_path": code_path,
                "row_code_level": level_names.get(own_key) if own_key else None,
                "unit_code": unit_code, "value_kind": kind, "value": value,
                "value_amd": value * scale if scale is not None and kind == "amount" else None,
                "is_total": bool(TOTAL_RE.search(row_label)), "is_duplicate": False,
            })
    if source_kind in ("xlsx", "xls", "csv") and table_name:
        record = translation_record(table_name)
        if record:
            translations[record["text_id"]] = record
    code_columns = "; ".join(f"{col}={name}" for col, name in sorted(layout.code_columns.items())) or None
    metadata = {
        **table, "numeric_cells": len(observations), "table_title": title or None,
        "data_start_row": layout.data_start, "code_columns": code_columns,
        "table_unit": unit_of_table if unit_of_table != "unknown" else header_unit or "unknown", "table_year": table_year,
    }
    return {"metadata": metadata, "observations": observations, "translations": translations}
