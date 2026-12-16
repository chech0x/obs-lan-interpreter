"""CI tests for the offline Mac translation strategy (stdlib only)."""
import json
import tempfile
import sys
from types import SimpleNamespace
from unittest.mock import patch
import unittest
from pathlib import Path
from worker import settings
from mac_translation import translate
from mac_argos import ArgosTextTranslator, admissible_translation


class ArgosAdmission(unittest.TestCase):
    def test_default_precision_is_full_on_intel_macos_and_windows_x64(self):
        from mac_argos import default_compute_type
        self.assertEqual(default_compute_type("Darwin", "x86_64"), "float32")
        self.assertEqual(default_compute_type("Darwin", "arm64"), "int8")
        self.assertEqual(default_compute_type("Windows", "AMD64"), "float32")
        self.assertEqual(default_compute_type("Windows", "x86_64"), "float32")
        self.assertEqual(default_compute_type("Linux", "x86_64"), "int8")

    def test_silent_failure_never_becomes_speech(self):
        original = "Buenos dias, familia. Estamos probando la radio."
        self.assertTrue(admissible_translation(original, "Good morning, family. We are testing the radio."))
        self.assertFalse(admissible_translation(original, ""))
        self.assertFalse(admissible_translation(original, "mainstream"*256))
        self.assertFalse(admissible_translation(original, "mainstream"*5))
        self.assertFalse(admissible_translation(original, "This is a test. "*5))
        self.assertFalse(admissible_translation(original, "unrelated "*35))
        self.assertTrue(admissible_translation("Santo, santo, santo", "Holy, holy, holy"))


class TranslationTests(unittest.TestCase):
    def with_backends(self, outputs):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        (folder / "metadata.json").write_text('{"from_code":"es","to_code":"en"}', encoding="utf-8")
        (folder / "bpe.model").write_text("fixture", encoding="utf-8")
        pending = iter(outputs)
        calls = []

        def decode(batch, **kwargs):
            calls.append((" ".join(batch[0]), kwargs))
            return [SimpleNamespace(hypotheses=[next(pending)])]

        with patch.dict(sys.modules, {
            "ctranslate2": SimpleNamespace(Translator=lambda *a, **kw: SimpleNamespace(translate_batch=decode)),
            "sacremoses": SimpleNamespace(
                MosesTokenizer=lambda **kw: SimpleNamespace(tokenize=str.split),
                MosesPunctNormalizer=lambda **kw: SimpleNamespace(normalize=lambda text: text),
                MosesDetokenizer=lambda **kw: SimpleNamespace(detokenize=" ".join)),
            "subword_nmt.apply_bpe": SimpleNamespace(BPE=lambda source: SimpleNamespace(segment_tokens=lambda words: words)),
        }):
            translator = ArgosTextTranslator(folder)
        return translator, calls

    def test_argos_keeps_every_sentence_in_order(self):
        translator, calls = self.with_backends([["Good", "morning,", "family."], ["This", "is", "a", "test."]])
        self.assertEqual(translator("Buenos dias, familia. Esto es una prueba."),
                         "Good morning, family. This is a test.")
        self.assertEqual([sentence for sentence, _ in calls], ["Buenos dias, familia.", "Esto es una prueba."])

    def test_invalid_argos_output_gets_one_bounded_retry_without_changing_engine(self):
        invalid = ["mainstream"] * 160
        translator, calls = self.with_backends([invalid, ["Good", "morning", "family."], invalid, invalid])
        self.assertEqual(translator("Buenos dias familia."), "Good morning family.")
        self.assertEqual([kw["beam_size"] for _, kw in calls], [2, 1])
        self.assertTrue(all(kw["max_decoding_length"] <= 32 for _, kw in calls))
        self.assertTrue(all(kw["no_repeat_ngram_size"] >= 3 for _, kw in calls))
        self.assertEqual(translator("Buenos dias familia."), "")
        self.assertEqual([kw["beam_size"] for _, kw in calls], [2, 1, 2, 1])

    def test_does_not_publish_a_partial_translation_when_one_sentence_fails(self):
        invalid = ["gibberish"] * 160
        translator, calls = self.with_backends([["Good", "morning."], invalid, invalid])
        self.assertEqual(translator("Buenos dias. Estamos probando."), "")
        self.assertEqual([sentence for sentence, _ in calls],
                         ["Buenos dias.", "Estamos probando.", "Estamos probando."])

    def test_argos_only_decodes_source_once(self):
        calls = []
        def decode(translated):
            calls.append(("whisper", translated))
            return "Buenos días, familia", 0.93
        def argos(text):
            calls.append(("argos", text))
            return "Good morning, family"
        self.assertEqual(translate("argos", "es", decode, argos, lambda *_: False),
                         ("Buenos días, familia", "Good morning, family"))
        self.assertEqual(calls, [("whisper", False), ("argos", "Buenos días, familia")])

    def test_whisper_remains_default_and_does_not_load_argos(self):
        calls = []
        def decode(translated):
            calls.append(translated)
            return ("Good morning" if translated else "Buenos días"), 0.8
        self.assertEqual(translate("whisper", "es", decode, None, lambda *_: False),
                         ("Buenos días", "Good morning"))
        self.assertEqual(calls, [False, True])

    def test_boilerplate_is_rejected_before_argos(self):
        self.assertIsNone(translate("argos", "es", lambda _: ("Subtítulos por la comunidad", 0.4),
                                    None, lambda *_: True))

    def test_missing_argos_never_silently_switches_engines(self):
        with self.assertRaisesRegex(RuntimeError, "Argos"):
            translate("argos", "es", lambda _: ("Hola", 0.9), None, lambda *_: False)

    def test_settings_accept_explicit_pair_and_reject_others(self):
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder, "settings.json")
            file.write_text(json.dumps(dict(translation_engine="argos")), encoding="utf-8")
            self.assertEqual(settings(file, "")["translation_engine"], "argos")
            file.write_text(json.dumps(dict(translation_engine="argos", source_language="auto")), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Argos"):
                settings(file, "")


if __name__ == "__main__":
    unittest.main()
