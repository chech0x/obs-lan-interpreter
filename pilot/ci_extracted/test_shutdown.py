"""Exercise shutdown classification with real child processes."""
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest

from check import require_feeder_shutdown


class Shutdown(unittest.TestCase):
    def test_zero_exit_only_passes_after_obs_shutdown(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "fixture.log"
            log.write_text("OBS original verified: 480 frame(s), 0 mismatched block(s)\n")
            with subprocess.Popen([sys.executable, "-c", "pass"]) as process:
                with self.assertRaisesRegex(AssertionError, "shutdown did not return"):
                    require_feeder_shutdown(process, log, "thin-warm")
            with log.open("a") as fp:
                fp.write("OBS fixture: obs_shutdown returned\n")
            with subprocess.Popen([sys.executable, "-c", "pass"]) as process:
                self.assertIn("OBS original verified", require_feeder_shutdown(process, log, "thin-warm"))

    def test_nonzero_exit_never_passes_with_success_markers(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "fixture.log"
            log.write_text("OBS fixture: obs_shutdown returned\n")
            with subprocess.Popen([sys.executable, "-c", "raise SystemExit(22)"]) as process:
                with self.assertRaisesRegex(AssertionError, "thin-warm.*exit=22.*obs_shutdown returned"):
                    require_feeder_shutdown(process, log, "thin-warm")

    @unittest.skipIf(sys.platform == "win32", "POSIX signal statuses")
    def test_signal_is_identified(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "fixture.log"
            log.write_text("OBS fixture: calling obs_shutdown\n")
            script = "import os,signal; os.kill(os.getpid(), signal.SIGTERM)"
            with subprocess.Popen([sys.executable, "-c", script]) as process:
                with self.assertRaisesRegex(AssertionError, f"exit=-{signal.SIGTERM}.*SIGTERM.*calling obs_shutdown"):
                    require_feeder_shutdown(process, log, "thin-warm")


if __name__ == "__main__":
    unittest.main()
