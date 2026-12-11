"""Speech worker for Apple Silicon: persistent whisper.cpp and local Piper."""
import argparse
import base64
import io
import json
import os
import struct
import subprocess
import sys
import wave
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from piper_tts import PiperVoice
from pywhispercpp.model import Model

from worker import read_exact, settings
from speech_gate import speech_fraction, has_speech, boilerplate

MODELS = ("base", "small", "small-q5_1", "medium-q5_0", "large-v3-q5_0")


def say_status(phase, name):
    print(f"MODEL {phase} {name}", flush=True)


def pcm(wav):
    with wave.open(io.BytesIO(wav)) as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
            raise ValueError("expected WAV PCM16 mono at 16 kHz")
        return source.readframes(source.getnframes())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True, type=Path)
    parser.add_argument("--voice", required=True, type=Path)
    parser.add_argument("--default-model", choices=MODELS, default="base")
    args = parser.parse_args()
    path = os.environ.get("OBS_LAN_PILOT_SETTINGS")
    def config():
        c = settings(path, "", models=MODELS)
        if not path or not Path(path).exists():
            c["model"] = args.default_model
        return c
    def load(name):
        say_status("loading", name)
        try:
            weights = args.models / f"ggml-{name}.bin"
            if not weights.is_file():
                raise FileNotFoundError(weights.name)
            model = Model(str(weights), n_threads=min(6, os.cpu_count() or 4),
                          print_progress=False, print_realtime=False,
                          print_timestamps=False, no_context=True,
                          context_params={"use_gpu": False})
        except Exception:
            say_status("error", name)
            raise
        say_status("ready", name)
        return model
    voice = PiperVoice.load(args.voice)
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    loaded = config()["model"]
    model = load(loaded)
    print("READY", flush=True)
    while raw := read_exact(sys.stdin.buffer, 4):
        n, = struct.unpack("<I", raw)
        if not 44 <= n <= 256000:
            raise ValueError("invalid WAV length")
        data = read_exact(sys.stdin.buffer, n)
        if data is None:
            raise EOFError("missing WAV")
        try:
            c = config()
            pcm_bytes = pcm(data)
            frames, fraction = speech_fraction(pcm_bytes)
            if not has_speech(frames, fraction):
                print("{}", flush=True)
                continue
            if c["model"] != loaded:
                model, loaded = None, None  # Never retain two models on an 8 GB Mac.
                model = load(c["model"])
                loaded = c["model"]
            audio = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768
            common = dict(language=c["source"], initial_prompt=c["hint"],
                          no_context=True, no_timestamps=True, suppress_nst=True)
            def decode(translate):
                segments = model.transcribe(audio, translate=translate, extract_probability=True, **common)
                probability = max((s.probability for s in segments if np.isfinite(s.probability)), default=0.)
                return " ".join(seg.text for seg in segments).strip(), probability
            original, source_probability = decode(False)
            if not original or boilerplate(original, fraction, source_probability):
                print("{}", flush=True)
                continue
            translated, probability = (original, source_probability) if c["source"] == "en" else decode(True)
            if not any(ch.isalpha() for ch in translated) or boilerplate(translated, fraction, probability):
                print("{}", flush=True)
                continue
            output = io.BytesIO()
            with wave.open(output, "wb") as dst:
                voice.synthesize_wav(translated, dst)
            mp3 = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", "pipe:0",
                                  "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"],
                                 input=output.getvalue(), capture_output=True, check=True, timeout=10).stdout
            if not mp3:
                raise ValueError("empty synthesized audio")
            print(json.dumps(dict(es=original, en=translated, source_lang=c["source"] if c["source"] != "auto" else "und",
                                  target_lang="en", mp3=base64.b64encode(mp3).decode("ascii"))), flush=True)
        except Exception as exc:
            print(json.dumps({"error": type(exc).__name__}), flush=True)


if __name__ == "__main__":
    main()
