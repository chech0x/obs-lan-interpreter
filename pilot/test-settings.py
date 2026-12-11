import json
import tempfile
import unittest
from pathlib import Path
from worker import settings


class SettingsTest(unittest.TestCase):
    def test_defaults_keep_spanish_to_english(self):
        self.assertEqual(settings(None, "ENFA."), {
            "source": "es", "target": "en", "model": "small", "hint": "ENFA."
        })

    def test_explicit_settings_feed_the_worker(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({
                "source_language": "pt", "target_language": "es",
                "whisper_model": "base",
                "keywords": "  ENFA, familia,, ENFA, Señor ",
                "unrelated": "ignore me",
            }), encoding="utf-8-sig")
            self.assertEqual(settings(path, "", True), {
                "source": "pt", "target": "es", "model": "base",
                "hint": "ENFA, familia, Señor.",
            })
            with self.assertRaisesRegex(ValueError, "destination"):
                settings(path, "", False)

    def test_turbo_is_not_accepted_for_translation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text('{"whisper_model":"turbo"}', encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "model"):
                settings(path, "")


if __name__ == "__main__":
    unittest.main()
