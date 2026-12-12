"""Private real-process watchdog integration; can run natively on either OS."""
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from unittest.mock import patch

import supervise_macos as native


def empty_loopback_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def exercise(binary, foreign=None):
    http = foreign.getsockname()[1] if foreign else empty_loopback_port()
    pcm = empty_loopback_port()
    while http == pcm:
        pcm = empty_loopback_port()
    end = threading.Event()
    radio = []
    registration = []
    reaping = []
    generated = []
    probes = []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        fake_worker = work / "worker.py"
        # Stay in model "loading" indefinitely, but close promptly when
        # the exact Rust parent's worker input pipe closes.
        fake_worker.write_text("import contextlib,sys\nwith contextlib.suppress(OSError):\n sys.stdin.buffer.read()\n")
        worker_python = Path(sys.base_prefix) / "python.exe" if sys.platform == "win32" else sys.executable
        def launch(argv, env, log):
            if log == "bonjour.log":
                registration.append(tuple(argv))
                return None  # No actual mDNS registration on test network.
            with (work/log).open("ab") as fp:
                child = subprocess.Popen([argv[0], f"127.0.0.1:{http}", *argv[2:]],
                                         env={**env, "OBS_LAN_PILOT_PCM_PORT": str(pcm)},
                                         stdin=subprocess.DEVNULL, stdout=fp, stderr=fp)
                radio.append(child)
                return child
        # A non-None owned registration handle, with no actual process.
        announce = object()
        def launch_isolated(argv, env, log):
            result = launch(argv, env, log)
            return announce if log == "bonjour.log" else result
        def stop(child):
            reaping.append(child)
            if child is not announce and child.poll() is None:
                child.terminate()
                child.wait(timeout=3)
        def write_qr(link, path):
            if path.name == "qr.png":
                generated.append(link)
            path.write_bytes(b"constant test QR")
        def check(link, token):
            if foreign:
                return False
            real = link.replace("192.168.0.10", "127.0.0.1")
            healthy = native.local_transport_check(real, token)
            if not healthy:
                return False
            generation = len(radio)
            probes.append(generation)
            if generation == 1 and probes.count(1) == 2:
                assert not (work / "ready").exists()  # The model never sent READY.
                assert not native.local_transport_check(real, "f" * 32)
                denied = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                try:
                    denied.open(f"http://127.0.0.1:{http}/_interpreter/health", timeout=1)
                except urllib.error.HTTPError as error:
                    assert error.code == 403
                else:
                    raise AssertionError("Health was exposed without session credential")
                radio[0].terminate()  # Exact owned fixture process, not OBS.
                radio[0].wait(timeout=2)
            if generation == 2:
                assert (work / "qr.png").read_bytes() == b"constant test QR"
                assert not (work / "ready").exists()
                end.set()
            return True
        timer = threading.Timer(15, end.set)
        timer.start()
        try:
            with patch.object(native, "PORT", http):
                native.run(work, "fixture", "192.168.0.10", "a"*32, None, binary, worker_python,
                           fake_worker, work, work, end.is_set, launch_isolated, check, stop,
                           write_qr, lambda _: None, end.wait,
                           policy=native.ProbePolicy(startup=12, interval=.1, backoff=(.1,.2)))
        finally:
            timer.cancel()
            for child in radio:
                if child.poll() is None:
                    child.kill()
                    child.wait(timeout=3)
        for _ in range(30 if not foreign else 0):
            try:
                (work / "pilot.log").unlink()
                break
            except PermissionError:
                threading.Event().wait(.1)
        if foreign:
            assert len(radio) == 1 and not registration and not generated
            assert b"AddrInUse" in (work / "pilot.log").read_bytes()
            assert reaping == [radio[0]]
            with socket.create_connection(("127.0.0.1", http), timeout=1):
                client, _ = foreign.accept()
                client.close()
            return
        assert len(radio) == 2 and len(registration) == 1 and len(generated) == 1
        assert reaping == [radio[0], announce, radio[1]]
        assert 2 in probes and not (work / "qr.png").exists()
        for port in (http, pcm):
            with socket.socket() as probe:
                assert probe.connect_ex(("127.0.0.1", port)) != 0
    print("Real Rust transport: healthy while loading; auth/token checked; exact child crash recovered at same endpoint; owner cancellation released HTTP and PCM.")


if __name__ == "__main__":
    pilot = Path(sys.argv[1]).resolve(strict=True)
    exercise(pilot)
    with socket.socket() as foreign:
        foreign.bind(("127.0.0.1", 0))
        foreign.listen()
        exercise(pilot, foreign)
    print("Occupied port left the foreign loopback listener alive.")
