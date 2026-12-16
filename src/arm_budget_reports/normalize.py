import re
import unicodedata

from .utils import clean_text, stable_id

ARMENIAN_RE = re.compile(r"[Ա-Ֆա-ֆ]")
CYRILLIC_RE = re.compile(r"[Ѐ-ӿ]")
LATIN_RE = re.compile(r"[A-Za-z]")
YEAR_RE = re.compile(r"(?<!\d)((?:19|20)\d{2})(?!\d)")
TOTAL_RE = re.compile(r"ընդամենը|ընդհանուր|итого|всего|\btotal\b|ընդամենը", re.IGNORECASE)
NUMBER_RE = re.compile(r"^[+\-]?(?:\d[\d\s\u00a0\u202f.,]*|[.,]\d+)$")
MONTHS = {
    "հունվար": 1, "փետրվար": 2, "մարտ": 3, "ապրիլ": 4, "մայիս": 5, "հունիս": 6,
    "հուլիս": 7, "օգոստոս": 8, "սեպտեմբեր": 9, "հոկտեմբեր": 10, "նոյեմբեր": 11, "դեկտեմբեր": 12,
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4, "мая": 5, "май": 5, "июн": 6,
    "июл": 7, "август": 8, "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}


def detect_language(value) -> str:
    text = str(value or "")
    armenian = len(ARMENIAN_RE.findall(text))
    cyrillic = len(CYRILLIC_RE.findall(text))
    latin = len(LATIN_RE.findall(text))
    if armenian and armenian >= max(cyrillic, latin):
        return "hy"
    if cyrillic and cyrillic > latin:
        return "ru"
    if latin:
        return "en"
    return "und"


def display_value(value) -> str:
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return clean_text(value)


def parse_number(value) -> tuple[float, str] | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value), "number"
    text = clean_text(value)
    is_percent = text.endswith("%")
    if is_percent:
        text = text[:-1].strip()
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1].strip()
    if not text or not NUMBER_RE.fullmatch(text):
        return None
    text = re.sub(r"\s+", "", text)
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        parts = text.split(",")
        if len(parts) > 2 and all(len(part) == 3 for part in parts[1:]):
            text = "".join(parts)
        elif len(parts) == 2:
            text = text.replace(",", ".")
        else:
            return None
    elif text.count(".") > 1:
        parts = text.split(".")
        if not all(len(part) == 3 for part in parts[1:]):
            return None
        text = "".join(parts)
    try:
        number = float(text)
    except ValueError:
        return None
    return (-abs(number) if negative else number), "percent" if is_percent else "number"


def text_id(value: str, lang: str | None = None) -> str:
    source_lang = lang or detect_language(value)
    return stable_id("text", f"{source_lang}|{clean_text(value)}")


def translation_record(value: str, lang: str | None = None) -> dict | None:
    source_text = clean_text(value)
    source_lang = lang or detect_language(source_text)
    if not source_text or source_lang == "und" or not re.search(r"[^\W\d_]", source_text, re.UNICODE):
        return None
    return {
        "text_id": text_id(source_text, source_lang), "source_lang": source_lang, "source_text": source_text,
        "hy": source_text if source_lang == "hy" else None,
        "en": source_text if source_lang == "en" else None,
        "ru": source_text if source_lang == "ru" else None,
        "method": "original", "reviewed": False,
    }


def unit_for(*values) -> str:
    combined = clean_text(" ".join(str(value or "") for value in values)).casefold()
    has_percent = bool(re.search(r"\b\d+(?:[.,]\d+)?\s*%|տոկոս|процент|\bpercent", combined))
    patterns = [
        ("amd_billion", r"մլրդ[.\s]*դրամ|միլիարդ[.\s]*դրամ|млрд[.\s]*драм|миллиард[.\s]*драм|billion\s+(?:armenian\s+)?dram|\bamd\s*billion"),
        ("amd_million", r"մլն[.\s]*դրամ|միլիոն[.\s]*դրամ|млн[.\s]*драм|миллион[.\s]*драм|million\s+(?:armenian\s+)?dram|\bamd\s*million"),
        ("amd_thousand", r"հազ[.\s]*դրամ|հազար[.\s]*դրամ|тыс[.\s]*драм|тысяч[а-я]*[.\s]*драм|thousand\s+(?:armenian\s+)?dram|\bamd\s*thousand"),
        ("amd", r"\bդրամ|\bдрам|\barmenian\s+dram|\bamd\b"),
    ]
    matches = [code for code, pattern in patterns if re.search(pattern, combined)]
    if len(matches) > 1 or (matches and has_percent):
        return "unknown"
    if matches:
        return matches[0]
    return "percent" if has_percent else "unknown"


def multiplier(unit_code: str) -> float | None:
    return {"amd": 1.0, "amd_thousand": 1_000.0, "amd_million": 1_000_000.0, "amd_billion": 1_000_000_000.0}.get(unit_code)


def reference_period(*values) -> tuple[int | None, str, int | None, int | None]:
    combined = clean_text(" ".join(str(value or "") for value in values)).casefold()
    years = [int(match.group(1)) for match in YEAR_RE.finditer(combined)]
    year = years[-1] if years else None
    folded = unicodedata.normalize("NFC", combined)
    if re.search(r"եռամսյակ|квартал|\bq[1-4]\b|quarter", folded):
        quarter = None
        numeric = re.search(r"\b([1-4])(?:-[^\W\d_]*)?\s*(?:\u0565\u057c\u0561\u0574\u057d\u0575\u0561\u056f|квартал)|\bq([1-4])\b", folded)
        roman = re.search(r"\b(iv|iii|ii|i)\b\s*(?:\u0565\u057c\u0561\u0574\u057d\u0575\u0561\u056f|квартал|quarter)", folded)
        if numeric:
            quarter = int(numeric.group(1) or numeric.group(2))
        elif roman:
            quarter = {"i": 1, "ii": 2, "iii": 3, "iv": 4}[roman.group(1)]
        else:
            words = [("առաջին", 1), ("երկրորդ", 2), ("երրորդ", 3), ("չորրորդ", 4), ("перв", 1), ("втор", 2), ("трет", 3), ("четверт", 4)]
            quarter = next((number for word, number in words if word in folded), None)
        return year, "quarter", None, quarter
    is_ytd = bool(re.search(r"нарастающ|с начала года|year.to.date|\bytd\b|կուտակ|հունվար\w*\s*[-–—]|январ\w*\s*[-–—]|january\s*[-–—]", folded))
    months = [(folded.find(name), month) for name, month in MONTHS.items() if name in folded]
    if months:
        month = max(months)[1]
        return year, "ytd" if is_ytd else "month", month, (month - 1) // 3 + 1 if is_ytd else None
    return year, "year" if year else "unknown", None, None


def value_kind(unit_code: str, row_label: str, column_label: str, value: float, number_kind: str = "number") -> str:
    labels = f"{row_label} {column_label}".casefold()
    if number_kind == "percent" or unit_code == "percent":
        return "percentage"
    if re.search(r"կոդ|դասիչ|код|классифик|\bcode\b", labels):
        return "code"
    if re.search(r"տարի|год|\byear\b", labels) and float(value).is_integer() and 1900 <= value <= 2100:
        return "year"
    if multiplier(unit_code) is not None:
        return "amount"
    return "number"
