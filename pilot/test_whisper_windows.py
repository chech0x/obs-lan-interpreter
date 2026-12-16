"""Behavior of the real CUDA receipt and dispatch policy, without NVIDIA hardware."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import whisper_windows


class CudaArtifactTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        payload = b"test extension fixture"
        (self.root / whisper_windows.EXTENSION).write_bytes(payload)
        self.digest = hashlib.sha256(payload).hexdigest()
        (self.root / "extension.sha256").write_text(
            f"{self.digest}  {whisper_windows.EXTENSION}", encoding="ascii")
        self.manifest = {
            "schema_version": 1, "cuda_abi_major": 12,
            "sass": ["75", "86", "89"], "ptx": ["90"],
            "extension_sha256": self.digest,
        }

    def write_manifest(self):
        (self.root / "cuda-capabilities.json").write_text(
            json.dumps(self.manifest), encoding="ascii")

    def test_receipt_alone_does_not_authorize_legacy_ada_binary(self):
        with self.assertRaises((OSError, ValueError)):
            whisper_windows.verified_extension(self.root)

    def test_manifest_must_be_bound_to_verified_extension(self):
        self.manifest["extension_sha256"] = "0" * 64
        self.write_manifest()
        with self.assertRaises(ValueError):
            whisper_windows.verified_extension(self.root)

    def test_accepts_verified_multigeneration_extension_size(self):
        path = self.root / whisper_windows.EXTENSION
        with path.open("r+b") as stream:
            stream.truncate(640 * 1024 * 1024)
        with path.open("rb") as stream:
            self.digest = hashlib.file_digest(stream, "sha256").hexdigest()
        (self.root / whisper_windows.RECEIPT).write_text(
            f"{self.digest}  {whisper_windows.EXTENSION}", encoding="ascii")
        self.manifest.update(extension_sha256=self.digest, sass=["75", "80", "86", "89", "90"])
        self.write_manifest()
        artifact = whisper_windows.verified_extension(self.root)
        self.assertEqual(artifact.sass, (75, 80, 86, 89, 90))

    def test_rejects_extension_over_bounded_inventory_size(self):
        path = self.root / whisper_windows.EXTENSION
        with path.open("r+b") as stream:
            stream.truncate(768 * 1024 * 1024)
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "Invalid CUDA extension inventory"):
            whisper_windows.verified_extension(self.root)

    def test_dispatch_chooses_native_even_if_ptx_device_is_listed_first(self):
        self.write_manifest()
        artifact = whisper_windows.verified_extension(self.root)
        self.assertEqual(artifact.choose_device([(0, 120), (1, 86)]), 1)
        self.assertEqual(artifact.choose_device([(0, 120), (1, 61)]), 0)
        self.assertIsNone(artifact.choose_device([(0, 87), (1, 61)]))

    def test_ada_only_receipt_cannot_claim_other_cards(self):
        self.manifest.update(sass=["89"], ptx=[])
        self.write_manifest()
        artifact = whisper_windows.verified_extension(self.root)
        self.assertIsNone(artifact.choose_device([(0, 86), (1, 90), (2, 120)]))
        self.assertEqual(artifact.choose_device([(0, 86), (1, 89)]), 1)

    def test_architecture_specific_ptx_cannot_be_used_for_generic_forward_compat(self):
        self.manifest["ptx"] = ["90a"]
        self.write_manifest()
        with self.assertRaises(ValueError):
            whisper_windows.verified_extension(self.root)

    def test_runtime_discovery_checks_all_dlls_and_is_not_tied_to_12_6(self):
        paths = {"ProgramW6432": str(self.root), "CUDA_PATH": str(self.root / "bad")}
        toolkit = self.root / "NVIDIA GPU Computing Toolkit" / "CUDA"
        for version in ("v12.8", "v12.9", "v13.1"):
            binary_dir = toolkit / version / "bin"
            binary_dir.mkdir(parents=True)
            (binary_dir / whisper_windows.CUDA[0]).touch()
        expected = toolkit / "v12.8" / "bin"
        for dll in whisper_windows.CUDA[1:]:
            (expected / dll).touch()
        self.assertEqual(whisper_windows.find_runtime(paths, abi_major=12), expected)


if __name__ == "__main__":
    unittest.main()
