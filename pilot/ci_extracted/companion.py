"""CI-only replacement entrypoint copied into a scratch bundle, never shipped."""
import argparse
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time

import supervise_macos_impl as real


def write(path, value):
    pending = path.with_suffix(".new")
    pending.write_text(str(value), encoding="ascii")
    pending.replace(path)


def configure(runtime, run, http, pcm):
    assert 0 < http < 65536 and 0 < pcm < 65536 and http != pcm
    # The actual supervisor and worker stay unmodified; only their process launch
    # and OS-boundary inputs are replaced in this scratch copy.
    real.PORT = http
    real.DNS = "/usr/bin/true"
    original_configuration = real.configuration

    def loopback(ip, host, port, key):
        assert (ip, host, port) == ("127.0.0.1", "fixture", http)
        assert re.fullmatch(r"[0-9a-f]{32}", key)
        private = f"http://127.0.0.1:{http}/?key={key}"
        return real.Links(http, private, private)

    def configuration(path, key, argos):
        env = original_configuration(path, key, argos)
        env["OBS_LAN_PILOT_PCM_PORT"] = str(pcm)
        return env

    def capture(command, **kwargs):
        assert command == ["/usr/sbin/scutil", "--get", "LocalHostName"]
        return "fixture"

    generation = 0
    def spawn(command, **kwargs):
        nonlocal generation
        if Path(command[0]) != runtime / "pilot":
            return subprocess.Popen(command, **kwargs)
        assert command[1] == f"127.0.0.1:{http}"
        assert Path(command[3]).name == "worker_macos.py"
        generation += 1
        version = generation
        command = list(command)
        command[3] = Path(__file__).with_name("observe_speech.py")
        env = kwargs["env"]
        env["ONLY_CI_WORKER_PID"] = str(run / f"worker-{version}")
        child = subprocess.Popen(command, **kwargs)
        write(run / "test-url", loopback("127.0.0.1", "fixture", http, env["OBS_LAN_PILOT_KEY"]).ip)
        write(run / f"radio-{version}", child.pid)
        if version == 1:
            def suspend():
                while child.poll() is None:
                    if (run / "suspend-owned").exists():
                        try:
                            os.kill(child.pid, signal.SIGSTOP)  # exact child, never a port owner
                        except ProcessLookupError:
                            pass
                        return
                    time.sleep(.05)
            threading.Thread(target=suspend, daemon=True).start()
        return child

    real.urls = loopback
    real.configuration = configuration
    class SubprocessBoundary:
        Popen = staticmethod(spawn)
        check_output = staticmethod(capture)

        def __getattr__(self, name):
            # Keep the real library constants and exception types, including DEVNULL.
            return getattr(subprocess, name)

    real.subprocess = SubprocessBoundary()


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("--runtime", required=True, type=Path)
    p.add_argument("--run", required=True, type=Path)
    args = p.parse_args()
    assert os.environ.get("ONLY_CI_EXTRACTED_INTERPRETER") == "1"
    args.ip = "127.0.0.1"
    configure(args.runtime.resolve(), args.run.resolve(), int(os.environ["ONLY_CI_HTTP"]),
              int(os.environ["OBS_LAN_PILOT_PCM_PORT"]))
    real.live(args)
