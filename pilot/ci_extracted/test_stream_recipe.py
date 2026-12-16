"""Keep the package rehearsals wired to the real, isolated tiny stream check."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class StreamRecipe(unittest.TestCase):
    def test_both_package_rehearsals_call_the_shared_check(self):
        windows = (ROOT / 'pilot/check_windows_product_zip.py').read_text(encoding='utf8')
        mac = (ROOT / 'pilot/ci_extracted/check.py').read_text(encoding='utf8')
        self.assertIn('ci_extracted") / "stream_check.py"', windows)
        self.assertIn('source / "stream_check.py"', mac)
        self.assertIn('mode == "thin-warm" and argos', mac)
        for text in (windows, mac):
            self.assertIn('"--runtime"', text)
            self.assertIn('"--expect-backend"', text)
            self.assertIn('enable-late', text)
            self.assertIn('enabled filter after 14 seconds', text)

    def test_shared_check_selects_fixture_tiny(self):
        text = (ROOT / 'pilot/ci_extracted/stream_check.py').read_text(encoding='utf8')
        self.assertIn("'ggml-tiny.bin', FILES['ggml-tiny.bin']", text)
        self.assertIn("'--model', 'tiny'", text)
        self.assertIn("'--short'", text)
        self.assertIn("'--long'", text)


if __name__ == '__main__':
    unittest.main()
