import logging
import os
import re

from . import config
from .utils import clean_text

os.environ.setdefault("HF_HOME", str(config.DATA_DIR / "cache" / "huggingface"))
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

log = logging.getLogger(__name__)
MODEL_ID = "facebook/nllb-200-distilled-600M"
REVISION = "f8d333a098d19b4fd9a8b18f94170487ad3f821d"
LANGUAGE_CODES = {"hy": "hye_Armn", "en": "eng_Latn", "ru": "rus_Cyrl"}


class LocalTranslator:
    method_prefix = "nllb200_pytorch"
    def __init__(self):
        import torch

        self.torch = torch
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.model = None
        self.tokenizer = None
        self.batch_size = 8 if self.device == "mps" else 4
        log.info("Local NLLB-200 translation device: %s", self.device)

    def load(self):
        if self.model is None:
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            log.info("Loading %s at %s", MODEL_ID, REVISION)
            self.tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=REVISION)
            self.model = AutoModelForSeq2SeqLM.from_pretrained(MODEL_ID, revision=REVISION).to(self.device)
            self.model.eval()
            self.model.generation_config.max_length = None
        return self.tokenizer, self.model

    def pieces(self, text: str, tokenizer) -> list[str]:
        tokens = tokenizer(text, add_special_tokens=False)["input_ids"]
        if len(tokens) <= 400:
            return [text]
        whitespace = list(re.finditer(r"\s+", text))
        if not whitespace:
            chunks = []
            for start in range(0, len(tokens), 400):
                piece = tokenizer.decode(tokens[start:start + 400], skip_special_tokens=True).strip()
                if piece:
                    chunks.append(piece)
            return chunks or [text]
        midpoint = len(text) / 2
        split = min(whitespace, key=lambda match: abs(match.start() - midpoint))
        left = text[:split.start()].strip()
        right = text[split.end():].strip()
        if not left or not right:
            return [text]
        return self.pieces(left, tokenizer) + self.pieces(right, tokenizer)

    def translate_pair(self, texts: list[str], source_lang: str, target_lang: str) -> list[str]:
        if source_lang not in LANGUAGE_CODES or target_lang not in LANGUAGE_CODES or source_lang == target_lang:
            raise ValueError(f"Unsupported local translation pair: {source_lang}->{target_lang}")
        tokenizer, model = self.load()
        tokenizer.src_lang = LANGUAGE_CODES[source_lang]
        forced_bos = tokenizer.convert_tokens_to_ids(LANGUAGE_CODES[target_lang])
        pieces = []
        for index, text in enumerate(texts):
            for piece in self.pieces(text, tokenizer):
                pieces.append((index, piece))
        output = [[] for _ in texts]
        with self.torch.inference_mode():
            for start in range(0, len(pieces), self.batch_size):
                batch = pieces[start:start + self.batch_size]
                encoded = tokenizer([piece for _, piece in batch], return_tensors="pt", padding=True, truncation=True, max_length=480)
                encoded = {key: value.to(self.device) for key, value in encoded.items()}
                generated = model.generate(**encoded, max_new_tokens=512, num_beams=2, forced_bos_token_id=forced_bos)
                decoded = tokenizer.batch_decode(generated, skip_special_tokens=True)
                for (index, _), value in zip(batch, decoded):
                    value = clean_text(value)
                    if not value:
                        raise ValueError(f"Empty local translation for {source_lang}->{target_lang}")
                    output[index].append(value)
        return [clean_text(" ".join(parts)) for parts in output]

    def translate_records(self, batch: list[tuple[str, dict]], source_lang: str, target_lang: str) -> list[str]:
        return self.translate_pair([record["source_text"] for _, record in batch], source_lang, target_lang)


class CTranslate2Translator(LocalTranslator):
    method_prefix = "nllb200_ct2_int8"

    def __init__(self):
        import ctranslate2
        import torch

        self.ctranslate2 = ctranslate2
        self.device = "mps" if torch.backends.mps.is_available() else "cpu"
        self.compute_type = "float16" if self.device == "mps" else "int8"
        self.tokenizer = None
        self.translator = None
        self.threads = 1 if self.device == "mps" else min(4, os.cpu_count() or 1)
        self.max_batch_size = 128 if self.device == "mps" else 32
        log.info("Local CTranslate2 int8 model: device=%s, compute=%s", self.device, self.compute_type)

    def load(self):
        if self.translator is None:
            from transformers import AutoTokenizer

            self.tokenizer = AutoTokenizer.from_pretrained(MODEL_ID, revision=REVISION, local_files_only=True)
            model_path = config.DATA_DIR / "cache" / "ct2" / "nllb-200-distilled-600M"
            self.translator = self.ctranslate2.Translator(str(model_path), device=self.device, compute_type=self.compute_type,
                                                          inter_threads=1 if self.device == "mps" else self.threads,
                                                          intra_threads=1 if self.device == "mps" else 2)
        return self.tokenizer, self.translator

    def translate_pair(self, texts: list[str], source_lang: str, target_lang: str) -> list[str]:
        if source_lang not in LANGUAGE_CODES or target_lang not in LANGUAGE_CODES or source_lang == target_lang:
            raise ValueError(f"Unsupported local translation pair: {source_lang}->{target_lang}")
        tokenizer, translator = self.load()
        tokenizer.src_lang = LANGUAGE_CODES[source_lang]
        pieces = []
        for index, text in enumerate(texts):
            for piece in self.pieces(text, tokenizer):
                pieces.append((index, piece))
        source_tokens = [tokenizer.convert_ids_to_tokens(tokenizer.encode(piece)) for _, piece in pieces]
        target_prefix = [[LANGUAGE_CODES[target_lang]] for _ in pieces]
        results = translator.translate_batch(source_tokens, target_prefix=target_prefix, beam_size=2, max_decoding_length=512,
                                             batch_type="tokens", max_batch_size=self.max_batch_size)
        output = [[] for _ in texts]
        for (index, piece), result in zip(pieces, results):
            target = result.hypotheses[0][1:]
            value = clean_text(tokenizer.decode(tokenizer.convert_tokens_to_ids(target), skip_special_tokens=True))
            if not value:
                log.warning("Retrying an empty translation with beam 4: %r", piece)
                retry_source = tokenizer.convert_ids_to_tokens(tokenizer.encode(piece))
                retry = translator.translate_batch([retry_source], target_prefix=[[LANGUAGE_CODES[target_lang]]], beam_size=4, max_decoding_length=512)
                target = retry[0].hypotheses[0][1:]
                value = clean_text(tokenizer.decode(tokenizer.convert_tokens_to_ids(target), skip_special_tokens=True))
            if not value and any(mark in piece for mark in ("«", "»", "`")):
                simplified = piece.replace("«", "").replace("»", "").replace("`", "")
                retry_source = tokenizer.convert_ids_to_tokens(tokenizer.encode(simplified))
                retry = translator.translate_batch([retry_source], target_prefix=[[LANGUAGE_CODES[target_lang]]], beam_size=2, max_decoding_length=512)
                target = retry[0].hypotheses[0][1:]
                value = clean_text(tokenizer.decode(tokenizer.convert_tokens_to_ids(target), skip_special_tokens=True))
            if not value:
                raise ValueError(f"Empty CTranslate2 translation for {source_lang}->{target_lang}: {piece!r}")
            output[index].append(value)
        return [clean_text(" ".join(parts)) for parts in output]


def create_local_translator() -> LocalTranslator:
    model = config.DATA_DIR / "cache" / "ct2" / "nllb-200-distilled-600M" / "model.bin"
    return CTranslate2Translator() if model.exists() else LocalTranslator()
