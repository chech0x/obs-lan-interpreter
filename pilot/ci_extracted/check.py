"""Drive real libOBS and signed scratch bundle through a private two-phase test."""
import base64
import hashlib
import io
import json
import os
import re
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import time
import wave
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener


def until(description, check, *, seconds=30):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            result = check()
        except (OSError, ValueError):
            result = None
        if result:
            return result
        time.sleep(.1)
    raise TimeoutError(description)


def port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def fixture_ports(mode, state, scratch):
    """Carry the cold HTTP choice into warm without changing production state."""
    saved = scratch / "cold-http-port"
    if mode == "thin-warm":
        http = int(saved.read_text(encoding="ascii"))
        persisted = json.loads((state / "http-port.json").read_text(encoding="utf-8"))
        if persisted != {"port": http} or not listen_closed(http):
            raise ValueError("Warm fixture HTTP port changed or remains occupied")
    else:
        http = port()
        while http in (8765, 8766):
            http = port()
        if mode == "thin-cold":
            saved.write_text(str(http), encoding="ascii")
    pcm = port()
    while pcm == http or pcm in (8765, 8766):
        pcm = port()
    return http, pcm


def gone(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def listen_closed(number):
    with socket.socket() as probe:
        probe.settimeout(.2)
        return probe.connect_ex(("127.0.0.1", number)) != 0


def packet_budget(*, intel, phase, engine):
    """Keep the native-host acceptance bound explicit per test phase."""
    if intel and engine == "argos":
        return 75
    if intel and phase == 1 and engine == "whisper":
        return 45
    return 20


def validate_and_acknowledge(packet, engine, acknowledgement):
    """Test fixture release signal: a packet must pass every assertion first."""
    assert (packet["source_lang"], packet["target_lang"],
            packet["translation_engine"]) == ("es", "en", engine)
    assert any(token in packet["es"].lower() for token in ("familia", "prueba"))
    assert any(token in packet["en"].lower() for token in ("family", "test", "radio"))
    assert packet["codec"] == "pcm-wav"
    audio = base64.b64decode(packet["audio"], validate=True)
    with wave.open(io.BytesIO(audio), "rb") as output:
        assert output.getnchannels() == 1 and output.getsampwidth() == 2
        count = output.getnframes()
        assert 0 < count <= output.getframerate() * 10
        assert len(output.readframes(count)) == count * 2
    acknowledgement.touch()
    return len(audio)


def require_feeder_shutdown(owner, fixture_log, mode):
    status = owner.wait(timeout=30)
    report = fixture_log.read_text(errors="replace")
    steps = [line for line in report.splitlines() if line.startswith("OBS fixture: ")]
    detail = f"{mode}: feeder pid={owner.pid} exit={status}"
    if status < 0:
        try:
            detail += f" ({signal.Signals(-status).name})"
        except ValueError:
            pass
    if status:
        raise AssertionError(f"{detail}; last stage: {steps[-1] if steps else 'not recorded'}")
    if "OBS fixture: obs_shutdown returned" not in steps:
        raise AssertionError(f"{detail}; obs_shutdown did not return")
    return report


def exercise(exe, pkg_plugin, scratch, voice, weights, *, mode="bundled", argos=False):
    import numpy as np
    import qrcode
    import platform
    intel = platform.machine() == "x86_64"
    root = scratch / "isolated-home"
    state = root / "Library/Application Support/OBS LAN Interpreter"
    plugin = root / "Library/Application Support/obs-studio/plugins/" / pkg_plugin.name
    binary = plugin / "Contents/MacOS/obs-lan-interpreter"
    resources = plugin / "Contents/Resources"
    scripts = resources / "native-runtime/scripts"
    source = Path(__file__).resolve().parent
    if mode != "thin-warm":
        plugin.parent.mkdir(parents=True)
        subprocess.run(["/usr/bin/ditto", pkg_plugin, plugin], check=True, timeout=120)
        (scripts / "supervise_macos.py").rename(scripts / "supervise_macos_impl.py")
        shutil.copy2(source/"companion.py", scripts/"supervise_macos.py")
        shutil.copy2(source/"observe_speech.py", scripts/"observe_speech.py")
        # Only reseal the scratch copy containing the injected entrypoint.
        subprocess.run(["/usr/bin/codesign", "--force", "--sign", "-", plugin], check=True, timeout=40)
        subprocess.run(["/usr/bin/codesign", "--verify", "--strict", plugin], check=True, timeout=25)
        state.mkdir(mode=0o700)
        cache = state / "voice-ljspeech"
        if not intel:
            shutil.copytree(voice, cache)
            (state/"models").mkdir(mode=0o700)
            shutil.copy2(weights, state/"models/ggml-base.bin")
        else:
            assert mode == "thin-cold" and not cache.exists() and not (state/"models").exists()
        if mode == "thin-cold":
            assert not (state/"upstream-runtime").exists()
    previous = set(state.glob("native.*"))
    controls = scratch / ("controls-" + mode)
    controls.mkdir(mode=0o700)
    if mode == "thin-warm":
        (controls / "enable-late").touch()
    pcm_path = controls / "audio.f32"
    with wave.open(str(source.parent / "fixtures/synthetic-es.wav"), "rb") as fixture:
        assert fixture.getsampwidth() == 2 and fixture.getnchannels() == 1
        rate = fixture.getframerate()
        source_pcm = np.frombuffer(fixture.readframes(fixture.getnframes()), dtype="<i2")
    # Linear resampling is only for this synthetic OBS input, not production audio.
    frames = np.interp(np.arange(round(len(source_pcm) * 48000 / rate)) * rate / 48000,
                       np.arange(len(source_pcm)), source_pcm) / 32768.0
    np.pad(frames, (28800, 144000)).astype("<f4").tofile(pcm_path)
    http, pcm = fixture_ports(mode, state, scratch)
    env = {k:v for k,v in os.environ.items() if not k.startswith("OBS_LAN_")}
    env.update(HOME=str(root), ONLY_CI_EXTRACTED_INTERPRETER="1", ONLY_CI_HTTP=str(http),
               OBS_LAN_PILOT_PCM_PORT=str(pcm), OBS_LAN_FIXTURE_MODEL="base",
               OBS_LAN_MAC_WHISPER_BACKEND="cpu")
    if mode != "thin-cold":
        for key in ("http_proxy", "https_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
            env[key] = "http://127.0.0.1:1"
        env["NO_PROXY"] = env["no_proxy"] = "127.0.0.1"
    opener = build_opener(ProxyHandler({}))
    fixture_log = scratch/("fixture-"+mode+".log")
    with fixture_log.open("wb") as log:
        with subprocess.Popen([exe, pcm_path, binary, resources, controls], cwd=root,
                              env=env, stdout=log, stderr=log) as owner:
            try:
                run = until("Filter did not start its owned native companion",
                            lambda: next((p.parent for p in state.glob("native.*/test-url")
                                          if p.parent not in previous), None),
                            seconds=(440 if intel else 330) if mode == "thin-cold" else 45)
                if mode.startswith("thin-"):
                    assert json.loads((run/"runtime.json").read_text())["state"] == "ready"
                    python = Path((run/"bootstrap.receipt").read_text().strip()).resolve(strict=True)
                    assert python.is_relative_to((state/"upstream-runtime").resolve(strict=True))
                    assert python.name == "python3.12"
                    manifest = python.parents[2]/"payload.sha256"
                    fingerprint = (str(python), hashlib.sha256(manifest.read_bytes()).hexdigest(),
                                   manifest.stat().st_mtime_ns)
                    report = scratch/"thin-cache.json"
                    if mode == "thin-cold":
                        report.write_text(json.dumps(fingerprint))
                    else:
                        assert json.loads(report.read_text()) == list(fingerprint), "Warm run rebuilt runtime"
                    print(mode + ": verified existing versioned cache" if mode == "thin-warm"
                          else mode + ": verified upstream runtime prepared", flush=True)
                listening = f"http://127.0.0.1:{http}"
                url = (run/"test-url").read_text(encoding="ascii")
                assert url.startswith(listening + "/?key=")
                query = "?" + url.split("/?",1)[1]

                model_phases = set()
                def ready():
                    stage = json.loads((run/"radio.json").read_text())["state"]
                    if stage != "ready" or not (run/"ready").is_file():
                        return False
                    with opener.open(listening + "/model" + query, timeout=.6) as r:
                        state = json.load(r)
                    model_phases.add(state.get("state"))
                    return state.get("state") == "ready" and state.get("active") == "base"

                def check_packet(phase, engine="whisper"):
                    with opener.open(listening + "/stream" + ("" if phase == 1 else query), timeout=7) as stream:
                        assert stream.headers.get_content_type() == "text/event-stream"
                        # On hosted Intel, Phase 1 previously took >15s, and
                        # one observed 20s timeout still had a healthy owner and model.
                        # Extend only that specific path; a real decoded WAV is required.
                        slow_intel_argos = intel and engine == "argos"
                        if slow_intel_argos:
                            (controls/"intel-argos-budget").touch()
                        budget = packet_budget(intel=intel,phase=phase,engine=engine)
                        print(f"{mode}: feeding phase={phase} engine={engine} budget={budget}s",
                              flush=True)
                        started = time.monotonic()
                        (controls/f"feed-{phase}").touch()
                        deadline = started + budget
                        keepalives = 0
                        def live_records(kind):
                            records={}
                            for p in run.glob(f"{kind}-[12]"):
                                try:
                                    records[p.name]=not gone(int(p.read_text()))
                                except (OSError,ValueError):
                                    records[p.name]="unavailable"
                            return records
                        for line in stream:
                            if time.monotonic() > deadline:
                                raise TimeoutError(
                                    f"No translated packet in {budget}s: phase={phase} "
                                    f"expected={engine} elapsed={time.monotonic()-started:.2f}s "
                                    f"feeder_done={(controls/f'fed-{phase}').exists()} "
                                    f"owner_exit={owner.poll()} sse_comments={keepalives} "
                                    f"radio_alive={live_records('radio')} worker_alive={live_records('worker')}")
                            if line.startswith(b":"):
                                keepalives += 1
                            if not line.startswith(b"data: "):
                                continue
                            packet = json.loads(line[6:])
                            size = validate_and_acknowledge(packet, engine, controls/f"packet-{phase}")
                            print(f"Phase {phase}: authenticated and decoded {engine} English PCM WAV "
                                  f"({size} bytes, {time.monotonic()-started:.2f}s after feed requested)", flush=True)
                            return
                        raise AssertionError(
                            f"SSE closed without English packet: phase={phase} expected={engine} "
                            f"feeder_done={(controls/f'fed-{phase}').exists()} owner_exit={owner.poll()}")

                until("Initial companion did not become healthy", ready,
                      seconds=150 if intel and mode == "thin-cold" else 30)
                if not intel:
                    assert "ggml_metal_library_init:" not in (run/"pilot.log").read_text(errors="replace"), (
                        "The native CPU worker initialized a Metal shader library")
                if intel:
                    assert (state/"voice-ljspeech"/"en_US-ljspeech-medium.onnx").is_file()
                    assert (state/"models"/"ggml-base.bin").is_file()
                    assert ("downloading" in model_phases) == (mode == "thin-cold"), model_phases
                    print(f"{mode}: Intel Whisper model states verified ({sorted(p for p in model_phases if p)})",
                          flush=True)
                expected = io.BytesIO()
                qrcode.make(url).save(expected, format="PNG")
                before = (run/"qr.png").read_bytes()
                assert before == expected.getvalue(), "QR does not encode the expected listening URL"
                qr_sha = hashlib.sha256(before).digest()
                public = io.BytesIO()
                qrcode.make(listening + "/").save(public, format="PNG")
                public_before = (run/"qr-public.png").read_bytes()
                assert public_before == public.getvalue(), "Keyless QR does not encode the listener URL"
                for endpoint in ("/", "/captions/original", "/captions/translated"):
                    with opener.open(listening + endpoint, timeout=1) as response:
                        assert response.status == 200
                        if endpoint == "/":
                            assert b"addEventListener('heartbeat',signal)" in response.read()
                with opener.open(listening + "/stream" + query, timeout=5) as idle:
                    assert b": connected\n" in [idle.readline() for _ in range(3)]
                    for _ in range(2):
                        assert [idle.readline() for _ in range(3)] == [b"event: heartbeat\n", b"data:{}\n", b"\n"]
                print(f"{mode}: exact macOS PKG emits initial and idle radio heartbeats", flush=True)
                unauthenticated = listening + "/model"
                try:
                    opener.open(unauthenticated, timeout=1).close()
                except HTTPError as exc:
                    assert exc.code == 403
                else:
                    raise AssertionError("Missing-key model probe was not protected")
                check_packet(1)
                until("First source did not finish", (controls/"fed-1").exists)
                (run/"suspend-owned").touch()
                until("Owned unresponsive transport was not replaced", (run/"radio-2").exists, seconds=30)
                until("Replacement transport did not restore model readiness", ready)
                assert (run/"test-url").read_text(encoding="ascii") == url
                assert hashlib.sha256((run/"qr.png").read_bytes()).digest() == qr_sha
                assert (run/"qr-public.png").read_bytes() == public_before
                if argos:
                    worker = int((run/"worker-2").read_text())
                    assert not gone(worker)
                    if mode == "thin-cold":
                        assert not (run/"argos-ready").exists()
                        (controls/"click-argos").touch()  # The real filter property callback posts request.
                    until("Optional Argos did not establish a verified model and overlay",
                          (run/"argos-ready").is_file, seconds=260 if mode == "thin-cold" else 30)
                    assert not gone(worker) and int((run/"worker-2").read_text()) == worker
                    assert ready(), "Whisper/radio did not remain active during preparation"
                    assert (run/"test-url").read_text(encoding="ascii") == url
                    assert hashlib.sha256((run/"qr.png").read_bytes()).digest() == qr_sha
                    site = Path((run/"argos-overlay").read_text()).resolve(strict=True)
                    assert site.is_relative_to((state/"argos-overlay").resolve(strict=True))
                    overlay_summary = site.parent/"payload.json"
                    fingerprint = (str(site), hashlib.sha256(overlay_summary.read_bytes()).hexdigest(),
                                   overlay_summary.stat().st_mtime_ns)
                    receipt = scratch/"thin-argos-cache.json"
                    if mode == "thin-cold":
                        receipt.write_text(json.dumps(fingerprint))
                    else:
                        assert json.loads(receipt.read_text()) == list(fingerprint), "Warm reinstalled Argos"
                    (controls/"select-argos").touch()  # Actual filter sets its settings.
                check_packet(2, engine="argos" if argos else "whisper")
                report = require_feeder_shutdown(owner, fixture_log, mode)
                assert "0 mismatched block(s)" in report and "OBS original verified:" in report
                if mode == "thin-warm":
                    assert "OBS fixture: enabled filter after 14 seconds" in report
                if argos:
                    assert "OBS settings selected Argos ES to EN" in report
                for name in ("ready", "qr.png", "qr-public.png", "listen-url", "settings.json.captions"):
                    assert not (run/name).exists(), name
                assert json.loads((run/"radio.json").read_text())["state"] == "stopped"
                if mode.startswith("thin-"):
                    assert json.loads((state/"http-port.json").read_text(encoding="utf-8")) == {"port": http}
                pids = [int((run/f"{kind}-{n}").read_text()) for kind in ("radio","worker") for n in (1,2)]
                until("Owned radio or speech process survived OBS closure", lambda: all(map(gone,pids)), seconds=10)
                until("Listener survived OBS closure", lambda: listen_closed(http) and listen_closed(pcm), seconds=5)
                assert not (run/"radio-3").exists()
                if mode == "thin-warm" and argos:
                    subprocess.run([sys.executable, "-B", str(source / "stream_check.py"),
                                    "--runtime", str(resources / "native-runtime"), "--python", str(python),
                                    "--cache", str(state), "--output", str(state / "stream-tiny-ci"),
                                    "--expect-backend", "cpu"], check=True, timeout=700)
                print("Same keyed and keyless QR/address, overlays available, model control authenticated, original PCM intact, all owned children exited.", flush=True)
            except Exception:
                for path in (fixture_log, *state.glob("native.*/native.log"),
                             *state.glob("native.*/pilot.log"), *state.glob("native.*/argos.log")):
                    if path.is_file():
                        detail = path.read_text(errors="replace")[-5000:]
                        safe = re.sub(r"key=[a-fA-F0-9]{32}", "key=[redacted]", detail)
                        print(f"--- {path.name} (tail) ---\n{safe}", file=sys.stderr)
                raise
            finally:
                if owner.poll() is None:
                    owner.terminate()
                    try:
                        owner.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        owner.kill()
                        owner.wait(timeout=5)


if __name__ == "__main__":
    paths = tuple(map(Path, sys.argv[1:6]))
    thin = sys.argv[6:] == ["1"]
    if thin:
        argos = os.environ.get("OBS_LAN_CI_NATIVE_THIN_ARGOS") == "1"
        exercise(*paths, mode="thin-cold", argos=argos)
        exercise(*paths, mode="thin-warm", argos=argos)
    else:
        exercise(*paths)
