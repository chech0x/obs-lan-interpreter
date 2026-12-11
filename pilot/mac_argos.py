"""Argos es-en 1.9 with local CTranslate2, without Stanza, Torch or downloads."""
import json
import re
from pathlib import Path


class ArgosTextTranslator:
    def __init__(self, folder):
        from ctranslate2 import Translator
        from sacremoses import MosesDetokenizer, MosesPunctNormalizer, MosesTokenizer
        from subword_nmt.apply_bpe import BPE
        assets = Path(folder)
        metadata = json.loads((assets / "metadata.json").read_text(encoding="utf-8"))
        if (metadata.get("from_code"), metadata.get("to_code")) != ("es", "en"):
            raise ValueError("Argos model must translate Spanish to English")
        self.tokenizer = MosesTokenizer(lang="es")
        self.normalizer = MosesPunctNormalizer(lang="es")
        self.detokenizer = MosesDetokenizer(lang="en")
        with (assets / "bpe.model").open(encoding="utf-8") as source:
            self.bpe = BPE(source)
        self.translator = Translator(str(assets / "model"), device="cpu", compute_type="int8",
                                     inter_threads=1, intra_threads=4)
        self.prefix = metadata.get("target_prefix", "")

    def __call__(self, text):
        if not isinstance(text, str) or not 0 < len(text) <= 2000:
            raise ValueError("Invalid Argos source text")
        sentences = re.split(r"(?<=[.!?\u2026])\s+(?=[A-Z\u00c1\u00c9\u00cd\u00d3\u00da\u00dc\u00d1\u00bf\u00a1])", text)
        return " ".join(self.translate_sentence(sentence) for sentence in sentences)

    def translate_sentence(self, text):
        tokens = self.bpe.segment_tokens(self.tokenizer.tokenize(self.normalizer.normalize(text)))
        result = self.translator.translate_batch(
            [tokens], target_prefix=[[self.prefix]] if self.prefix else None,
            beam_size=2, replace_unknowns=True, max_decoding_length=160,
        )[0].hypotheses[0]
        if self.prefix and result and result[0] == self.prefix:
            result = result[1:]
        return self.detokenizer.detokenize(" ".join(result).replace("@@ ", "").split())
