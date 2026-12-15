"""Both native package formats consume this scope and resource contract."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from feature_resources import resource_map, stage, verify_payload

class FeatureContract(unittest.TestCase):
    def test_explicit_scope_and_exclusion_reason(self):
        for invalid in ({}, {'scope':'macos'}, {'scope':'unknown'}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                resource_map("windows-x64", {"feature": {**invalid, "resources": {}}})

    def test_os_and_architecture_selection(self):
        registry = {"intel": {"scope": "macos-x86_64", "reason": "Intel wheel",
                             "resources": {"extra/a": "pilot/a"}}}
        self.assertEqual(resource_map("macos-arm64", registry), {})
        self.assertEqual(resource_map("macos-x86_64", registry), {"extra/a": "pilot/a"})

    def test_payload_gates_on_every_supported_artifact(self):
        assets = ("filters/silero-vad.onnx", "smart-turn/smart-turn-v3.2-cpu.onnx")
        for target in ("windows-x64", "macos-arm64", "macos-x86_64"):
            with self.subTest(target=target), TemporaryDirectory() as out:
                root = Path(out)
                stage(target, root)
                self.assertTrue(all((root / name).is_file() for name in assets))
                verify_payload(target, lambda name: (root / name).read_bytes())
                (root / assets[0]).write_bytes(b"corrupt")
                with self.assertRaisesRegex(ValueError, "invalid package resource"):
                    verify_payload(target, lambda name: (root / name).read_bytes())
                (root / assets[0]).unlink()
                with self.assertRaisesRegex(ValueError, "missing required package resource"):
                    verify_payload(target, lambda name: (root / name).read_bytes())
