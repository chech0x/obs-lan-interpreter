"""Local Spanish-to-English text translation using Argos BPE weights."""
import json
import sys
from pathlib import Path
from ctranslate2 import Translator
from sacremoses import MosesDetokenizer, MosesPunctNormalizer, MosesTokenizer
from subword_nmt.apply_bpe import BPE

def main():
    assets = Path(sys.argv[1])
    metadata = json.loads((assets / "metadata.json").read_text(encoding="utf-8"))
    if (metadata.get("from_code"), metadata.get("to_code")) != ("es", "en"):
        raise ValueError("Argos model must translate Spanish to English")
    tokenizer = MosesTokenizer(lang="es")
    normalizer = MosesPunctNormalizer(lang="es")
    detokenizer = MosesDetokenizer(lang="en")
    with (assets / "bpe.model").open(encoding="utf-8") as source:
        bpe = BPE(source)
    translator = Translator(str(assets / "model"), device="cpu", compute_type="int8",
                            inter_threads=1, intra_threads=4)
    prefix = metadata.get("target_prefix", "")
    print("READY", flush=True)
    for line in sys.stdin:
        try:
            text = json.loads(line)
            if not isinstance(text, str) or len(text) > 2000:
                raise ValueError("invalid Argos input")
            tokens = bpe.segment_tokens(tokenizer.tokenize(normalizer.normalize(text)))
            pieces = translator.translate_batch([tokens], target_prefix=[[prefix]] if prefix else None,
                beam_size=2, replace_unknowns=True, max_decoding_length=160)[0].hypotheses[0]
            if prefix and pieces and pieces[0] == prefix:
                pieces = pieces[1:]
            result = detokenizer.detokenize(" ".join(pieces).replace("@@ ", "").split())
            print(json.dumps({"translation":result}, ensure_ascii=True), flush=True)
        except Exception as exc:
            print(json.dumps({"error":type(exc).__name__}), flush=True)

if __name__ == "__main__":
    main()
