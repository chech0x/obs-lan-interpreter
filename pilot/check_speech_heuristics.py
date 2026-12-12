"""Exercise the production worker with synthetic audio and local verified assets."""
import argparse
import base64
import io
import json
import os
from pathlib import Path
import queue
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import wave

import numpy as np

from mac_assets import FILES, matches
from native_argos import verified
from native_voice import checked_voice
from test_speech_gate import AcousticTests, pcm16


def wav(audio):
    output = io.BytesIO()
    with wave.open(output, "wb") as dst:
        dst.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        dst.writeframes(pcm16(audio))
    value = output.getvalue()
    return struct.pack("<I", len(value)) + value


def run(weights, voice_folder, argos=None, spanish_voice=None, holdout=None, silero=None):
    _, expected, size = FILES["ggml-base.bin"]
    assert matches(weights, expected, size), "use the verified local Whisper Base file"
    voice = checked_voice(voice_folder)
    assert voice is not None, "use the verified local Piper voice"
    if argos:
        assert verified(argos), "use the verified local Argos model"
    AcousticTests.setUpClass()
    sample, chord = AcousticTests.speech, AcousticTests.chord
    with tempfile.TemporaryDirectory(prefix="obs-speech-heuristics-") as folder:
        root = Path(folder)
        models = root / "models"
        models.mkdir()
        shutil.copyfile(weights, models / "ggml-base.bin")
        state = root / "model.json"
        settings = root / "settings.json"
        env = {k: v for k, v in os.environ.items() if not
               k.startswith("OBS_LAN_") and k not in {"PYTHONPATH", "PYTHONHOME"}}
        env.update(OBS_LAN_MAC_PCM_WAV="1", OBS_LAN_PILOT_MODEL_STATE=str(state),
                   OBS_LAN_PILOT_SETTINGS=str(settings),
                   HTTPS_PROXY="http://127.0.0.1:1", HTTP_PROXY="http://127.0.0.1:1",
                   ALL_PROXY="http://127.0.0.1:1", NO_PROXY="")
        if argos:
            env["OBS_LAN_MAC_ARGOS"] = str(argos)
        with (root / "worker.log").open("wb") as log, subprocess.Popen(
                [sys.executable, "-B", str(Path(__file__).with_name("worker_macos.py")),
                 "--models", str(models), "--voice", str(voice)], env=env,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as worker:
            output = queue.Queue()

            def drain():
                for line in worker.stdout:
                    output.put(line)
                output.put(None)
            threading.Thread(target=drain, daemon=True).start()
            try:
                first = output.get(timeout=30)
                assert first is not None and first.strip() == b"READY", first
                deadline = time.monotonic() + 30
                while not state.exists() or json.loads(state.read_text())["state"] != "ready":
                    assert worker.poll() is None and time.monotonic() < deadline, "model not ready"
                    time.sleep(.1)

                def probe(label, data, engine=None):
                    settings.write_text(json.dumps({"translation_engine": engine or "whisper"}))
                    worker.stdin.write(wav(data))
                    worker.stdin.flush()
                    reply = output.get(timeout=50)
                    assert reply is not None, "worker ended early"
                    result = json.loads(reply)
                    if engine is None:
                        assert result == {}, (label, result.keys())
                        print(f"{label}: no output")
                        return
                    assert result.get("translation_engine") == engine and result.get("es") and result.get("en"), (
                        label, result.keys())
                    assert result["codec"] == "pcm-wav"
                    with wave.open(io.BytesIO(base64.b64decode(result["audio"], validate=True))) as played:
                        duration = played.getnframes()/played.getframerate()
                    assert 0 < duration <= 10
                    print(f"{label}: {engine} produced {duration:.2f}s English PCM")

                if spanish_voice or holdout:
                    def reply_to(data, engine):
                        settings.write_text(json.dumps({"translation_engine": engine, "source": "es"}))
                        worker.stdin.write(wav(data))
                        worker.stdin.flush()
                        line = output.get(timeout=50)
                        assert line is not None, "worker ended early"
                        return json.loads(line)
                    if holdout:
                        from benchmark_holdout import evaluate
                        evaluate(reply_to, holdout, silero, argos is not None)
                    else:
                        from benchmark_speech import evaluate
                        evaluate(reply_to, spanish_voice, argos is not None)
                    worker.stdin.close()
                    assert worker.wait(timeout=10) == 0
                    return

                probe("digital silence", np.zeros_like(sample))
                probe("sustained instrumental chord", chord)
                probe("quiet speech", sample*.04, "whisper")
                probe("speech over chord", sample*.35+chord*.35, "whisper")
                if argos:
                    probe("speech after 2.5 s silence", np.r_[np.zeros(40000), sample], "argos")
                worker.stdin.close()
                assert worker.wait(timeout=10) == 0
            except Exception:
                print((root / "worker.log").read_text(errors="replace")[-3000:], file=sys.stderr)
                raise
            finally:
                if worker.poll() is None:
                    worker.terminate()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("weights", type=Path)
    parser.add_argument("voice_folder", type=Path)
    parser.add_argument("--argos", type=Path)
    parser.add_argument("--benchmark-spanish-voice", type=Path)
    parser.add_argument("--holdout", type=Path)
    parser.add_argument("--silero-holdout-model", type=Path)
    args = parser.parse_args()
    if bool(args.holdout) != bool(args.silero_holdout_model) or (args.holdout and args.benchmark_spanish_voice):
        parser.error("Specify both holdout flags, or the synthetic Spanish voice, not both")
    run(args.weights.resolve(), args.voice_folder.resolve(),
        args.argos.resolve() if args.argos else None,
        args.benchmark_spanish_voice.resolve() if args.benchmark_spanish_voice else None,
        args.holdout, args.silero_holdout_model)
