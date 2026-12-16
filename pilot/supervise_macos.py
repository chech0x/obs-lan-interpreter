"""Native OBS companion: no shell, no runtime package installation, owner EOF stops."""
import argparse
import contextlib
import ipaddress
import json
import os
import platform
import re
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.request
import urllib.parse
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


def persisted_http_port(directory, default=PORT):
    try:
        data = json.loads((directory / "http-port.json").read_text(encoding="utf-8"))
        port = data["port"]
        if type(port) is int and 1 <= port <= 65535:
            return port
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return default


def save_http_port(directory, port):
    pending = directory / "http-port.json.new"
    try:
        pending.write_text(json.dumps({"port": port}), encoding="utf-8")
        pending.replace(directory / "http-port.json")
    finally:
        pending.unlink(missing_ok=True)


def write_caption_links(directory, listener, local_listener=None):
    """Only the OBS-run private directory gets the authenticated link."""
    origin, separator, query = listener.partition("/?key=")
    if not separator or not re.fullmatch(r"[0-9a-f]{32}", query):
        raise ValueError("Invalid local listener link")
    location = urllib.parse.urlsplit(origin)
    ipaddress.IPv4Address(location.hostname)
    if location.scheme != "http" or location.username or location.password or not location.port or location.path:
        raise ValueError("Invalid local listener origin")
    origins = {"origin": origin, "query": "key=" + query}
    if local_listener is not None:
        local_origin, sep, local_key = local_listener.partition("/?key=")
        local = urllib.parse.urlsplit(local_origin)
        if (not sep or local_key != query or local.scheme != "http" or
            local.port != location.port or local.path or local.username or local.password or
            re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.local:[0-9]+",
                         local.netloc) is None):
            raise ValueError("Invalid mDNS listener origin")
        origins["mdns_origin"] = local_origin
    temporary = directory / "settings.json.captions.new"
    fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as target:
        json.dump(origins, target)
    temporary.replace(directory / "settings.json.captions")

def keyless_radio(directory):
    # Match Rust read_access: absent/invalid settings require a key.
    try:
        with (directory / "settings.json").open("rb") as stream:
            data = stream.read(8193)
        settings = json.loads(data) if len(data) <= 8192 else None
    except (OSError, ValueError):
        return False
    return isinstance(settings, dict) and settings.get("fixed_lan_access", "radio-overlays") == "radio-overlays"


def configuration(private, key, argos):
    env = dict(os.environ)
    for name in ("PYTHONHOME", "PYTHONPATH", "OBS_LAN_MAC_ARGOS", "OBS_LAN_MAC_ARGOS_READY"):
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


def status(directory, state, name="radio"):
    temporary = directory / (name + ".new")
    temporary.write_text(json.dumps({"state": state}), encoding="utf-8")
    temporary.replace(directory / (name + ".json"))


@dataclass(frozen=True)
class ProbePolicy:
    startup: int = 100
    interval: float = .6
    misses: int = 3
    stable: int = 16
    backoff: tuple = (.5, 1., 2., 4.)


def run(directory, host, ip, key, argos, pilot, python, worker, models, voice,
        owner_gone, launch, check, stop, write_qr, show_qr, delay, *, policy=ProbePolicy(), argos_dynamic=False, pcm_wav=False, external_links=None, pcm_port=None, announce=True, panel_links=True, register_service=None, state_dir=None):
    default = external_links.port if external_links else PORT
    port = persisted_http_port(state_dir, default) if state_dir is not None else default
    if external_links:
        links = Links(port, re.sub(r":\d+(/\?key=)", f":{port}\\1", external_links.local),
                      re.sub(r":\d+(/\?key=)", f":{port}\\1", external_links.ip))
    else:
        links = urls(ip, host, port, key)
    env = configuration(directory, key, argos)
    if pcm_port is not None:
        env["OBS_LAN_PILOT_PCM_PORT"] = str(pcm_port)
    if pcm_wav:
        env["OBS_LAN_MAC_PCM_WAV"] = "1"
    if argos_dynamic and argos is not None:
        env["OBS_LAN_MAC_ARGOS_READY"] = str(directory / "argos-ready")
    args = [pilot, f"{ip}:{links.port}", python, worker,
            "--models", models, "--voice", voice]
    radio = unregister = None
    session_established = False
    ready = directory / "ready"
    attempts = 0
    failed = stable = 0

    def retire():
        nonlocal radio
        # The media heartbeat is not a transport probe. Clear it before and
        # after waiting for the exact child, in case its last write raced us.
        ready.unlink(missing_ok=True)
        if radio is not None:
            stop(radio)
            radio = None
        ready.unlink(missing_ok=True)
        # /model and the filter share this file, not a process lifetime.
        # Clear the old generation's state once its last writer has stopped.
        for stale in ("model.json", "worker-status.json", "worker-status.new"):
            for attempt in range(6):
                try:
                    (directory / stale).unlink(missing_ok=True)
                    break
                except PermissionError as error:
                    if getattr(error, "winerror", None) not in (5, 32, 33) or attempt == 5:
                        raise
                    delay(.025)

    try:
        if owner_gone():
            return
        status(directory, "starting")
        while not owner_gone():
            token = secrets.token_hex(16)
            radio = launch(args, {**env, "OBS_LAN_PILOT_HEALTH": token}, "pilot.log")
            responsive = False
            # This waits for the authenticated transport, not model load/READY.
            for _ in range(policy.startup):
                if owner_gone() or radio.poll() is not None:
                    break
                if check(links.ip, token) and radio.poll() is None:
                    responsive = True
                    break
                delay(.25)
            if owner_gone():
                break
            if responsive:
                if not session_established:
                    if state_dir is not None:
                        save_http_port(state_dir, links.port)
                    if announce:
                        if register_service is None:
                            bonjour = launch([DNS, "-R", "OBS LAN Interpreter", "_http._tcp", "local",
                                              str(links.port), "path=/"], {}, "bonjour.log")
                            unregister = lambda: stop(bonjour)
                        else:
                            unregister = register_service()
                    listener = links.local if announce else links.ip
                    write_qr(listener, directory / "qr.png")
                    if panel_links:
                        for name, url in (("listen-url", listener), ("listen-ip", links.ip)):
                            pending = directory / (name + ".pending")
                            fd = os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                            with os.fdopen(fd, "w", encoding="ascii") as stream:
                                stream.write(url + "\n")
                            pending.replace(directory / name)
                        write_qr(listener.partition("?")[0], directory / "qr-public.png")
                    with contextlib.suppress(OSError, ValueError):
                        write_caption_links(directory, links.ip, links.local if unregister is not None else None)
                    session_established = True
                status(directory, "ready")
                failed = stable = 0
                while not owner_gone():
                    request = directory / "show-qr"
                    if request.is_file():
                        request.unlink(missing_ok=True)
                        show_qr(directory / ("qr-public.png" if panel_links and keyless_radio(directory) else "qr.png"))
                    delay(policy.interval)
                    if owner_gone() or radio.poll() is not None:
                        break
                    if check(links.ip, token):
                        failed = 0
                        stable = min(stable + 1, policy.stable)
                        if stable >= policy.stable:
                            attempts = 0
                    else:
                        stable = 0
                        failed += 1
                        if failed >= policy.misses:
                            break
            if owner_gone() or not session_established:
                break
            retire()
            if attempts >= len(policy.backoff):
                break
            status(directory, "recovering")
            delay(policy.backoff[attempts])  # Event.wait wakes on owner EOF.
            attempts += 1
    except (OSError, ValueError):
        pass
    finally:
        try:
            if unregister is not None:
                unregister()
        finally:
            try:
                retire()
            finally:
                names = ("qr.png", "settings.json.captions", "settings.json.captions.new")
                if panel_links:
                    names += ("qr-public.png", "listen-url", "listen-url.pending", "listen-ip", "listen-ip.pending")
                for name in names:
                    (directory / name).unlink(missing_ok=True)
                status(directory, "stopped" if owner_gone() else "unavailable")


def local_transport_check(url, token):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    base, query = url.split("/?", 1)
    health_url = f"{base}/_interpreter/health?{query}"
    try:
        with opener.open(health_url, timeout=.4) as response:
            return response.read(33) == token.encode("ascii")
    except OSError:
        return False


def live(args):
    import fcntl
    from native_argos import import_engine, maintain, read_stage_progress, supported, verified
    from argos_overlay import cached, publish
    from native_voice import provision_voice
    import qrcode
    root = args.runtime.resolve()
    work = args.run.resolve()
    state = work.parent
    models = state / "models"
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
        voice_cache = state / "voice-ljspeech"
        voice = provision_voice(
            work, voice_cache, stop.is_set,
            lambda stage: launch([sys.executable, "-E", "-s", "-B",
                                  Path(__file__).with_name("native_voice.py"),
                                  voice_cache, "--stage", stage], {}, "voice.log"),
            stop_child, stop.wait, status)
        if voice is None or stop.is_set():
            return
        models.mkdir(exist_ok=True, mode=0o700)
        wheels = root / "bootstrap" / f"{platform.machine()}-argos-extra.lock"
        overlay = state / "argos-overlay" if wheels.is_file() else None
        argos = state / "argos-v1" / "argos-es-en-1.9" if overlay is not None or supported() else None
        monitor = None
        if argos is not None:
            def argos_status(directory, value):
                status(directory, value, "argos")
                if value != "downloading":
                    (directory / "argos-progress.json").unlink(missing_ok=True)
            def argos_progress(value):
                pending = work / "argos-progress.new"
                pending.write_text(json.dumps(value), encoding="utf-8")
                pending.replace(work / "argos-progress.json")
            def check_prepared(model):
                if not verified(model):
                    return False
                if overlay is not None:
                    site = cached(overlay, wheels)
                    if site is None or stop.is_set():
                        return False
                    publish(work, site)  # Cold path smoked imports before its atomic cache commit.
                return True
            def launch_optional(stage):
                argv = [sys.executable, "-E", "-s", "-B",
                        Path(__file__).with_name("native_argos.py"), argos, stage]
                if overlay is not None:
                    argv += ["--overlay", overlay, "--wheel-lock", wheels]
                return launch(argv, {}, "argos.log")
            def prepare_optional():
                if overlay is None:
                    try:
                        import_engine()
                    except (ImportError, OSError):
                        argos_status(work, "unsupported")
                        return
                try:
                    maintain(work, argos, stop.is_set, launch_optional, stop_child, stop.wait,
                             argos_status, validate=check_prepared, read_progress=read_stage_progress,
                             publish_progress=argos_progress)
                except (OSError, ValueError):
                    argos_status(work, "failed")
            monitor = threading.Thread(target=prepare_optional, daemon=True, name="optional-argos")
            monitor.start()
        def open_image(path):
            subprocess.run(["/usr/bin/open", str(path)], timeout=3, check=False,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            run(work, host, ip, key, argos, root / "pilot", Path(sys.executable),
                Path(__file__).with_name("worker_macos.py"), models,
                voice, stop.is_set, launch, local_transport_check,
                stop_child, lambda url, path: qrcode.make(url).save(path), open_image, stop.wait,
                argos_dynamic=True, pcm_wav=True, state_dir=state)
        finally:
            stop.set()
            if monitor is not None:
                monitor.join(timeout=4.5)
            (work / "argos-ready").unlink(missing_ok=True)
            (work / "argos-overlay").unlink(missing_ok=True)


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
