"""Native OBS companion: no shell, no runtime package installation, owner EOF stops."""
import argparse
import contextlib
import importlib.util
import ipaddress
import json
import os
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

PORT = 8765
DNS = "/usr/bin/dns-sd"


@dataclass(frozen=True)
class Links:
    port: int
    local: str = field(repr=False)
    ip: str = field(repr=False)


def urls(ip, host, port, key):
    address = ipaddress.IPv4Address(ip)
    private = any(address in ipaddress.IPv4Network(part)
                  for part in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    if not private or re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", host) is None:
        raise ValueError("A private LAN address and valid local hostname are required")
    if not 1 <= port <= 65535 or not re.fullmatch(r"[0-9a-f]{32}", key):
        raise ValueError("Invalid radio port or key")
    return Links(port, f"http://{host}.local:{port}/?key={key}", f"http://{ip}:{port}/?key={key}")


def configuration(private, key, argos):
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHONPATH", "OBS_LAN_MAC_ARGOS"):
        env.pop(name, None)
    env.update(
        OBS_LAN_PILOT="1",
        OBS_LAN_PILOT_SETTINGS=str(private / "settings.json"),
        OBS_LAN_PILOT_READY=str(private / "ready"),
        OBS_LAN_PILOT_MODEL_STATE=str(private / "model.json"),
        OBS_LAN_PILOT_KEY=key,
        OBS_LAN_PILOT_PCM_PORT="8766",
        PYTHONDONTWRITEBYTECODE="1",
    )
    if argos:
        env["OBS_LAN_MAC_ARGOS"] = str(argos)
    return env


def status(directory, state):
    temporary = directory / "radio.new"
    temporary.write_text(json.dumps({"state": state}), encoding="utf-8")
    temporary.replace(directory / "radio.json")


def run(directory, host, ip, key, argos, pilot, python, worker, models, voice,
        owner_gone, launch, check, stop, write_qr, show_qr, delay):
    links = urls(ip, host, PORT, key)
    env = configuration(directory, key, argos)
    radio = bonjour = None
    try:
        if owner_gone():
            return
        status(directory, "starting")
        radio = launch([pilot, f"{ip}:{links.port}", python, worker,
                        "--models", models, "--voice", voice], env, "pilot.log")
        # A bounded startup wait is not a session expiry.
        for _ in range(100):
            if owner_gone():
                status(directory, "stopped")
                return
            if radio.poll() is not None:
                break
            if check(links.ip) and radio.poll() is None:
                break
            delay(.25)
        else:
            status(directory, "unavailable")
            return
        if radio.poll() is not None:
            status(directory, "unavailable")
            return
        if owner_gone():
            status(directory, "stopped")
            return
        # The advertised service and its TXT record deliberately omit the access key.
        bonjour = launch([DNS, "-R", "OBS LAN Interpreter", "_http._tcp", "local",
                         str(links.port), "path=/"], {}, "bonjour.log")
        # IP QR does not depend on .local resolution; Bonjour still enables discovery.
        write_qr(links.ip, directory / "qr.png")
        status(directory, "ready")
        while not owner_gone() and radio.poll() is None:
            request = directory / "show-qr"
            if request.is_file():
                request.unlink(missing_ok=True)
                show_qr(directory / "qr.png")
            delay(.25)
        status(directory, "stopped" if owner_gone() else "unavailable")
    except (OSError, ValueError):
        status(directory, "unavailable")
        return
    finally:
        try:
            if bonjour is not None:
                stop(bonjour)
        finally:
            if radio is not None:
                stop(radio)
            (directory / "qr.png").unlink(missing_ok=True)
            (directory / "ready").unlink(missing_ok=True)


def live(args):
    import fcntl
    from argos_assets import ready
    from native_voice import checked_voice
    import qrcode
    root = args.runtime.resolve()
    work = args.run.resolve()
    state = work.parent
    models = state / "models"
    models.mkdir(exist_ok=True, mode=0o700)
    voice = checked_voice(root / "voice") or checked_voice(models)
    if voice is None:
        status(work, "missing-voice")
        return
    argos = next((p for p in (models / "argos-es-en-1.9", root / "argos")
                  if ready(p)), None)
    if argos and all(importlib.util.find_spec(n)
                     for n in ("ctranslate2", "sacremoses", "subword_nmt")):
        (work / "argos-ready").touch()
    else:
        argos = None
    # Never let a second launch evict the live session.
    with (state / "native-radio.lock").open("a", encoding="ascii") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            status(work, "occupied")
            return
        stop = threading.Event()
        def owner_monitor():
            with contextlib.suppress(OSError):
                while os.read(0, 256):
                    pass
            stop.set()
        threading.Thread(target=owner_monitor, daemon=True).start()
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, lambda *_: stop.set())
        def capture(command):
            return subprocess.check_output(command, text=True, timeout=3).strip()
        ip = args.ip
        if not ip:
            try:
                route = capture(["/sbin/route", "-n", "get", "default"])
                iface = re.search(r"^\s*interface:\s*([A-Za-z0-9]+)\s*$", route, re.MULTILINE)
                if not iface:
                    raise ValueError("no default interface")
                ip = capture(["/usr/sbin/ipconfig", "getifaddr", iface.group(1)])
            except (OSError, ValueError, subprocess.SubprocessError):
                status(work, "no-network")
                return
        try:
            host = capture(["/usr/sbin/scutil", "--get", "LocalHostName"])
            key = secrets.token_hex(16)
            urls(ip, host, PORT, key)
        except (OSError, ValueError, subprocess.SubprocessError):
            status(work, "no-network")
            return
        def launch(command, env, logname):
            with (work / logname).open("ab") as log:
                return subprocess.Popen(command, env=env or None, stdin=subprocess.DEVNULL,
                                        stdout=log, stderr=log, start_new_session=True)
        def stop_child(child):
            # Each spawn is a private session; its attached worker closes as well.
            # A dead/reaped child is never signaled by bare port owner or process name.
            if child.poll() is None:
                with contextlib.suppress(ProcessLookupError):
                    os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=2)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        def verify(url):
            try:
                with opener.open(url, timeout=.4) as response:
                    return b"new EventSource" in response.read(65536)
            except OSError:
                return False
        def open_image(path):
            subprocess.run(["/usr/bin/open", str(path)], timeout=3, check=False,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        run(work, host, ip, key, argos, root / "pilot", Path(sys.executable),
            Path(__file__).with_name("worker_macos.py"), models,
            voice, stop.is_set, launch, verify,
            stop_child, lambda url, path: qrcode.make(url).save(path), open_image, stop.wait)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--ip")
    parsed = parser.parse_args()
    try:
        live(parsed)
    except Exception:
        # Error detail stays in the local companion log, not the OBS UI.
        status(parsed.run, "unavailable")
        raise
