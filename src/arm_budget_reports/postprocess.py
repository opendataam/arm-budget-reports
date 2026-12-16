import re

from .utils import clean_text

SPECIFIC_UNITS = [
    ("amd_billion", r"մլրդ[.\s]*դրամ|միլիարդ[.\s]*դրամ|млрд[.\s]*драм|миллиард[.\s]*драм|billion\s+(?:armenian\s+)?dram|\bamd\s*billion"),
    ("amd_million", r"մլն[.\s]*դրամ|միլիոն[.\s]*դրամ|млн[.\s]*драм|миллион[.\s]*драм|million\s+(?:armenian\s+)?dram|\bamd\s*million"),
    ("amd_thousand", r"հազ[.\s]*դրամ|հազար[.\s]*դրամ|тыс[.\s]*драм|тысяч[а-я]*[.\s]*драм|thousand\s+(?:armenian\s+)?dram|\bamd\s*thousand"),
    ("usd_billion", r"(?:մլրդ|միլիարդ|млрд|миллиард|billion)\s*(?:ամն|сша|us|u\.s\.)?\s*(?:դոլար|доллар|dollar)|\b(?:usd|us\$)\s*(?:billion|bn)"),
    ("usd_million", r"(?:մլն|միլիոն|млн|миллион|million)\s*(?:ամն|сша|us|u\.s\.)?\s*(?:դոլար|доллар|долларов|dollar)|\b(?:usd|us\$)\s*(?:million|mln|m)"),
    ("usd_thousand", r"(?:հազար|հազ|тыс|тысяч|thousand)\s*(?:ամն|сша|us|u\.s\.)?\s*(?:դոլար|доллар|долларов|dollar)|\b(?:usd|us\$)\s*thousand"),
    ("eur_million", r"(?:մլն|միլիոն|млн|миллион|million)\s*(?:եվրո|евро|euro)|\beur\s*million"),
    ("eur_thousand", r"(?:հազար|հազ|тыс|тысяч|thousand)\s*(?:եվրո|евро|euro)|\beur\s*thousand"),
]
GENERIC_UNITS = [
    ("amd", r"\bդրամ\b|\bдрам(?:а|ы|ов)?\b|\barmenian\s+drams?\b|\bamd\b"),
    ("usd", r"\bամն\s*դոլար|\bդոլար\b|\bдоллар(?:ы|ов)?\b|\bus\s+dollars?\b|\bUSD\b|\bUS\$\b"),
    ("eur", r"\bեվրո\b|\bевро\b|\beuros?\b|\bEUR\b|€"),
]
MONETARY_UNITS = {"amd", "amd_thousand", "amd_million", "amd_billion", "usd", "usd_thousand", "usd_million", "usd_billion", "eur", "eur_thousand", "eur_million"}
PERCENT_RE = re.compile(r"%|տոկոս|процент|\bpercent", re.IGNORECASE)


def monetary_units(*values) -> list[str]:
    """Distinct monetary units named in the text; a specific scale wins over the bare currency."""
    combined = clean_text(" ".join(str(value or "") for value in values)).casefold()
    specific = [code for code, pattern in SPECIFIC_UNITS if re.search(pattern, combined, re.IGNORECASE)]
    if specific:
        return specific
    return list(dict.fromkeys(code for code, pattern in GENERIC_UNITS if re.search(pattern, combined, re.IGNORECASE)))


def has_percent(*values) -> bool:
    return bool(PERCENT_RE.search(" ".join(str(value or "") for value in values)))


def resolved_unit(*values, allow_percent: bool = True) -> str:
    """One unambiguous unit for the text, or ``unknown``.

    With ``allow_percent=False`` a percent sign does not veto a monetary unit: table titles such as
    "thousand AMD" stay valid when some columns of the same table are shares or growth rates.
    """
    units = monetary_units(*values)
    percent = has_percent(*values)
    if len(units) == 1 and not (allow_percent and percent):
        return units[0]
    if units:
        return "unknown"
    return "percent" if allow_percent and percent else "unknown"
