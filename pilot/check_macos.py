"""CI: actual Mac libOBS -> local Whisper and Piper -> browser SSE."""
import base64
import json
import math
import os
import subprocess
import socket
import struct
import sys
import time
import urllib.error
import urllib.request

exe, pcm, plugin, resources, ffmpeg = sys.argv[1:]
base = "http://127.0.0.1:" + os.environ.get("OBS_LAN_FIXTURE_HTTP_PORT", "18765")
engine = os.environ.get("OBS_LAN_FIXTURE_ENGINE", "whisper")
key = "?key=" + os.environ["OBS_LAN_PILOT_KEY"]
http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    http.open(base + "/model", timeout=5)
except urllib.error.HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("unauthenticated radio was exposed")
deadline = time.monotonic() + 30
while time.monotonic() < deadline:
    model_state = json.load(http.open(base + "/model" + key, timeout=5))
    if model_state.get("state") == "ready" and model_state.get("active") == "base":
        break
    time.sleep(.15)
else:
    raise AssertionError(f"Cached Base did not become active: {model_state}")
with http.open(base + "/stream" + key, timeout=18) as stream:
    # Exercise silence and a synthetic noisy room before the actual OBS fixture.
    # If either turns into a speech packet, the content assertions below fail.
    silent = bytes(48000*4)
    tone = b"".join(struct.pack("<f",.045*math.sin(2*math.pi*120*i/48000)) for i in range(48000))
    with socket.create_connection(("127.0.0.1",int(os.environ["OBS_LAN_PILOT_PCM_PORT"])),timeout=5) as noise:
        noise.sendall(silent + tone + silent)
    time.sleep(.4)
    with subprocess.Popen([exe,pcm,plugin,resources], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, env={**os.environ,"OBS_LAN_FIXTURE_MODEL":"base"}) as obs:
        deadline = time.monotonic() + 45
        for line in stream:
            if time.monotonic() > deadline:
                raise TimeoutError('No audio packet before test deadline')
            if line.startswith(b"data: "):
                packet = json.loads(line[6:])
                assert packet["source_lang"] == "es" and packet["target_lang"] == "en"
                assert packet["translation_engine"] == engine, "Wrong translation engine"
                english, source = packet["en"].lower(), packet["es"].lower()
                assert any(word in english for word in ("morning","family","test","testing")), "Unexpected English translation"
                assert any(word in source for word in (("días","familia","prueba"))), "Unexpected Spanish transcription"
                mp3 = base64.b64decode(packet["mp3"], validate=True)
                subprocess.run([ffmpeg,"-nostdin","-v","error","-i","pipe:0","-f","null","-"],
                               input=mp3, check=True, timeout=10)
                break
        else:
            raise AssertionError("No translated audio packet received")
        log,_ = obs.communicate(timeout=20)
        assert obs.returncode == 0 and "0 mismatched block(s)" in log and "60% byte bar" in log, log[-2500:]
print(f"Verified native Apple Silicon audio capture, {engine} ES->EN, Piper MP3 and SSE; no audio from synthetic silence/noise.")
