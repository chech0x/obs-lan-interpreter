"""CI: actual Mac libOBS -> local Whisper and Piper -> browser SSE."""
import base64
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

exe, pcm, plugin, resources, ffmpeg = sys.argv[1:]
base = "http://127.0.0.1:18765"
key = "?key=" + os.environ["OBS_LAN_PILOT_KEY"]
http = urllib.request.build_opener(urllib.request.ProxyHandler({}))
try:
    http.open(base + "/model", timeout=5)
except urllib.error.HTTPError as error:
    assert error.code == 403
else:
    raise AssertionError("unauthenticated radio was exposed")
assert json.load(http.open(base + "/model" + key, timeout=5)) == {"state":"ready","model":"base"}
with http.open(base + "/stream" + key, timeout=18) as stream:
    with subprocess.Popen([exe,pcm,plugin,resources], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, env={**os.environ,"OBS_LAN_FIXTURE_MODEL":"base"}) as obs:
        deadline = time.monotonic() + 45
        for line in stream:
            if time.monotonic() > deadline:
                raise TimeoutError('No audio packet before test deadline')
            if line.startswith(b"data: "):
                packet = json.loads(line[6:])
                assert packet["source_lang"] == "es" and packet["target_lang"] == "en"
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
        assert obs.returncode == 0 and "0 mismatched block(s)" in log, log[-2500:]
print("Verified native Apple Silicon audio capture, real Spanish-to-English speech, Piper MP3 and SSE.")
