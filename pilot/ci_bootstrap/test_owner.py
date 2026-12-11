"""Run the private POSIX owner prototype without downloading dependencies."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest

ROOT = Path(__file__).resolve().parent


def until(fn, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            result = fn()
            if result:
                return result
        except (OSError, ValueError):
            pass
        time.sleep(.03)
    raise AssertionError("Prototype fixture timed out")


class Owner(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.run = self.root / "run"
        self.cache = self.root / "cache"
        self.app = self.root / "app"
        for root in (self.run, self.cache, self.app/"scripts"):
            root.mkdir(parents=True, mode=0o700)
        self.bin = self.root / "owner"
        subprocess.run(["cc", "-std=c11", "-D_XOPEN_SOURCE=700",
                        "-Wall", "-Wextra", "-Werror", ROOT/"owner.c", "-o", self.bin],
                       check=True, timeout=10)
        self.shell = self.root / "fetch.sh"
        self.python = self.cache/"python"
        self.python.write_text("#!/bin/sh\nexec /usr/bin/python3 \"$@\"\n")
        self.python.chmod(0o700)
        (self.app/"scripts/supervise_macos.py").write_text(
            "import os, sys\nfrom pathlib import Path\n"
            "p=Path(sys.argv[sys.argv.index('--run')+1])\n"
            "(p/'exec').touch()\nassert os.read(0, 100) == b''\n(p/'eof').touch()\n")

    def launch(self, recipe, *, run=None, shell=None):
        shell = self.shell if shell is None else shell
        shell.write_text(recipe)
        child = subprocess.Popen([self.bin, shell, self.cache, run or self.run, self.app],
                                 stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.addCleanup(self.finish, child)
        return child

    def finish(self, child):
        child.stdin.close()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)

    def status(self):
        return json.loads((self.run/"runtime.json").read_text())["state"]

    def test_error_explicit_retry_then_exec_same_owner_pipe(self):
        child = self.launch(f'test -f "{self.root}/retry-allowed" || exit 4\n'
                            f'printf "%s\\n" "{self.python}"\n')
        until(lambda: self.status()=="runtime-error")
        self.assertFalse((self.run/"exec").exists())
        (self.root/"retry-allowed").touch()
        (self.run/"retry-runtime").touch()
        until((self.run/"exec").exists)
        self.assertEqual(self.status(), "ready")
        self.finish(child)
        self.assertTrue((self.run/"eof").is_file())

    def test_private_cache_serializes_two_owners(self):
        first = self.launch(f'touch "{self.root}/first-entered"\n'
                            'trap "exit 0" TERM\nwhile :; do sleep 1; done\n')
        until((self.root/"first-entered").exists)
        another_run = self.root/"another"
        another_run.mkdir()
        second = self.launch(f'touch "{self.root}/second-entered"\nexit 4\n',
                             run=another_run, shell=self.root/"other.sh")
        until((another_run/"runtime.json").exists)
        time.sleep(.35)
        self.assertFalse((self.root/"second-entered").exists())
        self.finish(first)
        until((self.root/"second-entered").exists)
        self.finish(second)

    def test_owner_eof_prevents_activation(self):
        child = self.launch(f'touch "{self.run}/downloading"\n'
                            'trap "exit 2" TERM\nwhile :; do sleep 1; done\n')
        until((self.run/"downloading").exists)
        self.finish(child)
        self.assertEqual(self.status(), "stopped")
        self.assertFalse((self.run/"exec").exists())


if __name__ == "__main__":
    unittest.main()
