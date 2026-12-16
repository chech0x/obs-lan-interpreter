import json
import tempfile
import unittest
from pathlib import Path

from settings_contract import model_selection, settings, whisper_catalog_compatible


class SettingsContractTest(unittest.TestCase):
    models = ("base", "small")

    def test_partial_settings_use_the_same_configured_default_for_decoding_and_loading(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"keywords":"ENFA, familia, ENFA"}', encoding="utf-8-sig")
            config = settings(path, "", models=self.models, default_model="base")
            self.assertEqual(config, {
                "source": "es", "target": "en", "model": "base", "hint": "ENFA, familia."
            })
            self.assertEqual(model_selection(path, self.models, "base"), ("base", 0))

    def test_model_retry_accepts_only_nonnegative_integers(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            for retry, expected in [(0, 0), (3, 3), (-1, 0), (True, 0), ("8", 0)]:
                with self.subTest(retry=retry):
                    path.write_text(json.dumps({
                        "whisper_model": "small", "model_retry": retry
                    }), encoding="utf-8")
                    self.assertEqual(model_selection(path, self.models, "base"), ("small", expected))

    def test_invalid_model_does_not_override_the_loader(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"whisper_model":"turbo"}', encoding="utf-8")
            self.assertEqual(model_selection(path, self.models, "base"), ("base", 0))
            with self.assertRaisesRegex(ValueError, "model"):
                settings(path, "", models=self.models, default_model="base")

    def test_argos_needs_explicit_es_to_en_on_every_backend(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"source_language":"es","translation_engine":"argos"}', encoding="utf-8")
            self.assertEqual(settings(path, "", models=self.models, default_model="base")["translation_engine"], "argos")
            path.write_text('{"source_language":"auto","translation_engine":"argos"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "explicit Spanish to English"):
                settings(path, "", models=self.models, default_model="base")

    def test_whisper_catalog_guards_the_effective_route(self):
        for model, source, target, engine, permitted in [
            ("large-v3-turbo", "es", "en", "argos", True),
            ("large-v3-turbo", "es", "en", "whisper", False),
            ("large-v3-turbo", "auto", "en", "whisper", False),
            ("large-v3-turbo", "en", "en", "whisper", True),
            ("small.en", "en", "en", "whisper", True),
            ("small.en", "es", "en", "argos", False),
            ("small.en", "auto", "en", "whisper", False),
            ("large-v3", "es", "en", "whisper", True),
        ]:
            with self.subTest(model=model, source=source, engine=engine):
                self.assertEqual(whisper_catalog_compatible(model, source, target, engine), permitted)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            path.write_text('{"whisper_model":"large-v3-turbo","translation_engine":"argos"}', encoding="utf-8")
            for available in (False, True):
                cfg = settings(path, "", models=("base", "large-v3-turbo"),
                               default_model="base", allow_argos=available)
                route = cfg.get("translation_engine", "whisper")
                self.assertEqual(whisper_catalog_compatible(cfg["model"], cfg["source"], cfg["target"], route), available)

    def test_missing_or_unusable_config_falls_back_without_losing_explicit_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            for content in (None, "{", "[]"):
                with self.subTest(content=content):
                    if content is not None:
                        path.write_text(content, encoding="utf-8")
                    self.assertEqual(model_selection(path, self.models, "base"), ("base", 0))
                    self.assertEqual(settings(path, "ENFA", models=self.models, default_model="base")["hint"], "ENFA.")


if __name__ == "__main__":
    unittest.main()
