"""Armenian place names in English and Russian.

Community names are proper names: machine translation turns them into words ("Արևուտ" → "West",
"ԵՐԵՎԱՆ ՔԱՂԱՔ" → "ЕРЕВАН СИТИ"). They are transliterated instead, with the conventional English
romanization of Armenian place names (Ashtarak, Vagharshapat, Yeghegnadzor) and the conventional Russian
rendering (Аштарак, Вагаршапат, Гюмри). Established exonyms that the rules cannot produce, such as
Эчмиадзин or Дилижан, come from ``data/translations/toponyms.csv``.
"""

import csv
import re
from functools import lru_cache

from . import config
from .utils import clean_text

TOPONYMS_PATH = config.TRANSLATIONS_DIR / "toponyms.csv"
TOPONYM_FIELDS = ("hy", "en", "ru", "note")

VOWELS = set("աեէըիոօ")
VOICELESS = set("կտպքսշցծթփչխճ")
LATIN = {
    "ա": "a", "բ": "b", "գ": "g", "դ": "d", "զ": "z", "է": "e", "ը": "y", "թ": "t", "ժ": "zh", "ի": "i",
    "լ": "l", "խ": "kh", "ծ": "ts", "կ": "k", "հ": "h", "ձ": "dz", "ղ": "gh", "ճ": "ch", "մ": "m", "յ": "y",
    "ն": "n", "շ": "sh", "չ": "ch", "պ": "p", "ջ": "j", "ռ": "r", "ս": "s", "վ": "v", "տ": "t", "ր": "r",
    "ց": "ts", "ւ": "v", "փ": "p", "ք": "k", "օ": "o", "ֆ": "f",
}
CYRILLIC = {
    "ա": "а", "բ": "б", "գ": "г", "դ": "д", "զ": "з", "է": "э", "ը": "ы", "թ": "т", "ժ": "ж", "ի": "и",
    "լ": "л", "խ": "х", "ծ": "ц", "կ": "к", "հ": "", "ձ": "дз", "ղ": "г", "ճ": "ч", "մ": "м", "ն": "н",
    "շ": "ш", "չ": "ч", "պ": "п", "ջ": "дж", "ռ": "р", "ս": "с", "վ": "в", "տ": "т", "ր": "р", "ց": "ц",
    "ւ": "в", "փ": "п", "ք": "к", "օ": "о", "ֆ": "ф",
}
IOTATED = {"ա": "я", "ե": "е", "ու": "ю", "ո": "ё"}
ARMENIAN_WORD_RE = re.compile(r"[\u0531-\u0587]+")


def normalize_armenian(value: str) -> str:
    """NFC text with the ligature և for the letter pair եւ and the Armenian apostrophe-free form."""
    return clean_text(value).replace("եւ", "և").replace("ԵՒ", "ԵՎ").replace("Եւ", "Եվ")


def armenian_lower(value: str) -> str:
    """Lowercase Armenian text; capitals spell the ligature և as ԵՎ, which becomes և again inside a word."""
    return re.sub(r"(?<=[\u0561-\u0587])եվ", "և", normalize_armenian(value).lower())


def armenian_capitalize(value: str) -> str:
    """Turn an all-capitals name such as «ԵՐԵՎԱՆ» or «ՆՈՐ ՆՈՐՔ» into «Երևան», «Նոր Նորք»."""
    lowered = armenian_lower(value)
    return re.sub(r"(^|[\s(-])([\u0561-\u0586])", lambda match: match.group(1) + match.group(2).upper(), lowered)


def _letters(word: str) -> list[str]:
    """Letters of a lowercase Armenian word, with the digraph ու as one letter."""
    letters, index = [], 0
    while index < len(word):
        if word.startswith("ու", index):
            letters.append("ու")
            index += 2
        else:
            letters.append(word[index])
            index += 1
    return letters


def _is_vowel(letter: str | None) -> bool:
    return letter is not None and (letter in VOWELS or letter == "ու")


def _latin_word(word: str) -> str:
    letters, output = _letters(word), []
    for index, letter in enumerate(letters):
        previous = letters[index - 1] if index else None
        initial_or_after_vowel = previous is None or _is_vowel(previous)
        if letter == "ու":
            output.append("u")
        elif letter == "ե":
            output.append("ye" if initial_or_after_vowel else "e")
        elif letter == "ո":
            output.append("vo" if previous is None else "o")
        elif letter == "և":
            output.append("yev" if previous is None else "ev")
        else:
            output.append(LATIN.get(letter, letter))
    return "".join(output)


def _cyrillic_word(word: str) -> str:
    letters, output = _letters(word), []
    index = 0
    while index < len(letters):
        letter = letters[index]
        previous = letters[index - 1] if index else None
        following = letters[index + 1] if index + 1 < len(letters) else None
        if letter == "յ":
            if following in IOTATED and previous is not None:
                output.append(IOTATED[following])
                index += 2
                continue
            output.append("й")
        elif letter == "ու":
            output.append("у")
        elif letter == "ե":
            output.append("е")
        elif letter == "ո":
            output.append("во" if previous is None else "о")
        elif letter == "և":
            output.append("ев")
        elif letter == "ղ":
            output.append("х" if following is None or following in VOICELESS else "г")
        elif letter == "ա" and previous == "ի" and following is None:
            output.append("я")
        else:
            output.append(CYRILLIC.get(letter, letter))
        index += 1
    return "".join(output)


def _capitalize(word: str) -> str:
    return word[:1].upper() + word[1:]


def _transliterate(value: str, word_rule) -> str:
    def replace(match: re.Match) -> str:
        source = match.group(0)
        converted = word_rule(armenian_lower(source))
        return converted.upper() if len(source) > 1 and source.isupper() else _capitalize(converted)

    return ARMENIAN_WORD_RE.sub(replace, normalize_armenian(value))


def to_latin(value: str) -> str:
    """Rule-based English romanization of an Armenian place name."""
    return _transliterate(value, _latin_word)


def to_cyrillic(value: str) -> str:
    """Rule-based Russian rendering of an Armenian place name."""
    return _transliterate(value, _cyrillic_word)


@lru_cache(maxsize=1)
def manual_names() -> dict[str, dict]:
    """Curated names keyed by the lowercase Armenian form."""
    if not TOPONYMS_PATH.exists():
        return {}
    with TOPONYMS_PATH.open(encoding="utf-8", newline="") as stream:
        return {armenian_lower(record["hy"]): record for record in csv.DictReader(stream) if record.get("hy")}


def _word_names(value: str, lang: str) -> tuple[str, bool]:
    """Transliterate word by word, taking curated forms for whole names and single words."""
    manual = manual_names()
    rule = to_latin if lang == "en" else to_cyrillic
    parts = re.split(r"(\s+|-)", value)
    output, all_manual = [], True
    for part in parts:
        if not ARMENIAN_WORD_RE.search(part):
            output.append(part)
            continue
        record = manual.get(armenian_lower(part))
        if record and record.get(lang):
            output.append(record[lang])
        else:
            all_manual = False
            output.append(rule(part))
    return "".join(output), all_manual


def split_groups(value: str) -> tuple[str, list[str]]:
    """A name and its top-level parenthesized parts: «Ագարակավան (Ագարակ (Թալինի շրջ.))» gives
    ("Ագարակավան", ["Ագարակ (Թալինի շրջ.)"])."""
    base, groups, depth, current = [], [], 0, []
    for char in value:
        if char == "(":
            if depth:
                current.append(char)
            depth += 1
        elif char == ")" and depth:
            depth -= 1
            if depth:
                current.append(char)
            else:
                groups.append(clean_text("".join(current)))
                current = []
        elif depth:
            current.append(char)
        else:
            base.append(char)
    if current:
        groups.append(clean_text("".join(current)))
    return clean_text("".join(base)), [group for group in groups if group]


def place_name(value: str) -> dict:
    """English and Russian forms of an Armenian place name, with the method that produced them.

    A curated entry for the whole name wins; otherwise each word takes its curated form or the rules. A part in
    parentheses is either a former-district qualifier such as «(Աշտարակի շրջ.)», which becomes «(Ashtarak
    district)» / «(Аштаракский район)», or an alternative or former name, translated the same way.
    """
    name = normalize_armenian(value)
    record = manual_names().get(armenian_lower(name))
    if record and record.get("en") and record.get("ru"):
        return {"hy": name, "en": record["en"], "ru": record["ru"], "method": "toponym_manual"}
    base, groups = split_groups(name)
    en, en_manual = _word_names(base, "en")
    ru, ru_manual = _word_names(base, "ru")
    manual = en_manual and ru_manual
    for group in groups:
        district = district_names(group)
        if district:
            part = {"en": district["en"], "ru": district["ru"]}
            manual = manual and district["manual"]
        elif re.match(r"նախկինում[՝:]?\s*", group):
            former = place_name(re.sub(r"^նախկինում[՝:]?\s*", "", group))
            part = {"en": f"formerly {former['en']}", "ru": f"бывш. {former['ru']}"}
            manual = manual and former["method"] == "toponym_manual"
        else:
            alias = place_name(group)
            part = {"en": alias["en"], "ru": alias["ru"]}
            manual = manual and alias["method"] == "toponym_manual"
        en = f"{en} ({part['en']})"
        ru = f"{ru} ({part['ru']})"
    return {"hy": name, "en": en, "ru": ru, "method": "toponym_manual" if manual else "toponym_rules"}


DISTRICT_RE = re.compile(r"^(?P<name>.+?)\s+(?:շրջ(?:ան)?\.?|տարածաշրջան|տ/շ)$")


def district_names(qualifier: str) -> dict | None:
    """Translate a former-district qualifier such as «Աշտարակի շրջ.»."""
    match = DISTRICT_RE.match(normalize_armenian(qualifier))
    if not match:
        return None
    genitive = match.group("name")
    record = manual_names().get(armenian_lower(f"{genitive} շրջ."))
    if record and record.get("en") and record.get("ru"):
        return {"en": record["en"], "ru": record["ru"], "manual": True}
    stem = re.sub(r"(?:ու|ի)$", "", genitive)
    return {"en": f"{to_latin(stem)} district", "ru": f"{to_cyrillic(stem)} район", "manual": False}
