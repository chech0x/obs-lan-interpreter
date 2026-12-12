"""Argos es-en 1.9 with local CTranslate2, without Stanza, Torch or downloads."""
import json
import platform
import re
from pathlib import Path


def admissible_translation(source, target):
    """Keep clearly degenerate autoregressive continuations out of the speech path."""
    if not target or len(target) > max(120, 4 * len(source) + 24):
        return False
    folded = "".join(ch for ch in target.casefold() if ch.isalnum())
    if not folded:
        return False
    # Detect repeated phrases as well as fused subword loops. Do not reject
    # shorter deliberate repetitions such as "Holy, holy, holy".
    return re.search(r"(.{4,40})\1{4,}", folded) is None


def default_compute_type(system, machine):
    # Exact native Intel oracle 48901031524 showed repetitive continuations
    # with int8, while float32/AVX2 preserved the sentence. Other OS/CPUs keep
    # their existing, verified inference path.
    return "float32" if (system, machine) == ("Darwin", "x86_64") else "int8"


class ArgosTextTranslator:
    def __init__(self, folder, *, compute_type=None, intra_threads=4):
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
        if compute_type is None:
            compute_type = default_compute_type(platform.system(), platform.machine())
        self.translator = Translator(str(assets / "model"), device="cpu", compute_type=compute_type,
                                     inter_threads=1, intra_threads=intra_threads)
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
