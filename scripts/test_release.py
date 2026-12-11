"""Tests for the release gate; no GitHub token, downloads or platform SDK needed."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from release import ReleaseError, build_index, release_version


class ReleaseGateTests(unittest.TestCase):
    def test_semver_and_prerelease(self):
        self.assertEqual(release_version("v1.2.3"), ("1.2.3", False))
        for suffix in ("alpha.1", "beta.2", "rc.1"):
            self.assertEqual(release_version("v1.2.3-" + suffix), ("1.2.3-" + suffix, True))
        self.assertEqual(release_version("v1.2.3-rc.1+build.9"), ("1.2.3-rc.1+build.9", True))
        self.assertEqual(release_version("v1.2.3+build.9"), ("1.2.3+build.9", False))

    def test_rejects_invalid_names(self):
        for bad in ("v01.2.3", "v1.2", "v1.2.3-rc.01", "*/main", "v1.2.3\n", "v1.2.3+"):
            with self.subTest(bad=bad), self.assertRaises(ReleaseError):
                release_version(bad)

    def test_gate_rejects_partial_duplicate_extra_and_modified_uploads(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            names = [
                "obs-lan-interpreter-v1.2.3-windows-x64.zip",
                "obs-lan-interpreter-v1.2.3-macos-x86_64.pkg",
                "obs-lan-interpreter-v1.2.3-macos-arm64.pkg",
            ]
            payload = b"synthetic test payload"
            entry = hashlib.sha256(payload).hexdigest()
            for name in names:
                (root / name).write_bytes(payload)
                (root / (name + ".sha256")).write_text(f"{entry}  {name}\n", encoding="ascii")
            self.assertEqual(build_index(root, "1.2.3"), [f"{entry}  {n}" for n in sorted(names)])
            path = root / names[-1]
            path.unlink()
            with self.assertRaises(ReleaseError):
                build_index(root, "1.2.3")
            path.write_bytes(b"bad content")
            with self.assertRaises(ReleaseError):
                build_index(root, "1.2.3")
            path.write_bytes(payload)
            (root / "unexpected.zip").write_bytes(payload)
            with self.assertRaises(ReleaseError):
                build_index(root, "1.2.3")
            (root / "unexpected.zip").unlink()
            (root / "other").mkdir()
            (root / "other" / names[0]).write_bytes(payload)
            with self.assertRaises(ReleaseError):
                build_index(root, "1.2.3")


if __name__ == "__main__":
    unittest.main()
