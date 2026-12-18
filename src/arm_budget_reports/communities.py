"""Communities (hamaynkner) and marzes in the per-community annexes of the state budget.

Several annexes allocate state budget transfers community by community: equalization dotations (every year),
subventions financed by environmental fees, and participatory budgeting subventions. Their tables list a marz
heading («ՀՀ ԱՐԱԳԱԾՈՏՆԻ ՄԱՐԶ»), the marz's communities and often a marz total, after a grand total. The marz
of a community is therefore read from the row order of the source table, not guessed from its name.

The module rebuilds five tables from the stored cells and observations at the end of every build and translation
refresh: ``dim_marz``, ``dim_community``, ``community_table``, ``community_row`` and ``community_cell``;
``sql/communities.sql`` defines the views on top of them. It also gives community and marz labels transliterated
English and Russian names in ``translation``, replacing machine translations such as "Запад" for the village of
Arevut.
"""

import itertools
import logging
import re
from collections import Counter, defaultdict

from . import config
from .build import insert
from .normalize import text_id
from .postprocess import MONETARY_UNITS
from .toponyms import armenian_capitalize, armenian_lower, normalize_armenian, place_name, split_groups
from .utils import clean_text, stable_id

log = logging.getLogger(__name__)

# ISO 3166-2:AM subdivision codes.
MARZES = [
    {"marz_code": "ER", "name_hy": "Երևան", "name_en": "Yerevan", "name_ru": "Ереван",
     "full_name_hy": "Երևան քաղաք", "full_name_en": "Yerevan city", "full_name_ru": "город Ереван", "stem": None},
    {"marz_code": "AG", "name_hy": "Արագածոտն", "name_en": "Aragatsotn", "name_ru": "Арагацотн",
     "full_name_hy": "Արագածոտնի մարզ", "full_name_en": "Aragatsotn Province", "full_name_ru": "Арагацотнская область", "stem": "արագած"},
    {"marz_code": "AR", "name_hy": "Արարատ", "name_en": "Ararat", "name_ru": "Арарат",
     "full_name_hy": "Արարատի մարզ", "full_name_en": "Ararat Province", "full_name_ru": "Араратская область", "stem": "արարա?տ"},
    {"marz_code": "AV", "name_hy": "Արմավիր", "name_en": "Armavir", "name_ru": "Армавир",
     "full_name_hy": "Արմավիրի մարզ", "full_name_en": "Armavir Province", "full_name_ru": "Армавирская область", "stem": "արմավիր"},
    {"marz_code": "GR", "name_hy": "Գեղարքունիք", "name_en": "Gegharkunik", "name_ru": "Гегаркуник",
     "full_name_hy": "Գեղարքունիքի մարզ", "full_name_en": "Gegharkunik Province", "full_name_ru": "Гегаркуникская область", "stem": "գեղարք"},
    {"marz_code": "LO", "name_hy": "Լոռի", "name_en": "Lori", "name_ru": "Лори",
     "full_name_hy": "Լոռու մարզ", "full_name_en": "Lori Province", "full_name_ru": "Лорийская область", "stem": "լոռ"},
    {"marz_code": "KT", "name_hy": "Կոտայք", "name_en": "Kotayk", "name_ru": "Котайк",
     "full_name_hy": "Կոտայքի մարզ", "full_name_en": "Kotayk Province", "full_name_ru": "Котайкская область", "stem": "կոտայք"},
    {"marz_code": "SH", "name_hy": "Շիրակ", "name_en": "Shirak", "name_ru": "Ширак",
     "full_name_hy": "Շիրակի մարզ", "full_name_en": "Shirak Province", "full_name_ru": "Ширакская область", "stem": "շիրակ"},
    {"marz_code": "SU", "name_hy": "Սյունիք", "name_en": "Syunik", "name_ru": "Сюник",
     "full_name_hy": "Սյունիքի մարզ", "full_name_en": "Syunik Province", "full_name_ru": "Сюникская область", "stem": "սյունիք"},
    {"marz_code": "VD", "name_hy": "Վայոց ձոր", "name_en": "Vayots Dzor", "name_ru": "Вайоц Дзор",
     "full_name_hy": "Վայոց ձորի մարզ", "full_name_en": "Vayots Dzor Province", "full_name_ru": "Вайоцдзорская область", "stem": "վայոց"},
    {"marz_code": "TV", "name_hy": "Տավուշ", "name_en": "Tavush", "name_ru": "Тавуш",
     "full_name_hy": "Տավուշի մարզ", "full_name_en": "Tavush Province", "full_name_ru": "Тавушская область", "stem": "տավուշ"},
]
MARZ_STEMS = {marz["stem"]: marz["marz_code"] for marz in MARZES if marz["stem"]}
NUMBERING = r"(?:\d+(?:[.,]\d+)*[.)]?\s*)?"
TRAILING = r"\s*[՝:.,`'’]*\s*"
MARZ_RE = re.compile(rf"^{NUMBERING}(?:հհ\s*)?(?P<stem>{'|'.join(MARZ_STEMS)})\S*(?:\s+ձորի)?\s+մարզ(?:ում|ի)?{TRAILING}$")
YEREVAN_RE = re.compile(rf"^{NUMBERING}(?:հհ\s*)?(?:ք\.\s*)?եր(?:և|եվ)ան(?:\s+քաղաք)?(?:\s+համայնք)?{TRAILING}$")
TOTAL_RE = re.compile(r"^ընդամենը\b")
CONNECTOR_RE = re.compile(r"^(?:այդ\s+թվում|որից)\b")
# Column headers repeated on a new PDF page, and the unallocated part of a fund.
HEADER_RE = re.compile(r"^(?:հ/հ|nn|n|hh)$|դոտացիայի\s+գումար|անվանում|համահարթեցման|կիրարկման\s+արդյունքում|^\d+$")
UNALLOCATED_RE = re.compile(r"^(?:չբաշխված|պահուստ)")
# Words of programme, project and settlement lines that detail a community's allocation.
DETAIL_RE = re.compile(r"ծրագ|միջոցառ|գյուղի|քաղաքի|համայնքի|բնակավայր|նախատես|կառուց|նորոգ|ձեռքբեր|\d")
LETTER_RE = re.compile(r"[^\W\d_]", re.UNICODE)
TRANSFER_TYPES = [
    ("equalization_dotation", re.compile(r"դոտացի")),
    ("environmental_subvention", re.compile(r"բնապահպանական")),
    ("participatory_subvention", re.compile(r"մասնակցային")),
]


def marz_of(label: str) -> str | None:
    """Marz code of a marz heading such as «ՀՀ ԱՐԱԳԱԾՈՏՆԻ ՄԱՐԶ», «Լոռու մարզ՝» or «Երևան քաղաք»."""
    text = armenian_lower(label)
    if YEREVAN_RE.match(text):
        return "ER"
    match = MARZ_RE.match(text)
    if not match:
        return None
    return next(code for stem, code in MARZ_STEMS.items() if re.fullmatch(stem, match.group("stem")))


def community_name(label: str) -> str:
    """Community name without numbering, the word «համայնք», town and village markers and trailing punctuation.

    PDF debris is cleaned: digits of an amount run into the label are dropped and an unclosed parenthesis is closed.
    """
    name = re.sub(r"['\"«»“”]", "", normalize_armenian(label))
    name = re.sub(r"^\d+(?:[.,]\d+)*[.)]?\s+", "", name)
    name = re.sub(r"(?:\s+[\d][\d\s.,]*)+$", "", name)
    name = re.sub(r"[՝:,`'’]+$", "", name).strip()
    name = re.sub(r"[՝:]\s*(?=\))|[՝:]$", "", name)
    if name.count("(") > name.count(")"):
        name = name.rstrip(" .") + ")" * (name.count("(") - name.count(")"))
    name = re.sub(r"\s+(?:համայնք|քաղաքային համայնք|գյուղական համայնք)$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"^(?:ք|գ)\.\s*", "", name)
    name = re.sub(r"\s+(?:ք|գ)\.?(?=\s*\(|$)", "", name)
    name = re.sub(r"\s+քաղաք$", "", name, flags=re.IGNORECASE)
    name = re.sub(r"\(\s*(.*?)\s*\)", lambda match: f"({match.group(1)})", name)
    name = re.sub(r"\s*\(", " (", name)
    name = re.sub(r"\bշրջան\)", "շրջ.)", name)
    name = re.sub(r"\bշրջ\)", "շրջ.)", name)
    if name.isupper():
        name = armenian_capitalize(name)
    return clean_text(name)


DISTRICT_QUALIFIER_RE = re.compile(r"շրջ|տարածաշրջան|տ/շ")


TOWN_MARKER_RE = re.compile(r"(?:^ք\.|\sք\.?|\sքաղաք)(?=\s*\(|[՝:]?$)|^ք\.")


def name_keys(name: str) -> tuple[str, str]:
    """(base, full) matching keys of a community name. The base key drops parenthesized alternative or former
    names («Վաղարշապատ (Էջմիածին)», «Ջրարբի (նախկինում …)»), but keeps former-district qualifiers
    («Ագարակ (Աշտարակի շրջ.)») that distinguish settlements of the same name. Both ignore the unwritten
    vowel ը («Նոր Հաճըն» = «Նոր Հաճն»)."""
    full = re.sub(r"(?<=[\u0561-\u0587])ը", "", armenian_lower(name))
    stem, groups = split_groups(full)
    kept = [group for group in groups if "(" not in group and DISTRICT_QUALIFIER_RE.search(group)]
    base = stem + "".join(f" ({group})" for group in kept)
    return clean_text(base), clean_text(full)


def is_community_label(label: str) -> bool:
    name = community_name(label)
    return bool(name) and len(name) <= 60 and len(name.split()) <= 5 and not DETAIL_RE.search(armenian_lower(name))


def transfer_type_of(title: str | None) -> str | None:
    text = normalize_armenian(title or "").lower()
    return next((kind for kind, pattern in TRANSFER_TYPES if pattern.search(text)), None)


def column_component(label: str | None, transfer_type: str) -> str:
    """What a value column measures for one community: the total or one of its parts.

    Keywords are matched with spaces removed, since PDF headers are often letter-spaced («հ ա մ ա հ ա ր թ …»).
    """
    text = normalize_armenian(label or "").lower()
    leaf = text.split(" > ")[-1].strip(" ,՝`")
    compact = re.sub(r"\s+", "", leaf)
    if "կորուստներիփոխհատուց" in compact:
        return "compensation"
    if "հատկացվելիք" in compact and "համահարթեցման" in compact:
        return "equalization"
    if re.search(r"\(ս\d+\+", compact) or compact.startswith("ընդամենը"):
        return "total"
    if PERIOD_ONLY_RE.fullmatch(leaf):
        return "total"
    if re.search(r"բազայինտար|տարբերություն|հաշվարկային|մասով", compact):
        return "other"
    if "համահարթեցման" in compact and "գումար" in compact:
        return "equalization"
    if "կապիտալսուբվենցիա" in compact:
        return "capital_subvention"
    if "ընթացիկսուբվենցիա" in compact:
        return "current_subvention"
    if transfer_type == "participatory_subvention" and "հավասարաչափ" in compact:
        return "equal_share"
    if transfer_type == "participatory_subvention" and "տոկոս" in compact:
        return "proportional_share"
    return "other"


PERIOD_ONLY_RE = re.compile(r"(?:առաջին\s+)?(?:եռամսյակ|կիսամյակ)|ինն\s+ամիս|տարի")
PERIOD_TYPES = {"quarter": "q1", "half_year": "h1", "ytd": "9m", "year": "year"}


def column_period(label: str | None, period_types: Counter) -> str:
    """Cumulative period of a column: q1, h1, 9m or year."""
    text = normalize_armenian(label or "").lower()
    if "եռամսյակ" in text:
        return "q1"
    if "կիսամյակ" in text:
        return "h1"
    if re.search(r"ինն\s+ամիս", text):
        return "9m"
    if re.search(r"(?<!\w)տարի(?!\w)|տարեկան", text):
        return "year"
    known = [(count, period) for period, count in period_types.items() if period in PERIOD_TYPES and period != "year"]
    return PERIOD_TYPES[max(known)[1]] if known else "year"


def column_label(labels: Counter) -> str | None:
    """The label that names a column: labels whose last level has no letters (PDF header debris such as
    «… > -») give way to clean ones, and the shortest clean label wins."""
    clean = [label for label in labels if LETTER_RE.search(label.split(" > ")[-1])]
    candidates = clean or list(labels)
    return min(candidates, key=lambda label: (len(label), label)) if candidates else None


def select_tables(connection) -> list[dict]:
    """Tables whose title names a per-community transfer, with continuation tables of the same file."""
    rows = connection.execute("""
        SELECT mt.file_id, mt.table_index, mt.table_title, f.budget_year, f.is_draft, f.ext, f.original_filename
        FROM meta_table mt JOIN v_source_file f USING (file_id)
        WHERE f.family <> 'methodology'
        ORDER BY mt.file_id, mt.table_index
    """).fetchall()
    selected, previous = [], {}
    for file_id, table_index, title, budget_year, is_draft, ext, filename in rows:
        kind = transfer_type_of(title)
        if kind is None and not clean_text(title) and previous.get(file_id):
            kind = previous[file_id]
        previous[file_id] = kind
        if kind:
            selected.append({"file_id": file_id, "table_index": table_index, "table_title": title, "budget_year": budget_year,
                             "is_draft": is_draft, "ext": ext, "original_filename": filename, "transfer_type": kind})
    return selected


NUMERIC_TEXT_RE = re.compile(r"^[\s(]*[-−–]?[\d\s.,]*\d[\d\s.,]*[\s)]*%?$|^[\s\-–—]*$")


def row_label(cells: list[tuple[int, str]]) -> tuple[int | None, str | None]:
    """The first text cell with letters or a parenthesis (a wrapped label can end in a lone «)»), skipping
    numbering and amounts printed as text."""
    for col_num, text in cells:
        text = clean_text(text)
        if text and not NUMERIC_TEXT_RE.match(text) and (LETTER_RE.search(text) or "(" in text or ")" in text):
            return col_num, text
    return None, None


def join_wrapped_labels(rows: list[dict]) -> None:
    """Join a label wrapped over several PDF rows («Ջրարբի (նախկինում՝» / «Ջրառատի թռչնաֆաբրիկա» / «)»,
    «Անտառաշեն» / «(Գազանաբուծական պետ.» / «տնտեսություն)») onto the row that carries the values; the rows
    above it become continuations."""
    def plain(row: dict) -> bool:
        text = armenian_lower(row["label"] or "")
        return bool(row["label"]) and not row["values"] and not row.get("absorbed") and not (
            marz_of(row["label"]) or TOTAL_RE.match(text) or CONNECTOR_RE.match(text) or HEADER_RE.search(text))

    for index, row in enumerate(rows):
        label = row["label"]
        if not label or row.get("absorbed"):
            continue
        start = index - 1 if index and label.startswith("(") and plain(rows[index - 1]) else index
        if row["values"]:
            if start < index:
                rows[start]["absorbed"] = True
                row.update(label=clean_text(f"{rows[start]['label']} {label}"), label_source="joined")
            continue
        if label.count("(") <= label.count(")"):
            continue
        parts, depth = [rows[position]["label"] for position in range(start, index + 1)], label.count("(") - label.count(")")
        for following in rows[index + 1:index + 5]:
            if following["label"]:
                parts.append(following["label"])
                depth += following["label"].count("(") - following["label"].count(")")
            if following["values"]:
                if depth <= 0:
                    for absorbed in rows[start:rows.index(following)]:
                        absorbed["absorbed"] = True
                    following.update(label=clean_text(" ".join(parts)), label_source="joined")
                break


def classify_rows(rows: list[dict], initial_marz: str | None = None) -> None:
    """Assign a role, marz and community name to each row of a table, in row order.

    Roles: grand_total, marz (heading, possibly with the marz total), marz_total (a total row closing a marz),
    community, detail (a programme or settlement line under a community), unallocated (the unallocated part of
    the fund), connector («այդ թվում»), continuation (part of a label wrapped onto the next row), unlabelled
    (values without a label), other (titles, repeated headers, rows outside any marz). ``initial_marz`` continues the last marz of the preceding part of a table split across pages.
    """
    marz, community, seen_marz = initial_marz, None, initial_marz is not None
    for row in rows:
        label, has_values = row["label"], bool(row["values"])
        row.update(marz_code=None, community=None, has_values=has_values)
        code = marz_of(label) if label else None
        text = armenian_lower(label or "")
        if row.get("absorbed"):
            row.update(role="continuation", marz_code=marz)
        elif not label:
            row.update(role="unlabelled" if has_values else "other", marz_code=marz)
        elif code == "ER":
            marz, seen_marz, community = "ER", True, "Երևան"
            row.update(role="community", marz_code="ER", community=community)
        elif code:
            marz, community, seen_marz = code, None, True
            row.update(role="marz", marz_code=code)
        elif TOTAL_RE.match(text):
            row.update(role="marz_total" if seen_marz else "grand_total", marz_code=marz if seen_marz else None)
            community = None
        elif CONNECTOR_RE.match(text):
            row.update(role="connector", marz_code=marz, community=community)
        elif HEADER_RE.search(text):
            row.update(role="other")
        elif UNALLOCATED_RE.match(text):
            row.update(role="unallocated", marz_code=marz)
            community = None
        elif marz and is_community_label(label):
            community = community_name(label)
            row.update(role="community", marz_code=marz, community=community,
                       is_town=bool(TOWN_MARKER_RE.search(normalize_armenian(label))))
        elif marz:
            row.update(role="detail", marz_code=marz, community=community)
        else:
            row.update(role="other")
    # Yerevan: before 2009 its districts were communities and the city row totals them; some tables print a
    # Yerevan heading row above the «Երևան քաղաք» community row.
    yerevan = [row for row in rows if row["role"] == "community" and row["marz_code"] == "ER"]
    districts = [row for row in yerevan if row["community"] != "Երևան"]
    city_rows = [row for row in yerevan if row["community"] == "Երևան"]
    for row in city_rows if districts else city_rows[:-1]:
        row.update(role="marz", community=None)
    # A community printed without amounts whose only programme line carries them (environmental annexes).
    for index, row in enumerate(rows):
        if row["role"] != "community" or row["has_values"]:
            continue
        lines = []
        for following in rows[index + 1:]:
            if following["role"] in ("community", "marz", "marz_total", "grand_total"):
                break
            if following["role"] == "detail" and following["has_values"]:
                lines.append(following)
        if len(lines) == 1:
            lines[0].update(role="community", community=row["community"], label_source="detail")


def label_units(label: str) -> list[str]:
    """Words of a merged label, with parenthesized parts and town/village markers attached to the word before."""
    units = []
    for token in re.findall(r"\([^()]*\)?|[^\s()]+", normalize_armenian(label)):
        if units and (token.startswith("(") or token in ("ք.", "գ.", "ք", "գ")):
            units[-1] = f"{units[-1]} {token}"
        else:
            units.append(token)
    return units


def split_merged_label(label: str, parts: int, known: set[str]) -> list[str] | None:
    """Split a label holding several community names («Արմավիր ք. (Հոկտեմբերյան) Արշալույս») into ``parts``
    names. Every name must be a community of the marz known from other rows, unless the label has exactly
    ``parts`` words."""
    units = label_units(re.sub(r"^\d+(?:[.,]\d+)*[.)]?\s+", "", normalize_armenian(label)))
    if len(units) < parts:
        return None
    best = None
    for cuts in itertools.combinations(range(1, len(units)), parts - 1):
        bounds = (0, *cuts, len(units))
        names = [" ".join(units[a:b]) for a, b in itertools.pairwise(bounds)]
        score = sum(name_keys(community_name(name))[0] in known for name in names)
        if best is None or score > best[0]:
            best = (score, names)
    if best and (best[0] == parts or len(units) == parts):
        return best[1]
    return None


def repair_merged_labels(rows: list[dict], known: dict[str, set[str]]) -> None:
    """Give unlabelled value rows the names merged into the label of the row above them."""
    index = 0
    while index < len(rows):
        row = rows[index]
        following = []
        for candidate in rows[index + 1:]:
            if candidate["role"] != "unlabelled":
                break
            following.append(candidate)
        if following and row["role"] in ("community", "detail") and row["has_values"] and row["marz_code"]:
            names = split_merged_label(row["label"], len(following) + 1, known.get(row["marz_code"], set()))
            if names:
                for target, name in zip([row, *following], names):
                    target.update(role="community", community=community_name(name), label=name,
                                  label_source="split" if target is not row else row.get("label_source", "cell"))
        index += 1 + len(following)


def attach_overflow(rows: list[dict]) -> None:
    """An unlabelled row holding only the last columns of the community row above it is the end of that row,
    wrapped onto the next PDF line."""
    for index, row in enumerate(rows[1:], 1):
        above = rows[index - 1]
        if row["role"] != "unlabelled" or above["role"] != "community" or not above["has_values"]:
            continue
        columns = {observation[3] for observation in row["values"]}
        if columns and min(columns) > max(observation[3] for observation in above["values"]):
            row.update(role="community", community=above["community"], label=above["label"], label_source="continued",
                       is_town=above.get("is_town", False))


def read_tables(connection, tables: list[dict]) -> tuple[dict, dict]:
    """Text cells and observations of the selected tables, by row."""
    connection.execute("CREATE OR REPLACE TEMP TABLE _community_tables (file_id VARCHAR, table_index INTEGER)")
    connection.executemany("INSERT INTO _community_tables VALUES (?, ?)", [(table["file_id"], table["table_index"]) for table in tables])
    cells = defaultdict(list)
    for file_id, table_index, row_num, col_num, text in connection.execute("""
        SELECT c.file_id, c.table_index, c.row_num, c.col_num, coalesce(c.value_text_normalized, c.value_text) AS text
        FROM raw_cell c JOIN _community_tables USING (file_id, table_index)
        WHERE c.value_number IS NULL AND coalesce(c.value_text_normalized, c.value_text) IS NOT NULL
        ORDER BY c.file_id, c.table_index, c.row_num, c.col_num
    """).fetchall():
        cells[(file_id, table_index, row_num)].append((col_num, text))
    observations = defaultdict(list)
    for record in connection.execute("""
        SELECT o.file_id, o.table_index, o.row_num, o.col_num, o.period_type, c.source_text AS column_label, o.value,
               o.unit_code, mt.table_unit
        FROM budget_observation o JOIN _community_tables USING (file_id, table_index)
        JOIN meta_table mt USING (file_id, table_index)
        LEFT JOIN translation c ON c.text_id = o.column_text_id
        ORDER BY o.file_id, o.table_index, o.row_num, o.col_num
    """).fetchall():
        observations[record[:3]].append(record)
    connection.execute("DROP TABLE _community_tables")
    return cells, observations


def table_rows(key: tuple, row_nums: list[int], cells: dict, observations: dict) -> list[dict]:
    """Rows of one table with their label, label column and the observations to the right of the label."""
    rows = []
    for row_num in row_nums:
        label_col, label = row_label(cells.get(key + (row_num,), []))
        rows.append({"row_num": row_num, "label": label, "label_col": label_col, "label_source": "cell",
                     "observations": observations.get(key + (row_num,), [])})
    label_cols = Counter(row["label_col"] for row in rows if row["label"] and row["observations"])
    default_col = label_cols.most_common(1)[0][0] if label_cols else 1
    for row in rows:
        if row["label_col"] is None:
            row["label_col"] = default_col
        row["values"] = [observation for observation in row["observations"] if observation[3] > row["label_col"]]
    return rows


def classify_columns(table: dict, rows: list[dict], previous: dict[int, dict] | None = None) -> dict[int, dict]:
    """Component and period of every value column of a table, decided once per column. A column of a table
    continued from the preceding one (``previous``) whose header is only PDF debris keeps the preceding
    table's meaning."""
    column_labels, column_periods = defaultdict(Counter), defaultdict(Counter)
    for row in rows:
        for observation in row["values"]:
            col_num, period_type, column_text = observation[3], observation[4], observation[5]
            if column_text:
                column_labels[col_num][column_text] += 1
            column_periods[col_num][period_type] += 1
    columns = {}
    for col_num in column_periods:
        label = column_label(column_labels[col_num])
        if previous and col_num in previous and not (label and LETTER_RE.search(label.split(" > ")[-1])):
            columns[col_num] = previous[col_num]
            continue
        columns[col_num] = {"component": column_component(label, table["transfer_type"]),
                            "period": column_period(label, column_periods[col_num]), "column_label": label}
    return columns


def annual_total(row: dict, columns: dict) -> float | None:
    values = [observation[6] for observation in sorted(row["values"], key=lambda item: item[3])
              if columns[observation[3]]["component"] == "total" and columns[observation[3]]["period"] == "year"]
    return values[0] if values else None


def match_unlabelled(parsed: list[tuple[dict, list[dict], dict]]) -> None:
    """Name an unlabelled row after the community of another table of the same budget year, transfer type and
    marz that has the same annual total, when exactly one community matches (a label lost by PDF extraction)."""
    totals = defaultdict(lambda: defaultdict(set))
    for table, rows, columns in parsed:
        for row in rows:
            total = annual_total(row, columns) if row["role"] == "community" else None
            if total:
                totals[(table["budget_year"], table["transfer_type"], row["marz_code"])][round(total, 1)].add(row["community"])
    for table, rows, columns in parsed:
        for row in rows:
            if row["role"] != "unlabelled" or not row["marz_code"]:
                continue
            total = annual_total(row, columns)
            names = totals[(table["budget_year"], table["transfer_type"], row["marz_code"])].get(round(total, 1)) if total else None
            if names and len(names) == 1:
                name = next(iter(names))
                row.update(role="community", community=name, label=name, label_source="matched")


def reconciliation_gaps(parsed: list[tuple[dict, list[dict], dict]]) -> dict[tuple, float]:
    """Largest gap, per file and transfer type, between the communities' sum and the printed grand total in the annual total
    columns; None when the file prints no grand total. Parts of a table split across pages are added up."""
    sums, counts, grand = defaultdict(float), Counter(), {}
    for table, rows, columns in parsed:
        for row in rows:
            for observation in row["values"]:
                column = columns[observation[3]]
                if column["component"] != "total" or column["period"] != "year":
                    continue
                key = (table["file_id"], table["transfer_type"], observation[3])
                if row["role"] in ("community", "unallocated"):
                    sums[key] += observation[6]
                    counts[key] += 1
                elif row["role"] == "grand_total":
                    grand.setdefault(key, observation[6])
    gaps = {}
    for (file_id, transfer_type, col_num), total in grand.items():
        gap = abs(sums.get((file_id, transfer_type, col_num), 0.0) - total)
        key = (file_id, transfer_type)
        # Printed amounts are rounded to 0.1: the sum of n of them may differ from the printed total by up to 0.05 n.
        tolerance = 1.0 + 0.05 * counts[(file_id, transfer_type, col_num)]
        gaps[key] = max(gaps.get(key, 0.0), gap if gap > tolerance else 0.0)
    return gaps


def cell_unit(unit_code: str, table_unit: str | None, component: str, stated: Counter) -> tuple[str, bool]:
    """Unit of an amount in a per-community table, and whether it was inferred.

    A few annexes state no unit (the 2027 dotation draft, the participatory subventions, some environmental lists);
    their amounts take the table unit or, failing that, the unit stated by every other table of the same transfer
    type (thousand drams). The participatory columns headed «50 percent of the total …» are amounts, not percents.
    """
    if unit_code in MONETARY_UNITS:
        return unit_code, False
    if unit_code == "percent" and component not in ("equal_share", "proportional_share"):
        return unit_code, False
    if table_unit in MONETARY_UNITS:
        return table_unit, True
    if stated:
        return stated.most_common(1)[0][0], True
    return unit_code, False


def stated_unit(units: dict[str, Counter], transfer_type: str) -> Counter:
    """Units stated by the tables of a transfer type, or by all per-community tables when it states none."""
    return units[transfer_type] or sum(units.values(), Counter())


def build_rows(connection) -> tuple[list[dict], list[dict], list[dict]]:
    tables = select_tables(connection)
    cells, observations = read_tables(connection, tables)
    row_nums = defaultdict(set)
    for file_id, table_index, row_num in [*cells, *observations]:
        row_nums[(file_id, table_index)].add(row_num)
    parsed, last_marz = [], {}
    for table in tables:
        key = (table["file_id"], table["table_index"])
        rows = table_rows(key, sorted(row_nums[key]), cells, observations)
        join_wrapped_labels(rows)
        previous = last_marz.get((table["file_id"], table["table_index"] - 1))
        classify_rows(rows, previous)
        marz_rows = [row["marz_code"] for row in rows if row["marz_code"]]
        last_marz[key] = marz_rows[-1] if marz_rows else previous
        parsed.append((table, rows))
    known = defaultdict(set)
    for _, rows in parsed:
        for row in rows:
            if row["role"] == "community" and len(label_units(row["community"])) <= 3:
                known[row["marz_code"]].add(name_keys(row["community"])[0])
    selected, table_columns = [], {}
    for table, rows in parsed:
        repair_merged_labels(rows, known)
        attach_overflow(rows)
        marzes = {row["marz_code"] for row in rows if row["role"] in ("marz", "community") and row["marz_code"]}
        if len(marzes) >= 2:
            table["n_marzes"] = len(marzes)
            columns = classify_columns(table, rows, table_columns.get((table["file_id"], table["table_index"] - 1)))
            table_columns[(table["file_id"], table["table_index"])] = columns
            selected.append((table, rows, columns))
    match_unlabelled(selected)
    gaps = reconciliation_gaps(selected)
    communities_by_file = Counter()
    for table, rows, _ in selected:
        communities_by_file[(table["file_id"], table["transfer_type"])] += sum(1 for row in rows if row["role"] == "community" and row["has_values"])
    largest = defaultdict(int)
    for table, _, _ in selected:
        group = (table["budget_year"], table["transfer_type"])
        largest[group] = max(largest[group], communities_by_file[(table["file_id"], table["transfer_type"])])
    stated_units = defaultdict(Counter)
    for table, rows, _ in selected:
        for row in rows:
            for observation in row["values"]:
                if observation[7] in MONETARY_UNITS:
                    stated_units[table["transfer_type"]][observation[7]] += 1
    table_records, row_records, cell_records = [], [], []
    for table, rows, columns in selected:
        for row in rows:
            row_records.append({**row, "file_id": table["file_id"], "table_index": table["table_index"]})
            for observation in row["values"]:
                column = columns[observation[3]]
                unit, inferred = cell_unit(observation[7], observation[8], column["component"], stated_unit(stated_units, table["transfer_type"]))
                cell_records.append({"file_id": table["file_id"], "table_index": table["table_index"], "row_num": row["row_num"],
                                     "col_num": observation[3], **column, "unit_code": unit, "unit_inferred": inferred})
        group = (table["budget_year"], table["transfer_type"])
        table_records.append({**table,
                              "n_communities": sum(1 for row in rows if row["role"] == "community" and row["has_values"]),
                              "has_quarters": any(column["period"] != "year" for column in columns.values()),
                              "total_gap": gaps.get((table["file_id"], table["transfer_type"])),
                              "is_partial": communities_by_file[(table["file_id"], table["transfer_type"])] < 0.5 * largest[group]})
    return table_records, row_records, cell_records


def community_records(row_records: list[dict], tables: list[dict]) -> tuple[list[dict], dict, dict]:
    """One record per marz and community key, and the key of every community row (stored as row["key"]).

    The key is the base name (without alternative names in parentheses). When two rows of the same table and
    marz share it, as the village Armavir and the town «Արմավիր ք. (Հոկտեմբերյան)» or the town and the village
    of Masis did before 2017, the town keeps the base name, so that it continues into the enlarged community of
    the same name, and the other row takes its full name or, failing that, the village marker «գ.».
    """
    years = {(table["file_id"], table["table_index"]): table["budget_year"] for table in tables}
    community_rows = [row for row in row_records if row["role"] == "community" and row["community"]]
    groups = defaultdict(list)
    for row in community_rows:
        base, _ = name_keys(row["community"])
        groups[(row["file_id"], row["table_index"], row["marz_code"], base)].append(row)
    for (_, _, marz_code, base), rows in groups.items():
        variants = {(name_keys(row["community"])[1], bool(row.get("is_town"))) for row in rows}
        towns = [row for row in rows if row.get("is_town")]
        for row in rows:
            full = name_keys(row["community"])[1]
            if len(variants) == 1 or (row.get("is_town") and len(towns) == 1):
                key = base
            elif full != base:
                key = full
            else:
                key = f"{base} գ."
            row["key"] = (marz_code, key)
    # «Արարատի համայնք» (community of Ararat) uses the genitive of the name.
    keys = {row["key"] for row in community_rows}
    for row in community_rows:
        marz_code, key = row["key"]
        for ending in ("ի", "ու"):
            if key.endswith(ending) and (marz_code, key[: -len(ending)]) in keys:
                row["key"] = (marz_code, key[: -len(ending)])
                break
    forms = defaultdict(Counter)
    budget_years = defaultdict(set)
    for row in community_rows:
        year = years.get((row["file_id"], row["table_index"]))
        forms[row["key"]][(year or 0, row["community"])] += 1
        if year is not None:
            budget_years[row["key"]].add(year)
    current = None
    for row in row_records:
        if row["role"] == "community":
            current = row.get("key")
        elif row["role"] in ("marz", "marz_total", "grand_total", "other"):
            current = None
        elif row.get("community") and current:
            row["key"] = current
    communities, ids, names_by_key = [], {}, {}
    for key, counter in sorted(forms.items()):
        marz_code, name_key = key
        latest = max(year for year, _ in counter)
        name_hy = Counter({name: count for (year, name), count in counter.items() if year == latest}).most_common(1)[0][0]
        names = place_name(name_hy)
        if name_key.endswith(" գ."):
            names.update(hy=f"{names['hy']} գյուղ", en=f"{names['en']} village", ru=f"село {names['ru']}")
        community_id = stable_id("community", f"{marz_code}|{name_key}")
        ids[key] = community_id
        names_by_key[key] = names
        years_seen = sorted(budget_years[key])
        communities.append({
            "community_id": community_id, "marz_code": marz_code, "name_hy": names["hy"], "name_en": names["en"], "name_ru": names["ru"],
            "name_method": names["method"], "first_budget_year": years_seen[0] if years_seen else None,
            "last_budget_year": years_seen[-1] if years_seen else None, "n_budget_years": len(years_seen),
        })
    return communities, ids, names_by_key


def create_tables(connection) -> None:
    connection.execute("""
        CREATE OR REPLACE TABLE dim_marz (
            marz_code VARCHAR PRIMARY KEY, name_hy VARCHAR NOT NULL, name_en VARCHAR NOT NULL, name_ru VARCHAR NOT NULL,
            full_name_hy VARCHAR NOT NULL, full_name_en VARCHAR NOT NULL, full_name_ru VARCHAR NOT NULL
        )""")
    connection.execute("""
        CREATE OR REPLACE TABLE dim_community (
            community_id VARCHAR PRIMARY KEY, marz_code VARCHAR NOT NULL, name_hy VARCHAR NOT NULL, name_en VARCHAR NOT NULL,
            name_ru VARCHAR NOT NULL, name_method VARCHAR NOT NULL, first_budget_year INTEGER, last_budget_year INTEGER,
            n_budget_years INTEGER NOT NULL
        )""")
    connection.execute("""
        CREATE OR REPLACE TABLE community_table (
            file_id VARCHAR NOT NULL, table_index INTEGER NOT NULL, transfer_type VARCHAR NOT NULL, budget_year INTEGER,
            is_draft BOOLEAN NOT NULL, n_marzes INTEGER NOT NULL, n_communities INTEGER NOT NULL, has_quarters BOOLEAN NOT NULL,
            is_report BOOLEAN NOT NULL, is_partial BOOLEAN NOT NULL, total_gap DOUBLE, PRIMARY KEY (file_id, table_index)
        )""")
    connection.execute("""
        CREATE OR REPLACE TABLE community_row (
            file_id VARCHAR NOT NULL, table_index INTEGER NOT NULL, row_num INTEGER NOT NULL, label_col INTEGER NOT NULL,
            row_label VARCHAR, label_source VARCHAR NOT NULL, row_role VARCHAR NOT NULL, marz_code VARCHAR, community_id VARCHAR,
            PRIMARY KEY (file_id, table_index, row_num)
        )""")
    connection.execute("""
        CREATE OR REPLACE TABLE community_cell (
            file_id VARCHAR NOT NULL, table_index INTEGER NOT NULL, row_num INTEGER NOT NULL, col_num INTEGER NOT NULL,
            component VARCHAR NOT NULL, period VARCHAR NOT NULL, column_label VARCHAR, unit_code VARCHAR NOT NULL,
            unit_inferred BOOLEAN NOT NULL,
            PRIMARY KEY (file_id, table_index, row_num, col_num)
        )""")
    comments = {
        "dim_marz": "The ten marzes (provinces) of Armenia and the city of Yerevan, keyed by their ISO 3166-2:AM codes.",
        "dim_community": "Communities named in the per-community annexes (equalization dotations, environmental-fee and participatory subventions), one per marz and name. The identity is the name within the marz: a community enlarged by the 2016-2022 amalgamations keeps the id of the settlement of the same name. English and Russian names are transliterations (name_method), not translations.",
        "community_table": "Source tables that allocate transfers community by community, as recognised from their titles and marz headings.",
        "community_row": "Rows of the per-community tables in source order with their role, marz and community; the marz comes from the preceding marz heading of the source table.",
        "community_cell": "Value columns of the per-community tables classified by what they measure for a community.",
    }
    for table, comment in comments.items():
        connection.execute(f"COMMENT ON TABLE {table} IS '{comment}'")
    column_comments = {
        "dim_marz.marz_code": "ISO 3166-2:AM subdivision code without the AM- prefix (ER is Yerevan).",
        "dim_marz.name_hy": "Short name; full_name_* adds the word marz (province) or city.",
        "dim_community.community_id": "Stable id derived from the marz code and the normalized Armenian name.",
        "dim_community.name_hy": "Most frequent spelling in the sources, without numbering, the word համայնք (community) and town or village markers; a parenthesized former district distinguishes settlements of the same name.",
        "dim_community.name_method": "toponym_manual when every part of the English and Russian names comes from data/translations/toponyms.csv, toponym_rules when transliteration rules produced some part.",
        "dim_community.first_budget_year": "First budget year in which the community appears in a per-community table.",
        "dim_community.n_budget_years": "Number of distinct budget years with the community.",
        "community_table.transfer_type": "equalization_dotation, environmental_subvention or participatory_subvention, from the table title.",
        "community_table.n_communities": "Community rows with at least one value.",
        "community_table.has_quarters": "The table distributes the annual amounts by cumulative quarters (government decision annexes); the law annexes give annual amounts only.",
        "community_table.is_partial": "The file lists fewer than half the communities of the most complete table of the same budget year and transfer type (a partial copy in another annex).",
        "community_table.total_gap": "Largest difference, in the units of the table, between the sum of the communities and the printed grand total in the annual total columns of the file (0 when they agree up to rounding, 1 + 0.05 per community); NULL when no grand total is printed.",
        "community_table.is_report": "The table reports execution (plan and actual) rather than allocating the budget.",
        "community_row.label_col": "Column of the row label; values are the observations to its right.",
        "community_row.row_label": "Row label as printed (first text cell with letters or a parenthesis); for repaired PDF rows the label joined from wrapped rows or the name split from a merged label.",
        "community_row.label_source": "cell (as printed), joined (a label wrapped over several PDF rows), split (a name merged into the label of the row above, matched against the communities of the marz), matched (a lost label recovered from the community with the same annual total in another table of the year), continued (the last columns of the community row above, wrapped onto the next PDF line) or detail (amounts printed on the only programme line of a community).",
        "community_row.row_role": "grand_total, marz (marz heading, carrying the marz total when it has values), marz_total, community, detail (programme or settlement line under a community), unallocated (the unallocated part of the fund), connector (including), continuation (part of a wrapped label), unlabelled (values without a label) or other (titles, headers).",
        "community_row.community_id": "Community of community rows, and of detail and connector rows under a community.",
        "community_cell.period": "Cumulative period of the column: q1, h1 (first half-year), 9m (nine months) or year; decided once per column.",
        "community_cell.unit_code": "Unit of the value: the observation unit, or for annexes that state none the table unit or the unit of the other tables of the transfer type (unit_inferred).",
        "community_cell.unit_inferred": "The unit is not stated for this value and was taken from the table or the other tables of the transfer type (thousand drams).",
        "community_cell.column_label": "Column header that decided component and period (the shortest clean header of the column).",
        "community_cell.component": "total, equalization, compensation (for revenue losses caused by laws), capital_subvention, current_subvention, equal_share, proportional_share or other (base-year amounts, differences, calculation steps).",
    }
    for column, comment in column_comments.items():
        table, name = column.split(".")
        connection.execute(f"COMMENT ON COLUMN {table}.{name} IS '{comment}'")


def update_translations(connection, row_records: list[dict], names_by_key: dict) -> int:
    """Give community and marz labels transliterated names in ``translation``.

    Only labels whose numeric observations mostly lie in community rows are changed, so that a word used both as a
    village name and as a common noun elsewhere keeps its translation there. Manual overrides and official
    parallel titles are never replaced.
    """
    marz_names = {marz["marz_code"]: marz for marz in MARZES}
    wanted = {}
    for row in row_records:
        label = row["label"]
        if row["label_source"] != "cell" or not label:
            continue
        if row["role"] == "community" and row["community"]:
            source = normalize_armenian(label)
            if row["marz_code"] == "ER" and row["community"] == "Երևան":
                en, ru, method = "Yerevan city", "город Ереван", "toponym_manual"
            else:
                # A genitive label or a village sharing its name with a town takes the name of its community.
                aliased = name_keys(row["community"])[0] != row["key"][1]
                names = names_by_key[row["key"]] if aliased else place_name(row["community"])
                en, ru, method = names["en"], names["ru"], names["method"]
                if re.search(r"\sհամայնք[՝:]?$", source):
                    en, ru = f"{en} community", f"община {ru}"
                elif re.search(r"(?:^ք\.|\sք\.?)(?=[՝:]?$|\s*\()", source):
                    en, ru = f"{en} town", f"город {ru}"
            wanted[text_id(label, "hy")] = (label, en, ru, method)
        elif row["role"] == "marz" and row["marz_code"] and row["marz_code"] != "ER":
            marz = marz_names[row["marz_code"]]
            wanted[text_id(label, "hy")] = (label, marz["full_name_en"], marz["full_name_ru"], "toponym_manual")
    if not wanted:
        return 0
    connection.execute("CREATE OR REPLACE TEMP TABLE _toponym (text_id VARCHAR, en VARCHAR, ru VARCHAR, method VARCHAR)")
    connection.executemany("INSERT INTO _toponym VALUES (?, ?, ?, ?)", [(key, en, ru, method) for key, (_, en, ru, method) in wanted.items()])
    connection.execute("""
        CREATE OR REPLACE TEMP TABLE _toponym_usage AS
        SELECT o.row_text_id AS text_id, count(*) AS n,
               count(*) FILTER (r.row_role IN ('community', 'marz')) AS n_community
        FROM budget_observation o
        LEFT JOIN community_row r USING (file_id, table_index, row_num)
        WHERE o.row_text_id IN (SELECT text_id FROM _toponym)
        GROUP BY 1
    """)
    changed = connection.execute("""
        UPDATE translation SET en = t.en, ru = t.ru, method = t.method, reviewed = false
        FROM _toponym t LEFT JOIN _toponym_usage u USING (text_id)
        WHERE translation.text_id = t.text_id
          AND coalesce(translation.method, '') NOT IN ('manual_override', 'minfin_parallel_titles')
          AND coalesce(u.n_community, 0) >= 0.9 * coalesce(u.n, 0)
          AND (translation.en IS DISTINCT FROM t.en OR translation.ru IS DISTINCT FROM t.ru OR translation.method IS DISTINCT FROM t.method)
        RETURNING translation.text_id
    """).fetchall()
    connection.execute("DROP TABLE _toponym")
    connection.execute("DROP TABLE _toponym_usage")
    return len(changed)


def apply(connection) -> dict:
    """Rebuild the community tables and views from the stored cells and observations."""
    tables, rows, cells = build_rows(connection)
    communities, ids, names_by_key = community_records(rows, tables)
    create_tables(connection)
    insert(connection, "dim_marz", [{key: value for key, value in marz.items() if key != "stem"} for marz in MARZES])
    insert(connection, "dim_community", communities)
    insert(connection, "community_table", [{
        "file_id": table["file_id"], "table_index": table["table_index"], "transfer_type": table["transfer_type"],
        "budget_year": table["budget_year"], "is_draft": bool(table["is_draft"]), "n_marzes": table["n_marzes"],
        "n_communities": table["n_communities"], "has_quarters": table["has_quarters"],
        "is_partial": table["is_partial"], "total_gap": table["total_gap"],
        "is_report": bool(re.search(r"հաշվետվություն", normalize_armenian(table["table_title"] or "").lower())),
    } for table in tables])
    insert(connection, "community_row", [{
        "file_id": row["file_id"], "table_index": row["table_index"], "row_num": row["row_num"], "label_col": row["label_col"],
        "row_label": row["label"], "label_source": row["label_source"], "row_role": row["role"], "marz_code": row["marz_code"],
        "community_id": ids.get(row["key"]) if row.get("key") else None,
    } for row in rows])
    insert(connection, "community_cell", cells)
    translated = update_translations(connection, rows, names_by_key)
    connection.execute((config.SQL_DIR / "communities.sql").read_text(encoding="utf-8"))
    summary = {"community_tables": len(tables), "communities": len(communities), "community_rows": sum(row["role"] == "community" for row in rows),
               "toponym_labels": translated}
    log.info("Community tables: %s", summary)
    return summary
