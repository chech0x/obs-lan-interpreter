"""Package layout fixtures; no installer or external assets."""
from pathlib import Path
import plistlib
import tempfile
import unittest

from verify_native_pkg import COMPONENT, IDENTIFIER, PLUGIN, verify


class PackageLayout(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.expanded = Path(scratch.name)
        self.package = self.expanded / COMPONENT
        self.payload = self.package / "Payload"
        self.plugin = self.payload / PLUGIN
        self.runtime = self.plugin / "Contents/Resources/native-runtime"
        self.runtime.mkdir(parents=True)
        from feature_resources import stage
        stage("macos-arm64", self.runtime)
        (self.expanded / "Distribution").write_text(
            f'<installer-gui-script><options hostArchitectures="arm64"/>'
            '<domains enable_currentUserHome="true" enable_localSystem="false" enable_anywhere="false"/>'
            f'<pkg-ref id="{IDENTIFIER}">{COMPONENT}</pkg-ref></installer-gui-script>')
        (self.package / "PackageInfo").write_text(
            f'<pkg-info install-location="/" identifier="{IDENTIFIER}" version="0.0.1"/>')
        (self.plugin / "Contents/Info.plist").write_bytes(plistlib.dumps(dict(
            CFBundleIdentifier=IDENTIFIER, CFBundleExecutable="obs-lan-interpreter",
            CFBundleShortVersionString="0.0.1", CFBundleVersion="0.0.1", CFBundlePackageType="BNDL")))
        for name in ("python/bin/python3.12", "pilot", "scripts/silero_gate.py", "scripts/transcript_recording.py", "scripts/native_voice.py",
                     "scripts/supervise_macos.py", "scripts/worker_macos.py", "scripts/native_argos.py", "scripts/argos_overlay.py"):
            path = self.runtime / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()

    def test_missing_worker_dependency_rejected(self):
        (self.runtime / "scripts/silero_gate.py").unlink()
        with self.assertRaisesRegex(AssertionError, "scripts/silero_gate.py"):
            verify(self.expanded, "0.0.1")

    def make_thin(self):
        (self.runtime / "python/bin/python3.12").unlink()
        (self.runtime / "python/bin").rmdir()
        (self.runtime / "python").rmdir()
        (self.runtime / "bootstrap").mkdir()
        for name in ("bootstrap-owner", "bootstrap/runtime-bootstrap.sh",
                     "bootstrap/bootstrap_lib.sh", "bootstrap/arm64-wav-runtime.lock"):
            (self.runtime / name).touch()

    def test_thin_home_payload_excludes_python_and_wheels(self):
        self.make_thin()
        self.assertEqual(verify(self.expanded, "0.0.1", thin=True), self.plugin.resolve())
        (self.runtime / "unapproved.whl").touch()
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1", thin=True)
        (self.runtime / "unapproved.whl").unlink()
        (self.runtime / "python").mkdir()
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1", thin=True)

    def test_amd64_thin_requires_its_own_architecture_and_lock(self):
        self.make_thin()
        dist = self.expanded / "Distribution"
        dist.write_text(dist.read_text().replace('hostArchitectures="arm64"', 'hostArchitectures="x86_64"'))
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1", thin=True)
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1", thin=True, arch="x86_64")
        (self.runtime / "bootstrap/arm64-wav-runtime.lock").unlink()
        (self.runtime / "bootstrap/x86_64-wav-runtime.lock").touch()
        with self.assertRaisesRegex(AssertionError, "No sealed Intel wheel"):
            verify(self.expanded, "0.0.1", thin=True, arch="x86_64")
        from intel_wheel_receipt import WHEEL, digest
        from test_intel_wheel_receipt import make_wheel
        wheel_dir = self.runtime / "bootstrap/intel-wheel"
        wheel_dir.mkdir()
        make_wheel(wheel_dir / WHEEL)
        pin = wheel_dir / "wheel.sha256"
        from verify_native_pkg import INTEL_RUNTIME_FILES
        for relative in INTEL_RUNTIME_FILES - {f"bootstrap/intel-wheel/{WHEEL}", "bootstrap/intel-wheel/wheel.sha256"}:
            item = self.runtime / relative
            item.parent.mkdir(parents=True, exist_ok=True)
            item.touch()
        pin.write_bytes(f"{digest(wheel_dir / WHEEL)}  {WHEEL}\n".encode())
        self.assertEqual(verify(self.expanded, "0.0.1", thin=True, arch="x86_64"), self.plugin.resolve())
        pin.write_text("0"*64 + f"  {WHEEL}\n")
        with self.assertRaisesRegex(AssertionError, "digest mismatch"):
            verify(self.expanded, "0.0.1", thin=True, arch="x86_64")
        pin.write_bytes(f"{digest(wheel_dir / WHEEL)}  {WHEEL}\n".encode())
        (wheel_dir / "unapproved.whl").touch()
        with self.assertRaisesRegex(AssertionError, "Unexpected Intel runtime"):
            verify(self.expanded, "0.0.1", thin=True, arch="x86_64")
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1", arch="x86_64")

    def test_matches_home_relative_obs_plugin(self):
        self.assertEqual(verify(self.expanded, "0.0.1"), self.plugin.resolve())

    def test_accepts_productbuild_component_reference(self):
        dist = self.expanded / "Distribution"
        dist.write_text(dist.read_text().replace(f">{COMPONENT}<", f">\n  #{COMPONENT}\n<"))
        self.assertEqual(verify(self.expanded, "0.0.1"), self.plugin.resolve())

    def test_rejects_system_domain(self):
        dist = self.expanded / "Distribution"
        dist.write_text(dist.read_text().replace('enable_localSystem="false"', 'enable_localSystem="true"'))
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1")

    def test_rejects_weights(self):
        (self.runtime / "voice").mkdir()
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1")

    def test_rejects_sibling_install_file(self):
        (self.payload / "other").touch()
        with self.assertRaises(AssertionError):
            verify(self.expanded, "0.0.1")


if __name__ == "__main__":
    unittest.main()
