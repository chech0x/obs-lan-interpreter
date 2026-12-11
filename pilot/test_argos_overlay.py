import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from argos_overlay import activate, cached, fetch, lock_entries, prepare, publish

LOCK = Path(__file__).parent / "ci_bootstrap/arm64-argos-extra.lock"


class Overlay(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.base = self.root / "argos-overlay"
        self.base.mkdir()
        self.stage = self.root / "scratch"
        self.stage.mkdir()
        self.launches = []
        self.fetches = []
        self.imports = []

    def retrieve(self, url, output, digest):
        self.fetches.append((url, digest))
        output.write_bytes(b"synthetic wheel")

    def install(self, wheelhouse, site):
        self.launches.append(site)
        self.assertEqual((wheelhouse/"pinned.txt").read_text().count("--hash=sha256:"), 9)
        (site/"synthetic.py").write_text("VALUE = 1\n")

    def smoke(self, site):
        self.assertEqual((site/"synthetic.py").read_text(), "VALUE = 1\n")
        self.imports.append(site)

    def prepare(self, **kwargs):
        return prepare(self.base, LOCK, self.stage,
                       retrieve=kwargs.get("retrieve", self.retrieve),
                       install_wheels=self.install,
                       verify_imports=kwargs.get("smoke", self.smoke))

    def test_cold_verified_and_warm_no_io(self):
        site = self.prepare()
        self.assertTrue(site.is_relative_to(self.base))
        self.assertEqual(len(self.fetches), 9)
        self.assertEqual(len(self.imports), 1)
        result = self.prepare(retrieve=lambda *_: self.fail("warm cache touched network"))
        self.assertEqual(result, site)
        self.assertEqual(len(self.launches), 1)

    def test_failed_import_never_publishes(self):
        def broken(_):
            raise ImportError("synthetic ABI mismatch")
        with self.assertRaises(ImportError):
            self.prepare(smoke=broken)
        self.assertEqual(list(self.base.iterdir()), [])
        self.assertIsNone(cached(self.base, LOCK))

    def test_same_size_mutation_and_invalid_manifest(self):
        site = self.prepare()
        (site/"synthetic.py").write_text("VALUE = 2\n")
        self.assertIsNone(cached(self.base, LOCK))
        invalid = self.root/"bad"
        invalid.write_text(LOCK.read_text().replace("files.pythonhosted.org", "wrong.example"))
        with self.assertRaises(ValueError):
            lock_entries(invalid)

    def test_cache_location_worker_confinement(self):
        site = self.prepare()
        work=self.root/"native.run"
        work.mkdir()
        marker=work/"argos-ready"
        original=list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), original))
        activate(marker)
        self.assertNotIn(str(site.resolve()), sys.path)
        publish(work, site)
        marker.touch()
        activate(marker)
        self.assertIn(str(site.resolve()), sys.path)
        (work/"argos-overlay").write_text(str(self.root))
        with self.assertRaises(ValueError):
            activate(marker)

    def test_corrupt_fetched_bytes_are_rejected(self):
        class Response(io.BytesIO):
            def geturl(self):
                return "https://files.pythonhosted.org/packages/fake.whl"
        with patch("argos_overlay.urlopen", return_value=Response(b"not the pinned bytes")):
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                fetch("https://files.pythonhosted.org/packages/fake.whl", self.root/"fake", "0"*64)


if __name__ == "__main__":
    unittest.main()
