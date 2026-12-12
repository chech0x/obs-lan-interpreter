"""Windows checkout must preserve the two legally reviewed notice hashes."""
from pathlib import Path
import hashlib
import os
import subprocess
from tempfile import TemporaryDirectory
import unittest

from thin_handoff import LICENSE, NOTICE

ROOT = Path(__file__).resolve().parents[1]


class NoticeCheckout(unittest.TestCase):
    def test_legal_notice_bytes_survive_fresh_crlf_checkout(self):
        # Use Git's actual checkout conversions, not a synthetic replace or
        # weakened packaging hash. Restore from committed canonical blobs.
        notices = {"LICENSE": LICENSE, "RUST-STDLIB-COPYRIGHT.html": NOTICE}
        with TemporaryDirectory(prefix="obs-notices-crlf-") as directory:
            root = Path(directory)
            env = {**os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull}

            def git(*args, cwd=root):
                return subprocess.check_output(["git", *args], cwd=cwd, env=env)

            git("init", "-q")
            git("config", "core.autocrlf", "true")
            (root / ".gitattributes").write_bytes((ROOT / ".gitattributes").read_bytes())
            for name, expected in notices.items():
                canonical = git("show", f"HEAD:{name}", cwd=ROOT)
                self.assertEqual(hashlib.sha256(canonical).hexdigest(), expected)
                (root / name).write_bytes(canonical)
            git("add", "--", ".gitattributes", *notices)
            for name in notices:
                (root / name).unlink()
            git("checkout-index", "--force", "--", *notices)
            for name, expected in notices.items():
                with self.subTest(notice=name):
                    self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), expected)


if __name__ == "__main__":
    unittest.main()
