from mac_argos import admissible_translation
"""CI tests for the offline Mac translation strategy (stdlib only)."""
import json
import tempfile
import unittest
from pathlib import Path
from worker import settings
from mac_translation import translate
from mac_argos import ArgosTextTranslator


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
    def test_argos_keeps_every_sentence_in_order(self):
        def synthetic(sentence):
            return {"Buenos dias, familia.": "Good morning, family.", "Esto es una prueba.": "This is a test."}[sentence]
        translator = ArgosTextTranslator.__new__(ArgosTextTranslator)
        translator.translate_sentence = synthetic
        self.assertEqual(translator("Buenos dias, familia. Esto es una prueba."),
                         "Good morning, family. This is a test.")

    def test_invalid_argos_output_gets_one_bounded_retry_without_changing_engine(self):
        from types import SimpleNamespace
        calls = []
        translator = ArgosTextTranslator.__new__(ArgosTextTranslator)
        translator.prefix = ""
        translator.normalizer = SimpleNamespace(normalize=lambda text: text)
        translator.tokenizer = SimpleNamespace(tokenize=str.split)
        translator.detokenizer = SimpleNamespace(detokenize=" ".join)
        translator.bpe = SimpleNamespace(segment_tokens=lambda words: words)
        def decode(batch, **kwargs):
            calls.append(kwargs)
            output = ["mainstream"] * 160 if len(calls) == 1 else ["Good", "morning", "family."]
            return [SimpleNamespace(hypotheses=[output])]
        translator.translator = SimpleNamespace(translate_batch=decode)
        self.assertEqual(translator.translate_sentence("Buenos dias familia."), "Good morning family.")
        self.assertEqual([call["beam_size"] for call in calls], [2, 1])
        self.assertTrue(all(call["max_decoding_length"] <= 32 for call in calls))
        self.assertTrue(all(call["no_repeat_ngram_size"] >= 3 for call in calls))
        def always_invalid(batch, **kwargs):
            calls.append(kwargs)
            return [SimpleNamespace(hypotheses=[["mainstream"] * 160])]
        translator.translator.translate_batch = always_invalid
        self.assertEqual(translator.translate_sentence("Buenos dias familia."), "")
        self.assertEqual(len(calls), 4)

    def test_does_not_publish_a_partial_translation_when_one_sentence_fails(self):
        translator = ArgosTextTranslator.__new__(ArgosTextTranslator)
        translator.translate_sentence = lambda s: "Good morning." if s == "Buenos dias." else ""
        self.assertEqual(translator("Buenos dias. Estamos probando."), "")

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
