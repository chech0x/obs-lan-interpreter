"""Private Windows libOBS → speech/radio proof; never starts the OBS UI."""
import ctypes
from ctypes import wintypes
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import wave
from urllib.error import HTTPError
from urllib.request import ProxyHandler, build_opener

import numpy as np

sys.path.insert(0, str(Path(__file__).with_name("ci_extracted")))
from check import validate_and_acknowledge


def wait(check, limit=30):
    deadline=time.monotonic()+limit
    while time.monotonic()<deadline:
        try:
            result=check()
            if result:
                return result
        except (OSError,ValueError):
            pass
        time.sleep(.1)
    raise TimeoutError(getattr(check,"__name__","condition"))


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1",0))
        return s.getsockname()[1]


def closed(p):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1",p))!=0


def exited(pid):
    k=ctypes.WinDLL("kernel32",use_last_error=True)
    k.OpenProcess.argtypes=(wintypes.DWORD,wintypes.BOOL,wintypes.DWORD)
    k.OpenProcess.restype=wintypes.HANDLE
    k.WaitForSingleObject.argtypes=(wintypes.HANDLE,wintypes.DWORD)
    k.WaitForSingleObject.restype=wintypes.DWORD
    k.CloseHandle.argtypes=(wintypes.HANDLE,)
    h=k.OpenProcess(0x00100000,False,pid)
    if not h:
        return ctypes.get_last_error()==87
    try:
        return k.WaitForSingleObject(h,0)==0
    finally:
        k.CloseHandle(h)


def main(exe, plugin, resources, voice, weights, argos_archive=None, *, thin=False):
    assert os.name=="nt"
    with tempfile.TemporaryDirectory(prefix="obs-private-windows-", dir=os.environ["LOCALAPPDATA"] if thin else None) as t:
        root=Path(t)
        state=root/"OBS LAN Interpreter"
        state.mkdir()
        shutil.copytree(voice,state/"voice-ljspeech")
        (state/"models").mkdir()
        shutil.copy2(weights,state/"models/ggml-base.bin")
        pcm=root/"synthetic.f32"
        with wave.open(str(Path(__file__).parent/"fixtures/synthetic-es.wav"),"rb") as w:
            rate=w.getframerate()
            raw=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2")
        frames=np.interp(np.arange(round(len(raw)*48000/rate))*rate/48000,
                         np.arange(len(raw)),raw).astype("<f4")/32768
        np.concatenate((np.zeros(24000,dtype="<f4"),frames,np.zeros(96000,dtype="<f4"))).tofile(pcm)
        http,ingress=port(),port()
        while ingress==http:
            ingress=port()
        env={k:v for k,v in os.environ.items() if not k.startswith("OBS_LAN_")}
        env.update(LOCALAPPDATA=str(root),ONLY_CI_HTTP=str(http),OBS_LAN_PILOT_PCM_PORT=str(ingress),
                   OBS_LAN_FIXTURE_MODEL="base")
        if not thin and not os.environ.get("ONLY_CI_ALLOW_UPSTREAM"):
            env.update(HTTP_PROXY="http://127.0.0.1:1",HTTPS_PROXY="http://127.0.0.1:1",
                       ALL_PROXY="http://127.0.0.1:1", NO_PROXY="127.0.0.1")
        if argos_archive:
            archives=root/"argos-input"
            archives.mkdir()
            shutil.copy2(argos_archive,archives/"translate-es_en-1_9.argosmodel")
            env["ONLY_CI_ARGOS_ARCHIVE"]=str(archives)
        if thin:
            env["ONLY_CI_WINDOWS_OBSERVER"]=str(Path(__file__).with_name("ci_extracted")/"observe_speech.py")
            for proxy in ("HTTP_PROXY","HTTPS_PROXY","ALL_PROXY"):
                env.pop(proxy, None)
            assert not (resources.parent/"python").exists()
            assert not (resources/"native-runtime/python").exists()
        opener=build_opener(ProxyHandler({}))
        with (root/"obs.log").open("wb") as log:
            owner=subprocess.Popen([exe,pcm,plugin,resources,root],cwd=exe.parent,env=env,
                                   stdin=subprocess.DEVNULL,stdout=log,stderr=log)
        try:
            session=wait(lambda:next(state.glob("native.*/test-url"),None),limit=380 if thin else 45).parent
            if thin:
                runtime=json.loads((session/"runtime.json").read_text(encoding="ascii"))
                assert runtime["state"]=="ready" and runtime["completed"]==20
                assert list((state/"windows-runtime").glob("whisper-*/python/python.exe"))
            capability=wait(lambda:(session/"test-url").read_text(encoding="ascii"))
            base,token=capability.split("/?",1)
            assert base==f"http://127.0.0.1:{http}"
            def serving():
                if json.loads((session/"radio.json").read_text())["state"]!="ready":
                    return False
                with opener.open(f"{base}/model?{token}",timeout=1) as r:
                    model=json.load(r)
                return model.get("state")=="ready" and model.get("active")=="base" and (session/"ready").exists()
            wait(serving)
            before=hashlib.sha256((session/"qr.png").read_bytes()).digest()
            try:
                opener.open(base+"/stream",timeout=2).close()
            except HTTPError as exc:
                assert exc.code==403
            else:
                raise AssertionError("Radio was not protected")
            for phase in (1,2):
                engine="argos" if phase==2 and argos_archive else "whisper"
                with opener.open(f"{base}/stream?{token}",timeout=10) as stream:
                    (root/f"feed-{phase}").touch()
                    until=time.monotonic()+25
                    for line in stream:
                        if time.monotonic()>until:
                            raise TimeoutError("No translated Spanish clip returned")
                        if line.startswith(b"data: "):
                            size=validate_and_acknowledge(json.loads(line[6:]),engine,root/f"packet-{phase}")
                            print(f"Phase {phase}: authenticated {engine} English WAV {size} bytes",flush=True)
                            break
                    else:
                        raise AssertionError("Radio closed before English audio")
                if phase==1:
                    wait((root/"fed-1").exists)
                    (session/"stop-owned").touch()
                    wait((session/"suspended-owned").exists)
                    wait((session/"radio-2").exists)
                    wait(serving)
                    assert exited(int((session/"worker-1").read_text())), "Previous speech worker was orphaned"
                    assert hashlib.sha256((session/"qr.png").read_bytes()).digest()==before
                    assert (session/"test-url").read_text(encoding="ascii")==capability
                    if argos_archive:
                        worker=int((session/"worker-2").read_text())
                        assert not (session/"argos-ready").exists() and not exited(worker)
                        assert (session/"fixture-argos-provider").read_text() in ("installed","overlay")
                        available=lambda: json.loads((session/"argos.json").read_text())["state"]=="available"
                        wait(available,limit=8)
                        (root/"click-argos").touch()
                        wait((session/"argos-ready").is_file,limit=120)
                        assert json.loads((session/"argos.json").read_text())["state"]=="ready"
                        assert int((session/"worker-2").read_text())==worker and not exited(worker)
                        assert serving(), "Radio was not active after optional work"
                        assert hashlib.sha256((session/"qr.png").read_bytes()).digest()==before
                        (root/"select-argos").touch()
            assert owner.wait(timeout=20)==0
            text=(root/"obs.log").read_text(errors="replace")
            assert "0 mismatched block(s)" in text, text[-1800:]
            if argos_archive:
                assert "OBS settings selected Argos ES to EN" in text
                assert not (session/"argos-ready").exists()
                wait(lambda: exited(int((session/"argos-helper").read_text())),limit=5)
            assert not (session/"qr.png").exists() and not (session/"ready").exists()
            assert json.loads((session/"radio.json").read_text())["state"]=="stopped"
            for generation in (1,2):
                for kind in ("radio","worker"):
                    wait(lambda: exited(int((session/f"{kind}-{generation}").read_text())),limit=5)
            assert closed(http) and closed(ingress)
            print("Windows filter automatic start, unchanged QR/URL on recovery and bounded owned EOF cleanup verified.")
        except BaseException:
            for path in (root/"obs.log",*state.glob("native.*/native.log"),*state.glob("native.*/pilot.log"),*state.glob("native.*/argos.log")):
                print(path.name, path.read_text(errors="replace")[-4500:], file=sys.stderr)
            raise
        finally:
            if owner.poll() is None:
                owner.terminate()
                owner.wait(timeout=10)


if __name__=="__main__":
    args=sys.argv[1:]
    thin=(args[:1]==["--thin"])
    main(*map(lambda s:Path(s).resolve(strict=True),args[1:] if thin else args),thin=thin)
