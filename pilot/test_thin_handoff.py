"""Verify the source receipt pair offline without fabricating a Mac build claim."""
import io
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import thin_handoff as release

COMMIT = "1" * 40


class ThinSourceReceipt(unittest.TestCase):
    def test_archive_and_package_receipt_must_match(self):
        with TemporaryDirectory() as location:
            root = Path(location)
            work, resources = root / "scratch", root / "resources"
            work.mkdir()
            resources.mkdir()
            libobs, simde = root / "obs", root / "simde"
            libobs.mkdir()
            (simde / "x86").mkdir(parents=True)
            (libobs / "obs.h").write_text("/* interface */", encoding="utf8")
            (simde / "x86/sse2.h").write_text("/* interface */", encoding="utf8")
            sysroot = root / "toolchain"
            lib = sysroot / "lib/rustlib/src/rust/library/std/src/lib.rs"
            lib.parent.mkdir(parents=True)
            lib.write_text("/* fixture */", encoding="utf8")
            mem = io.BytesIO()
            with tarfile.open(fileobj=mem, mode="w") as archive:
                release.write_member(archive, "LICENSE", (release.ROOT / "LICENSE").read_bytes())
                release.write_member(archive, "Cargo.lock", (release.ROOT / "Cargo.lock").read_bytes())
            outputs = {
                ("git", "rev-parse", "HEAD"): COMMIT.encode(),
                ("rustc", "-vV"): b"release: 1.100.1\nhost: aarch64-apple-darwin\n",
                ("rustc", "--print", "sysroot"): str(sysroot).encode(),
                ("xcrun", "clang", "--version"): b"Apple clang fixture",
                ("git", "archive", "--format=tar", COMMIT): mem.getvalue(),
            }
            def fixture_vendor(args, **kwargs):
                self.assertEqual(args[:-1], ["cargo", "vendor", "--locked", "--offline", "--versioned-dirs"])
                self.assertTrue(kwargs["check"])
                crate = Path(args[-1]) / "synthetic-crate-1.0.0"
                crate.mkdir(parents=True)
                (crate / "LICENSE").write_text("fixture crate license", encoding="utf-8")

            def fixture_command(argv, *, cwd):
                self.assertEqual(cwd, release.ROOT)
                return outputs[tuple(argv)]

            with patch.object(release.subprocess, "check_output", side_effect=fixture_command), \
                 patch.object(release.subprocess, "call", return_value=0), \
                 patch.object(release.subprocess, "run", side_effect=fixture_vendor):
                source = release.build(work, resources, libobs, simde)
                with tarfile.open(source) as archive:
                    self.assertIn("rust-src/library/std/src/lib.rs", archive.getnames())
                    self.assertIn("sdk/libobs/obs.h", archive.getnames())
                    self.assertIn("sdk/simde/x86/sse2.h", archive.getnames())
                    self.assertIn("project/vendor/synthetic-crate-1.0.0/LICENSE", archive.getnames())
                    self.assertIn(b'directory="vendor"', archive.extractfile("project/.cargo/config.toml").read())
                record = json.loads((resources / "Licenses/BUILD-RECEIPT.json").read_text(encoding="utf8"))
                self.assertEqual(record["project_commit"], COMMIT)
                pkg = work / "native-private.pkg"
                pkg.write_bytes(b"test boundary only")
                release.verify_pair(work, pkg, resources)
                self.assertTrue(pkg.with_suffix(".pkg.sha256").exists())
                self.assertTrue(source.with_suffix(".gz.sha256").exists())
                source.write_bytes(b"tampered")
                with self.assertRaisesRegex(ValueError, "does not match"):
                    release.verify_pair(work, pkg, resources)

    def test_never_add_workspace_secret_paths(self):
        for path in (".env", "private/.env.local", "auth/private.pem", ".git/config", "target/foo"):
            self.assertFalse(release.tracked_is_safe(path))


if __name__ == "__main__":
    unittest.main()
