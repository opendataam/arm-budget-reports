import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor

import requests

from .utils import clean_text

log = logging.getLogger(__name__)
MARKER_RE = re.compile(r"^\s*@@(\d+)@@\s*(.*)$")
CID_TOKEN_RE = re.compile(r"\(cid:\d+\)")


class LMStudioUnavailable(RuntimeError):
    pass
PRIVATE_USE_RE = re.compile(r"[-]")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def model_input(text: str) -> str:
    text = text.replace("", "»")
    text = PRIVATE_USE_RE.sub("", text)
    text = CONTROL_RE.sub("", text)
    return join_spaced(clean_text(CID_TOKEN_RE.sub(" ", text)))


ARMENIAN_LETTER_RE = re.compile(r"[Ա-Ֆա-և]")
LETTER_DIGIT_RE = re.compile(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])")
NUMBERING_RE = re.compile(r"^(?:\d+(?:\.\d+)*\.?|[-–•])\s+")
SENTENCE_END = (".", "։", "…", "?", "՞", "!")
PROPER_NAMES = "Transliterate names of cities, villages, communities and organisations instead of translating them. "


def join_spaced(text: str) -> str:
    """Join letter-spaced PDF words, such as "Ա ղ յո ւ ս ա կ 0 1 - 0 6" -> "Աղյուսակ 01-06"."""
    out, run = [], []

    def flush():
        if len(run) >= 4 and sum(len(token) == 1 and bool(ARMENIAN_LETTER_RE.match(token)) for token in run) >= 3:
            out.append(LETTER_DIGIT_RE.sub(" ", "".join(run)))
        else:
            out.extend(run)
        run.clear()

    for token in text.split(" "):
        if 1 <= len(token) <= 2 and not (len(token) == 2 and token.isupper()):
            run.append(token)
        else:
            flush()
            out.append(token)
    flush()
    return " ".join(out)


PROMPT_ECHO_RE = re.compile(
    r"(?i)(?:professional|профессиональн|պրոֆեսիոնալ)\w*.{0,60}(?:translat|перевод|թարգման)"
    r"|(?:translat|перевод|թարգման)\w*.{0,60}(?:professional|профессиональн|պրոֆեսիոնալ)"
    r"|unable to translate|cannot translate|не могу перевести|невозможно перевести|русский перевод:|армянский текст:")


# Armenian puts its question mark (՞) over the stressed word, not at the end, and headings ask without any mark at all.
QUESTION_RE = re.compile(r"[?՞]|^[\W\d_]*(?:ինչ|ով|ում|որքան|որտեղ|երբ)|(?<!\w)արդյոք(?!\w)", re.IGNORECASE)


class RejectedTranslation(ValueError):
    """The model answered, but not with a usable translation."""


class KeptSource(str):
    """The source text, kept in place of a translation the model could not give; ``method`` marks it in the memory."""
    method = "source_text_kept"


def is_suspicious(source: str, value: str) -> bool:
    """Typical hallucinations of translation models: a question nobody asked, an echo of the prompt,
    or an answer far longer than the label, such as a guessed expansion of an abbreviation."""
    if not value:
        return True
    if value.rstrip().endswith("?") and not QUESTION_RE.search(source):
        return True
    if PROMPT_ECHO_RE.search(value) and not PROMPT_ECHO_RE.search(source):
        return True
    return len(value) > 3 * len(source) + 30


def wrong_language(value: str, source_lang: str, target_lang: str) -> bool:
    """Output with letters but none in the target script: English given for Armenian, or for Russian from Armenian."""
    if target_lang == "hy":
        script = ARMENIAN_LETTER_RE
    elif target_lang == "ru" and source_lang == "hy":
        script = re.compile(r"[Ѐ-ӿ]")
    else:
        return False
    return not script.search(value) and bool(re.search(r"[^\W\d_]", value, re.UNICODE))


def finish(source: str, value: str) -> str:
    """Drop the full stop the model adds to labels and keep the item numbering of the source."""
    source = source.strip()
    value = value.replace("́", "")  # stress marks the model sometimes puts on Russian words
    if value.endswith(".") and not value.endswith("..") and not source.endswith(SENTENCE_END):
        value = value[:-1].rstrip()
    prefix = NUMBERING_RE.match(source)
    if prefix and not NUMBERING_RE.match(value):
        value = prefix.group(0) + value
    return value


class LMStudioTranslator:
    def __init__(self):
        self.model = os.environ.get("LMSTUDIO_MODEL", "translategemma-12b-it")
        self.fallback_model = os.environ.get("LMSTUDIO_FALLBACK_MODEL") or None
        self.base_url = os.environ.get("LMSTUDIO_URL", "http://127.0.0.1:1234/v1")
        self.method_prefix = "lmstudio_" + re.sub(r"[^a-z0-9]+", "_", self.model.casefold()).strip("_")
        if self.fallback_model:
            fallback = re.sub(r"[^a-z0-9]+", "_", self.fallback_model.casefold()).strip("_")
            self.method_prefix += f"_with_{fallback}_fallback"
        self.workers = int(os.environ.get("LMSTUDIO_WORKERS", "2"))

    def post_chat(self, model: str, prompt: str, max_tokens: int):
        try:
            response = requests.post(self.base_url + "/chat/completions", json={
                "model": model, "messages": [{"role": "user", "content": prompt}],
                "temperature": 0, "max_tokens": max_tokens, "stream": False,
            }, timeout=240)
        except requests.ConnectionError as error:
            raise LMStudioUnavailable(f"LM Studio is unavailable at {self.base_url}: {error}") from error
        if response.status_code >= 400:
            body = response.text[:1500]
            if "model not found" in body.casefold() or "cannot find a model" in body.casefold():
                raise LMStudioUnavailable(f"LM Studio model {model} is not loaded: {body}")
            raise ValueError(f"LM Studio HTTP {response.status_code}: {body}")
        return response

    def batches(self, texts, size=16, max_chars=2000):
        batch = []
        length = 0
        for text in texts:
            if batch and (len(batch) >= size or length + len(text) + 1 > max_chars):
                yield batch
                batch, length = [], 0
            batch.append(text)
            length += len(text) + 1
        if batch:
            yield batch

    def request(self, batch: list[str], source_lang: str, target_lang: str) -> list[str]:
        names = {"hy": "Armenian", "en": "English", "ru": "Russian"}
        model_batch = [model_input(text) or text for text in batch]
        source = "\n".join(f"@@{index}@@ {text}" for index, text in enumerate(model_batch, 1))
        prompt = (f"You are a professional {names[source_lang]} ({source_lang}) to {names[target_lang]} ({target_lang}) translator. "
                  "Translate each numbered item. Return one line per item with exactly the same @@number@@ marker and only its translation. "
                  "Preserve numbers, acronyms and proper names accurately. " + PROPER_NAMES + "Do not add explanations, markdown or blank lines. "
                  + ("Ответьте только на русском языке, не используйте английский язык. " if target_lang == "ru" else "")
                  + "\n\n" + source)
        response = self.post_chat(self.model, prompt, min(4096, max(512, sum(len(text) for text in batch))))
        content = response.json()["choices"][0]["message"]["content"]
        parsed = {int(match.group(1)): clean_text(match.group(2)) for line in content.splitlines() if (match := MARKER_RE.match(line))}
        if len(parsed) != len(batch) or any(not parsed.get(index) for index in range(1, len(batch) + 1)):
            raise ValueError(f"LM Studio marker mismatch: expected {len(batch)}, got {len(parsed)}; source={batch!r}; response={content[:2000]!r}")
        return [parsed[index] for index in range(1, len(batch) + 1)]

    def translate_batch(self, batch: list[str], source_lang: str, target_lang: str) -> list[str]:
        translated = None
        for attempt in range(2):
            try:
                translated = self.request(batch, source_lang, target_lang)
                break
            except (requests.RequestException, ValueError):
                if attempt == 1:
                    break
        if translated is None:
            translated = [None] * len(batch)
        for index, value in enumerate(translated):
            if value is None or is_suspicious(batch[index], value) or wrong_language(value, source_lang, target_lang):
                try:
                    translated[index] = self.request_single(batch[index], source_lang, target_lang)
                except RejectedTranslation as error:
                    log.warning("Keeping the source text of %r: %s", batch[index], error.__cause__ or error)
                    translated[index] = KeptSource(batch[index])
                except (requests.RequestException, ValueError) as error:
                    log.warning("No LM Studio translation for %r: %s", batch[index], error.__cause__ or error)
                    translated[index] = None
        return [value if isinstance(value, KeptSource) else finish(text, value) if value else None
                for text, value in zip(batch, translated)]

    def request_single(self, text: str, source_lang: str, target_lang: str) -> str:
        names = {"hy": "Armenian", "en": "English", "ru": "Russian"}
        model_text = model_input(text) or text
        prompt = (f"You are a professional {names[source_lang]} ({source_lang}) to {names[target_lang]} ({target_lang}) translator. "
                  f"Produce only the {names[target_lang]} translation, without explanations or commentary. Preserve numbers, acronyms and proper names accurately. " + PROPER_NAMES
                  + ("Ответьте только на русском языке, не используйте английский язык. " if target_lang == "ru" else "")
                  + f"Translate the following text:\n\n{model_text}")
        models = [self.model, self.model] + ([self.fallback_model] if self.fallback_model else [])
        last_error = None
        for model in models:
            model_prompt = prompt
            if model != self.model:
                model_prompt = (f"You are a professional {names[source_lang]} ({source_lang}) to {names[target_lang]} ({target_lang}) translator. "
                                "Translate each numbered item. Return one line per item with exactly the same @@number@@ marker and only its translation. "
                                "Preserve numbers, acronyms and proper names accurately. " + PROPER_NAMES + "Do not add explanations, markdown or blank lines. "
                                + ("Ответьте только на русском языке, не используйте английский язык. " if target_lang == "ru" else "")
                                + f"\n\n@@1@@ {model_text}")
            try:
                response = self.post_chat(model, model_prompt, min(4096, max(512, len(text))))
                raw_value = response.json()["choices"][0]["message"]["content"]
                if model != self.model:
                    marker = re.search(r"^\s*@@1@@\s*(.*)$", raw_value, re.MULTILINE)
                    if marker:
                        raw_value = marker.group(1)
                for marker in ("Translate the following text:", "Переведите следующий текст:"):
                    if marker in raw_value:
                        raw_value = raw_value.rsplit(marker, 1)[1]
                value = clean_text(raw_value)
                if not value:
                    raise RejectedTranslation("Empty LM Studio translation")
                if wrong_language(value, source_lang, target_lang):
                    raise RejectedTranslation(f"LM Studio returned no {target_lang} text")
                if is_suspicious(text, value):
                    raise RejectedTranslation(f"LM Studio returned a hallucination: {value[:200]!r}")
                if model != self.model:
                    log.warning("Used %s fallback for %r", model, text)
                return value
            except (requests.RequestException, ValueError) as error:
                last_error = error
        failure = RejectedTranslation if isinstance(last_error, RejectedTranslation) else ValueError
        raise failure(f"LM Studio translation failed for {text!r}") from last_error

    def translate_pair(self, texts: list[str], source_lang: str, target_lang: str) -> list[str]:
        if source_lang not in ("hy", "en", "ru") or target_lang not in ("hy", "en", "ru") or source_lang == target_lang:
            raise ValueError(f"Unsupported LM Studio translation pair: {source_lang}->{target_lang}")
        groups = list(self.batches(texts))
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            translated = list(pool.map(lambda batch: self.translate_batch(batch, source_lang, target_lang), groups))
        return [value for group in translated for value in group]

    def translate_records(self, batch: list[tuple[str, dict]], source_lang: str, target_lang: str) -> list[str]:
        return self.translate_pair([record["source_text"] for _, record in batch], source_lang, target_lang)
