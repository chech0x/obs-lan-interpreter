"""Optional Windows Argos registration without touching live OBS."""
from pathlib import Path
import tempfile
import unittest

from supervise_windows import argos_inputs


class ArgosInputs(unittest.TestCase):
    def test_missing_dependencies_and_missing_lock_hides_argos(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(argos_inputs(root, root, available=lambda: False))

    def test_exact_package_lock_enables_separate_overlay_candidate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bootstrap = root / "bootstrap"
            bootstrap.mkdir()
            (bootstrap / "arm64-argos-extra.lock").touch()
            self.assertIsNone(argos_inputs(root, root, available=lambda: False))
            pin = bootstrap / "windows-x64-argos-extra.lock"
            pin.touch()
            model, overlay, lock = argos_inputs(root, root, available=lambda: False)
            self.assertEqual(lock, pin)
            self.assertEqual(overlay, root/"argos-overlay")
            self.assertEqual(model, root/"argos-v1"/"argos-es-en-1.9")

    def test_staged_verified_provider_does_not_require_overlay(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            model, overlay, lock = argos_inputs(root, root, available=lambda: True)
            self.assertEqual(model.name,"argos-es-en-1.9")
            self.assertIsNone(overlay)
            self.assertIsNone(lock)


if __name__ == "__main__":
    unittest.main()
