import hashlib
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from live_release import verify_pilot
from release import ReleaseError


class LiveReleaseTest(unittest.TestCase):
    version = "0.0.1-beta.1"
    folder = "obs-lan-interpreter-v0.0.1-beta.1-macos-apple-silicon-on-demand"
    payload = (
        "obs-lan-interpreter-v0.0.1-beta.1-macos-arm64.pkg",
        "pilot", "Preparar.command", "Preparar-Argos.command", "Iniciar.command",
        "worker_macos.py", "worker.py", "transcript_recording.py", "settings_contract.py", "speech_gate.py", "mac_assets.py",
        "mac_model_state.py", "mac_translation.py", "mac_argos.py",
        "mac-requirements.txt", "mac-argos-requirements.txt",
        "argos_assets.py", "MACOS.md", "MACOS-NOTICES.md",
    )

    def build(self, root, members):
        archive = root / (self.folder + ".zip")
        with ZipFile(archive, "w") as zip_file:
            for item in members:
                zip_file.writestr(self.folder + "/" + item, b"fixture")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        checksum = root / (archive.name + ".sha256")
        checksum.write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        return archive, checksum

    def test_complete_live_pilot(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            archive, _ = self.build(root, self.payload)
            self.assertEqual(verify_pilot(root, self.version), archive)

    def test_capture_only_and_unexpected_payload_rejected(self):
        for items in (self.payload[:1], self.payload + ("unexpected.bin",),
                      self.payload + ("../bad",)):
            with self.subTest(items=items), tempfile.TemporaryDirectory() as d:
                root = Path(d)
                self.build(root, items)
                with self.assertRaises(ReleaseError):
                    verify_pilot(root, self.version)

    def test_checksum_must_match(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _, checksum = self.build(root, self.payload)
            checksum.write_text("wrong\n", encoding="ascii")
            with self.assertRaises(ReleaseError):
                verify_pilot(root, self.version)


if __name__ == "__main__":
    unittest.main()
