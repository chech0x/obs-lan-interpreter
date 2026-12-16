"""Full Windows native ZIP proof: external headless libOBS feeder, no product test hooks."""
import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import struct
import subprocess
import time
import wave
from uuid import uuid4
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener
import zipfile
from unittest.mock import patch

from windows_thin_package import verify_zip
from windows_product_watchdog import WindowsProcesses
import sys
sys.path.insert(0, str(Path(__file__).with_name("ci_extracted")))
from check import validate_and_acknowledge

PROXY = "http://127.0.0.1:1"
PORT = 8765
PCM = 8766
FIXTURE = Path(__file__).with_name("fixtures") / "synthetic-es.wav"


def wait(label, check, process, timeout):
    end = time.monotonic() + timeout
    while process.poll() is None and time.monotonic() < end:
        try:
            result = check()
            if result:
                return result
        except (OSError, ValueError):
            pass
        time.sleep(.2)
    raise TimeoutError(f"{label}: feeder exit {process.poll()}")


def state(file):
    return json.loads(file.read_text(encoding="utf-8"))["state"]


def clip(path):
    with wave.open(str(FIXTURE), "rb") as wav:
        assert wav.getnchannels() == 1 and wav.getsampwidth() == 2
        rate = wav.getframerate()
        samples = tuple(n/32768 for n, in struct.iter_unpack("<h", wav.readframes(wav.getnframes())))
    with path.open("wb") as output:
        output.write(bytes(24000*4))
        for i in range(int((len(samples)-1)*48000/rate)):
            x = i*rate/48000
            pos = int(x)
            output.write(struct.pack("<f",samples[pos]+(samples[pos+1]-samples[pos])*(x-pos)))
        output.write(bytes(96000*4))


def require_idle(ip):
    assert ip != "127.0.0.1"
    for addr, port in ((ip,PORT),("127.0.0.1",PCM)):
        with socket.socket() as probe:
            probe.settimeout(.4)
            if probe.connect_ex((addr,port)) == 0:
                raise RuntimeError(f"Refusing to displace existing listener on port {port}")


def fingerprint(state_root):
    paths = [p for pattern in ("windows-runtime/*/payload.sha256", "models/*.bin",
             "voice-ljspeech/*.onnx", "argos-overlay/*/payload.json",
             "argos-archive/*.argosmodel", "argos-v1/*/archive.sha256", "argos-v1/*/model/model.bin") for p in state_root.glob(pattern)]
    return {str(p.relative_to(state_root)):(p.stat().st_size,p.stat().st_mtime_ns) for p in paths}


def receive_packet(opener, endpoint, controls, index, engine, *, recovery_check=None, transcripts=None):
    deadline=time.monotonic()+(105 if index==2 else 60)
    reconnects=0
    sent=False
    while True:
        remaining=deadline-time.monotonic()
        if remaining<=0:
            raise TimeoutError(f"{engine} output timed out")
        try:
            with opener.open(endpoint,timeout=min(remaining,92 if index==2 else 48)) as audio:
                assert audio.headers.get_content_type()=="text/event-stream"
                if not sent:
                    (controls/f"feed-{index}").touch()
                    sent=True
                for line in audio:
                    if time.monotonic()>=deadline:
                        raise TimeoutError(f"{engine} output timed out")
                    if line.startswith(b"data: "):
                        if recovery_check is not None:
                            assert recovery_check(),"Radio changed again before returning post-recovery output"
                        packet = json.loads(line[6:])
                        audio_bytes = validate_and_acknowledge(packet, engine, controls/f"packet-{index}")
                        if transcripts is not None:
                            transcripts.extend((packet["es"], packet["en"]))
                        return audio_bytes
                raise RuntimeError(f"{engine} stream closed early")
        except ConnectionResetError as error:
            if (index!=2 or not sent or reconnects or recovery_check is None or
                    getattr(error,"winerror",None)!=10054 or not recovery_check()):
                raise
            # The fixture fed once; the new SSE subscription may receive the
            # replayed last packet. Never refeed, accept stale audio, or reset
            # the phase clock. This branch never runs before the owned crash.
            reconnects+=1
            print("cold Argos: one Windows SSE reset; same recovered radio, URL and QR rechecked",
                  flush=True)


def confirm_backend(model, expected):
    if model.get("state") != "ready" or model.get("active") != "base":
        return False
    actual = model.get("backend") or "unconfirmed"
    if actual != expected:
        raise RuntimeError(f"Whisper expected {expected}, reported {actual}")
    return True


def run(feeder, module, data, work, state_root, ip, pcm, *, offline, expected_backend, force_cpu=False):
    require_idle(ip)
    phase_name = "offline-cpu-fallback" if force_cpu else ("offline-warm" if offline else "cold")
    controls = work / phase_name
    controls.mkdir()
    (controls/"windows-product-budget").touch()
    if offline and not force_cpu:
        (controls/"enable-late").touch()
    old = set(state_root.glob("native.*"))
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(("OBS_LAN_","ONLY_CI_"))
           and k.upper() not in {"HTTP_PROXY","HTTPS_PROXY","ALL_PROXY","NO_PROXY"}}
    env.update(LOCALAPPDATA=str(state_root.parent),HOME=str(state_root.parent),
               OBS_LAN_FIXTURE_REQUIRE_KEY="1",OBS_LAN_FIXTURE_MODEL="base",
               OBS_LAN_PILOT_TRACE="1")
    if force_cpu:
        env["OBS_LAN_WHISPER_GPU"] = "cpu"
    if offline:
        env.update(HTTP_PROXY=PROXY,HTTPS_PROXY=PROXY,ALL_PROXY=PROXY,NO_PROXY="")
    opener = build_opener(ProxyHandler({}))
    log = controls / "obs.log"
    with log.open("wb") as stream:
        process = subprocess.Popen([feeder,pcm,module,data,controls],cwd=feeder.parent,env=env,
                                   stdin=subprocess.DEVNULL,stdout=stream,stderr=stream,
                                   creationflags=subprocess.CREATE_NO_WINDOW)
    session = None
    try:
        session = wait("new native run",lambda:next(iter(set(state_root.glob("native.*"))-old),None),process,30)
        def ready():
            runtime = session/"runtime.json"
            if runtime.exists() and state(runtime)=="error":
                raise RuntimeError("Pinned Windows runtime failed to bootstrap")
            status = state(session/"radio.json")
            if status in {"occupied","no-network","unavailable","voice-error"}:
                raise RuntimeError(f"Native radio failed: {status}")
            if status != "ready":
                return None
            beat = int((session/"ready").read_text(encoding="ascii"))
            if not 0 <= int(time.time()) - beat <= 3:
                return None
            url = (session/"listen-url").read_text().strip()
            host = socket.gethostname().split(".", 1)[0]
            if not re.fullmatch(re.escape(f"http://{host}.local:{PORT}/?key=")+r"[0-9a-f]{32}",url):
                raise RuntimeError("Unexpected primary listening capability")
            query = url.split("/?", 1)[1]
            fallback = (session/"listen-ip").read_text(encoding="ascii").strip()
            if fallback != f"http://{ip}:{PORT}/?{query}":
                raise RuntimeError("IP fallback differs in address, port or capability")
            origin = fallback.split("/?", 1)[0]
            # The independent fallback must work even with .local unavailable.
            resolve = socket.getaddrinfo
            def numeric_only(host, *args, **kwargs):
                if host != ip:
                    raise socket.gaierror("Name resolution disabled by fallback test")
                return resolve(host, *args, **kwargs)
            with patch.object(socket, "getaddrinfo", numeric_only):
                with opener.open(origin+"/model?"+query,timeout=1) as r:
                    model=json.load(r)
            return (url,origin,query) if confirm_backend(model, expected_backend) else None
        url,base,query = wait("bootstrapped radio/model",ready,process,550 if not offline else 120)
        print(f"{phase_name}: actual Whisper backend verified: {expected_backend}", flush=True)
        assert state(session/"runtime.json")=="ready"
        with opener.open(base+"/?"+query,timeout=2) as page:
            assert b"addEventListener('heartbeat',signal)" in page.read()
        with opener.open(base+"/stream?"+query,timeout=5) as idle:
            assert b": connected\n" in [idle.readline() for _ in range(3)]
            for _ in range(2):
                assert [idle.readline() for _ in range(3)] == [b"event: heartbeat\n", b"data:{}\n", b"\n"]
        print("Verified initial and idle heartbeats in the exact Windows ZIP.",flush=True)

        print("Verified authenticated IP fallback with hostname resolution disabled.", flush=True)
        client, = (state_root / "windows-runtime").glob("whisper-*/python/python.exe")
        subprocess.run([client, "-I", "-B", Path(__file__).with_name("check_windows_discovery.py"),
                        session, ip], check=True, timeout=35)
        before = hashlib.sha256((session/"qr.png").read_bytes()).digest()
        try:
            opener.open(base+"/stream",timeout=2).close()
        except HTTPError as exc:
            assert exc.code==403
        else:
            raise AssertionError("Test radio must require a key")
        documents = controls / "test-documents"
        documents.mkdir()
        def record(action):
            token = uuid4().hex
            temp = session / "transcript-fixture.new"
            temp.write_text(json.dumps(dict(id=token, action=action, documents=str(documents.resolve()),
                                            stamp="20261214-122543-123")), encoding="utf-8")
            deadline = time.monotonic() + 1
            while True:
                try:
                    temp.replace(session / "transcript-request.json")
                    break
                except PermissionError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.01)
            expected = "recording" if action == "start" else "idle"
            def acknowledged():
                reply = json.loads((session/"transcript-status.json").read_text(encoding="utf-8"))
                if reply["id"] != token:
                    return False
                assert reply["state"] != "error", reply.get("detail")
                return reply["state"] == expected
            wait(f"transcript {action}", acknowledged, process, 8)

        recovered_pid=None
        def same_recovered_radio():
            return (process.poll() is None and
                    monitored.read_or_retire(process,pilot)==recovered_pid and
                    ready()==(url,base,query) and
                    hashlib.sha256((session/"qr.png").read_bytes()).digest()==before)
        for index,engine in ((1,"whisper"),(2,"argos")):
            if index==2:
                if not offline:
                    wait("native feeder delivered first original PCM",(controls/"fed-1").is_file,process,20)
                    monitored=WindowsProcesses()
                    pilot=data/"native-runtime/pilot.exe"
                    old=monitored.read_or_retire(process,pilot,retire=True)
                    assert old is not None,"Did not find one owned radio process at the exact extracted ZIP path"
                    def recovered():
                        candidate=monitored.read_or_retire(process,pilot)
                        if candidate is not None and candidate!=old and ready()==(url,base,query):
                            return candidate
                    recovered_pid=wait("owned radio recovery at the same listening address",recovered,process,55)
                    assert hashlib.sha256((session/"qr.png").read_bytes()).digest()==before
                    print("cold: exact owned Windows radio replaced by watchdog; original QR and URL preserved",flush=True)
                (controls/"click-argos").touch()
                def argos_ready():
                    value=state(session/"argos.json")
                    if value=="failed":
                        raise RuntimeError("Argos failed to prepare")
                    return value=="ready" and (session/"argos-ready").is_file()
                wait("official Argos model and overlay",argos_ready,process,520 if not offline else 90)
                (controls/"select-argos").touch()
                assert ready() == (url,base,query)
                assert hashlib.sha256((session/"qr.png").read_bytes()).digest()==before
            print(f"{phase_name}: feeding exact synthetic PCM to {engine}",flush=True)
            transcripts = [] if index == 1 else None
            if transcripts is not None:
                record("start")
            n=receive_packet(opener,base+"/stream?"+query,controls,index,engine,
                             recovery_check=same_recovered_radio if recovered_pid else None,
                             transcripts=transcripts)
            if transcripts is not None:
                record("stop")
                for role, text in zip(("original","traducido"), transcripts, strict=True):
                    result = documents / f"obs-interpreter_20261214-122543-123_{role}.txt"
                    assert result.read_text(encoding="utf-8") == " ".join(text.split())+"\n"
                assert len(list(documents.iterdir())) == 2
                print(f"{phase_name}: separate UTF-8 original and translation verified in exact Windows ZIP", flush=True)
            print(f"{phase_name}: {engine}, verified English WAV {n} bytes",flush=True)
        assert process.wait(timeout=35)==0
        assert "0 mismatched block(s)" in log.read_text(errors="replace")
        if offline and not force_cpu:
            assert "OBS fixture: enabled filter after 14 seconds" in log.read_text(errors="replace")
        assert "OBS settings selected Argos ES to EN" in log.read_text(errors="replace")
        assert state(session/"radio.json")=="stopped"
        assert not any((session/n).exists() for n in ("listen-url","listen-ip","qr.png","qr-public.png","ready","argos-ready"))
        require_idle(ip)
        print(f"{phase_name}: stable QR while switching engines; original PCM intact and owned ports released",flush=True)
    except Exception:
        for name in ("runtime.json","voice.json","radio.json","model.json","argos.json","argos.log","native.log","pilot.log"):
            path=session/name if session else None
            if path and path.is_file():
                msg=path.read_text(errors="replace")[-1800:]
                print(f"{phase_name}/{name}: "+re.sub(r"(?i)key=[0-9a-f]{32}","key=[redacted]",msg),file=sys.stderr)
        if session and (session/"pilot.log").is_file():
            points = [line for line in (session/"pilot.log").read_text(errors="replace").splitlines()
                      if line.startswith("speech-trace ")]
            for point in points[-60:]:
                print(f"{phase_name}: {point}", file=sys.stderr)
        markers = {name: (controls/name).is_file() for name in ("feed-1","fed-1","packet-1","feed-2","fed-2","packet-2")}
        print(f"{phase_name}: feeder exit={process.poll()}, phase markers={markers}",file=sys.stderr)
        print(log.read_text(errors="replace")[-2500:],file=sys.stderr)
        raise
    finally:
        if process.poll() is None:
            process.terminate()
            process.wait(timeout=10)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("zip","feeder","work"):
        parser.add_argument(name,type=Path)
    parser.add_argument("--expect-whisper-backend", choices=("cpu", "cuda"), default="cpu")
    a=parser.parse_args()
    if os.name!="nt":
        raise SystemExit("Requires Windows x64")
    a.zip,a.feeder,a.work=(p.resolve() for p in (a.zip,a.feeder,a.work))
    local = ctypes.create_unicode_buffer(1024)
    # Use the same actual OS LocalAppData root as the checked production script,
    # not a caller-provided environment variable.
    if ctypes.windll.shell32.SHGetFolderPathW(None,0x001c,None,0,local) != 0:
        raise SystemExit("Unable to locate Windows LocalAppData")
    if not a.work.is_relative_to(Path(local.value).resolve()) or a.work == Path(local.value).resolve():
        raise SystemExit("Choose a new LocalAppData subdirectory for the isolated proof")
    assert not a.work.exists(), "Cold proof requires an empty new directory"
    assert a.feeder.is_file(), "Missing external headless feeder"
    verify_zip(a.zip)
    digest=hashlib.sha256(a.zip.read_bytes()).hexdigest()
    assert a.zip.with_suffix(".zip.sha256").read_text().split()==[digest,a.zip.name]
    a.work.mkdir()
    print("Normal thin ZIP SHA-256",digest,flush=True)
    extracted=a.work/"plugin"
    with zipfile.ZipFile(a.zip) as archive:
        archive.extractall(extracted)
    data=extracted/"plugins/obs-lan-interpreter/data"
    module=data.parent/"obs-lan-interpreter.dll"
    state_root=a.work/"OBS LAN Interpreter"
    assert not state_root.exists()
    pcm=a.work/"synthetic.f32"
    clip(pcm)
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as route:
        route.connect(("192.0.2.1",9))
        ip=route.getsockname()[0]
    run(a.feeder,module,data,a.work,state_root,ip,pcm,offline=False,expected_backend=a.expect_whisper_backend)
    cold=fingerprint(state_root)
    assert len(cold)>=4 and any(n.startswith("argos-overlay") for n in cold), sorted(cold)
    run(a.feeder,module,data,a.work,state_root,ip,pcm,offline=True,expected_backend=a.expect_whisper_backend)
    assert fingerprint(state_root)==cold, "Offline-warm rebuilt the verified cache"
    if a.expect_whisper_backend == "cuda":
        run(a.feeder,module,data,a.work,state_root,ip,pcm,offline=True,expected_backend="cpu",force_cpu=True)
        assert fingerprint(state_root)==cold, "CPU fallback rebuilt the verified cache"
    client, = (state_root / "windows-runtime").glob("whisper-*/python/python.exe")
    subprocess.run([sys.executable, "-B", str(Path(__file__).with_name("ci_extracted") / "stream_check.py"),
                    "--runtime", str(data / "native-runtime"), "--python", str(client),
                    "--cache", str(state_root), "--output", str(state_root / "stream-tiny-ci"),
                    "--expect-backend", a.expect_whisper_backend], check=True, timeout=700)
    print("Exact Windows package cold and offline-proxy warm passed.",flush=True)


if __name__=="__main__":
    main()
