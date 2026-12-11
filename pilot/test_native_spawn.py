"""Real process fixtures for the POSIX bootstrap, not a macOS OBS test."""
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]

@unittest.skipUnless(os.name == "posix" and shutil.which("cc"), "requires POSIX and C compiler")
class NativeSpawnTests(unittest.TestCase):
    def test_owner_death_closes_pipe_gracefully(self):
        self.assert_owner_shutdown(crash=True)

    def test_normal_unload_closes_pipe_and_waits_for_helper(self):
        self.assert_owner_shutdown(crash=False)

    def assert_owner_shutdown(self, *, crash):
        with tempfile.TemporaryDirectory(prefix="obs-native-spawn-") as tmp:
            root = Path(tmp)
            home = root / "home"
            support = home / "Library" / "Application Support"
            support.mkdir(parents=True)
            runtime = root / "runtime"
            (runtime / "python" / "bin").mkdir(parents=True)
            (runtime / "python" / "bin" / "python3.12").symlink_to(sys.executable)
            (runtime / "scripts").mkdir()
            helper = runtime / "scripts" / "supervise_macos.py"
            helper.write_text("""
import argparse, os
from pathlib import Path
p=argparse.ArgumentParser()
p.add_argument('--run', type=Path, required=True)
p.add_argument('--runtime', required=True)
args=p.parse_args()
(args.run/'radio.json').write_text('{"state":"voice-error"}')
(args.run/'argos.json').write_text('{"state":"available"}')
(args.run/'fixture-ready').touch()
assert os.read(0, 256) == b''
(args.run/'fixture-eof').touch()
""", encoding="utf-8")
            stub = root / "owner.c"
            stub.write_text("""
#include "native_macos.h"
#include <unistd.h>
#include <stdio.h>
int main(int argc, char **argv) {
    if (argc != 3 || !lan_native_start(argv[1]) || !lan_native_start(argv[1])) return 9;
    if (argv[2][0] == 49) pause();
    else {
        getchar();
        if (!lan_native_voice_error() || !lan_native_retry_voice() || lan_native_retry_voice()) return 10;
        if (!lan_native_argos_can_prepare() || !lan_native_argos_prepare() || lan_native_argos_prepare()) return 11;
        lan_native_stop();
    }
    return 0;
}
""", encoding="ascii")
            owner = root / "owner"
            subprocess.run(["cc", "-std=c11", "-D_POSIX_C_SOURCE=200809L", "-Werror",
                            "-Wall", "-Wextra", "-pthread", "-I", str(REPO / "obs"),
                            str(stub), str(REPO / "obs" / "native_macos.c"),
                            "-o", str(owner)], check=True, timeout=10)
            env = dict(os.environ, HOME=str(home))
            p = subprocess.Popen([owner, runtime, "1" if crash else "0"], env=env, stdin=subprocess.PIPE)
            sessions = support / "OBS LAN Interpreter"
            try:
                deadline = time.monotonic() + 3
                markers = []
                while time.monotonic() < deadline and not markers:
                    self.assertIsNone(p.poll())
                    markers = list(sessions.glob("native.*/fixture-ready"))
                    time.sleep(.02)
                self.assertEqual(len(markers), 1)
                run = markers[0].parent
                self.assertEqual(run.stat().st_mode & 0o077, 0)
            finally:
                if crash: p.kill()  # exact short-lived fixture only; never OBS.
                p.stdin.close()
                p.wait(timeout=2)
            if not crash:
                self.assertEqual(p.returncode, 0)
                self.assertTrue((run / "retry-voice").is_file())
                self.assertTrue((run / "prepare-argos").is_file())
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline and not (run / "fixture-eof").exists():
                time.sleep(.02)
            self.assertTrue((run / "fixture-eof").exists())

if __name__ == "__main__":
    unittest.main(verbosity=2)
