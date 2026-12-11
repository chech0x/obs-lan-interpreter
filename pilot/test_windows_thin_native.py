"""Real Windows cold/warm worker smoke; lab cache and synthetic fixture only."""
import argparse
import audioop
import base64
from hashlib import file_digest
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import time
import wave

ROOT = Path(__file__).resolve().parent
SCRIPT = ROOT / "ci_bootstrap/windows-runtime.ps1"
VIRTUAL_OFFLINE = {"HTTP_PROXY":"http://127.0.0.1:9", "HTTPS_PROXY":"http://127.0.0.1:9",
                   "ALL_PROXY":"http://127.0.0.1:9", "NO_PROXY":""}


def assert_status(path, expected):
    state = json.loads(path.read_text())
    if state["state"] != expected:
        raise RuntimeError(f"Unexpected {path.name} state {state}")
    return state


def prepare(lab, offline):
    sysroot = Path(os.environ["SystemRoot"])
    env = {**os.environ, **(VIRTUAL_OFFLINE if offline else {})}
    ready = lab / "bootstrap.json"
    result = subprocess.run([sysroot/"System32/WindowsPowerShell/v1.0/powershell.exe",
                             "-NoProfile","-NonInteractive","-ExecutionPolicy","RemoteSigned",
                             "-File",SCRIPT,"-CachePath",lab/"runtime","-StatusPath",ready],
                            env=env, check=True, stdout=subprocess.PIPE, text=True, timeout=420)
    assert_status(ready,"ready")
    python = Path(result.stdout.strip()).resolve(strict=True)
    if not python.is_relative_to((lab/"runtime").resolve()):
        raise RuntimeError("Not the prepared private Python")
    return python


def fixture():
    with wave.open(str(ROOT/"fixtures/synthetic-es.wav"),"rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth()) == (1,2)
        frames,_ = audioop.ratecv(wav.readframes(wav.getnframes()),2,1,wav.getframerate(),16000,None)
    with io.BytesIO() as formatted:
        with wave.open(formatted,"wb") as wav:
            wav.setparams((1,2,16000,0,"NONE","not compressed")); wav.writeframes(frames)
        return formatted.getvalue()


def voice(python, lab, offline):
    from native_voice import NAME, checked_voice
    folder = lab/"voice"
    if not offline:
        subprocess.run([python,"-E","-s","-B",ROOT/"native_voice.py",folder],
                       timeout=160,check=True)
    if checked_voice(folder) is None:
        raise RuntimeError("Missing test voice/cache")
    return folder/NAME


def synthesize(python, lab, clip, offline, voice_file):
    state = lab/"whisper-state.json"
    state.unlink(missing_ok=True)
    env = {**os.environ, "OBS_LAN_MAC_PCM_WAV":"1","OBS_LAN_PILOT_MODEL_STATE":str(state),
           **(VIRTUAL_OFFLINE if offline else {})}
    with subprocess.Popen([python,"-E","-s","-B",ROOT/"worker_macos.py",
                           "--models",lab/"models","--voice",voice_file],
                          env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE) as worker:
        try:
            states = set()
            until = time.monotonic()+180
            while time.monotonic()<until:
                if worker.poll() is not None: raise RuntimeError("Whisper worker exited")
                try:
                    progress=json.loads(state.read_text())
                    states.add(progress["state"])
                    if progress["state"] == "ready": break
                    if progress["state"] == "error": raise RuntimeError(progress)
                except FileNotFoundError:
                    pass
                time.sleep(.03)
            else:
                raise RuntimeError("No Whisper ready status")
            if not offline and "downloading" not in states:
                raise RuntimeError("Cold run never reported model download")
            payload=struct.pack("<I",len(clip))+clip
            data,_=worker.communicate(payload,timeout=35)
            assert worker.returncode == 0
        finally:
            if worker.poll() is None: worker.kill()
    lines=data.splitlines()
    assert lines[0]==b"READY"
    packet=json.loads(lines[-1])
    assert packet["codec"]=="pcm-wav" and packet["translation_engine"]=="whisper"
    assert packet["en"] and packet["es"]
    with wave.open(io.BytesIO(base64.b64decode(packet["audio"],validate=True)),"rb") as wav:
        assert (wav.getnchannels(),wav.getsampwidth())==(1,2)
        assert 0 < wav.getnframes() <= 10*wav.getframerate()
    print(("warm/offline" if offline else "cold")+" local Whisper + Piper -> valid PCM WAV; "+", ".join(sorted(states)))


if __name__=="__main__":
    args=argparse.ArgumentParser(description=__doc__)
    args.add_argument("cache",type=Path,help="dedicated absolute Local AppData lab path")
    args.add_argument("--reuse-bootstrap-only", action="store_true")
    cli=args.parse_args()
    cli.cache.mkdir(parents=True,exist_ok=True)
    if (cli.cache/"models/ggml-base.bin").exists() and not cli.reuse_bootstrap_only:
        args.error("cold run requires a new model cache")
    native=prepare(cli.cache,False)
    prepared_voice=voice(native,cli.cache,False)
    synthesize(native,cli.cache,fixture(),False,prepared_voice)
    warmed=prepare(cli.cache,True)
    assert warmed==native
    synthesize(warmed,cli.cache,fixture(),True,voice(warmed,cli.cache,True))
