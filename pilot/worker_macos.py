"""Speech worker for Apple Silicon: persistent whisper.cpp and local Piper."""
import argparse
import base64
import io
import json
import os
import struct
import threading
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np
from piper_tts import PiperVoice
from pywhispercpp.model import Model

from worker import read_exact
from settings_contract import model_selection, settings
from mac_assets import FILES, fetch_one
from mac_model_state import Coordinator, publish_to
from mac_translation import translate
from native_argos import ready_for_worker
from argos_overlay import activate
from wav_packet import PcmWavLimitError, wav_packet
from speech_gate import speech_fraction, has_speech, boilerplate

MODELS = ("base", "small", "small-q5_1", "medium-q5_0", "large-v3-q5_0")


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
    argos_assets = os.environ.get("OBS_LAN_MAC_ARGOS")
    argos_marker = os.environ.get("OBS_LAN_MAC_ARGOS_READY")
    def config():
        return settings(path, "", models=MODELS, default_model=args.default_model,
                        allow_argos=ready_for_worker(argos_assets, argos_marker))

    def selection():
        return model_selection(path, MODELS, args.default_model)

    def load(weights):
        return Model(str(weights), n_threads=min(6, os.cpu_count() or 4),
                     print_progress=False, print_realtime=False,
                     print_timestamps=False, no_context=True,
                     context_params={"use_gpu": False})
    def fetch(name, progress, current):
        filename = f"ggml-{name}.bin"
        return fetch_one(args.models, filename, FILES[filename], progress=progress, current=current)
    coordinator = Coordinator(selection, fetch, load,
                              publish_to(os.environ.get("OBS_LAN_PILOT_MODEL_STATE")))
    voice = PiperVoice.load(args.voice)
    argos = None
    def run_argos(original):
        nonlocal argos
        if argos is None:
            if not argos_assets:
                raise RuntimeError("Argos model is not installed")
            activate(argos_marker)
            from mac_argos import ArgosTextTranslator
            argos = ArgosTextTranslator(argos_assets)
        return argos(original)
    wav_output = os.environ.get("OBS_LAN_MAC_PCM_WAV") == "1"
    ffmpeg = None
    if not wav_output:
        import imageio_ffmpeg
        ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    stop = threading.Event()
    threading.Thread(target=coordinator.run, args=(stop,), daemon=True,
                     name="whisper-models").start()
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
            audio = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768
            common = dict(language=c["source"], initial_prompt=c["hint"],
                          no_context=True, no_timestamps=True, suppress_nst=True)
            def decode(translate):
                segments = coordinator.model.transcribe(audio, translate=translate, extract_probability=True, **common)
                probability = max((s.probability for s in segments if np.isfinite(s.probability)), default=0.)
                return " ".join(seg.text for seg in segments).strip(), probability
            engine = c.get("translation_engine", "whisper")
            if engine == "whisper":
                argos = None  # Release Argos weights when returning to Whisper.
            if not coordinator.lock.acquire(blocking=False):
                print("{}", flush=True)
                continue
            try:
                if coordinator.model is None:
                    print("{}", flush=True)
                    continue
                pair = translate(engine, c["source"], decode, run_argos,
                                 lambda text, confidence: boilerplate(text, fraction, confidence))
            finally:
                coordinator.lock.release()
            if not pair:
                print("{}", flush=True)
                continue
            original, translated = pair
            output = io.BytesIO()
            with wave.open(output, "wb") as dst:
                voice.synthesize_wav(translated, dst)
            raw_audio = output.getvalue()
            if wav_output:
                clip = wav_packet(raw_audio)
            else:
                mp3 = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", "pipe:0",
                                      "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"],
                                     input=raw_audio, capture_output=True, check=True, timeout=10).stdout
                if not mp3:
                    raise ValueError("empty synthesized audio")
                clip = {"mp3": base64.b64encode(mp3).decode("ascii")}
            print(json.dumps(dict(es=original, en=translated, source_lang=c["source"] if c["source"] != "auto" else "und",
                                  target_lang="en", translation_engine=engine, **clip)), flush=True)
        except PcmWavLimitError as exc:
            print(f"mac speech worker: skipped translated phrase: {exc}; "
                  f"engine={engine} ASR_chars={len(original)} translated_chars={len(translated)}",
                  file=sys.stderr, flush=True)
            if os.environ.get("ONLY_CI_EXTRACTED_INTERPRETER") == "1" and \
                    os.environ.get("ONLY_CI_INTEL_SYNTHETIC_TEXT") == "1":
                # Set only by the hosted fixture with synthetic audio and isolated HOME.
                print(json.dumps({"synthetic_es": original[:300], "synthetic_en": translated[:300]},
                                 ensure_ascii=True), file=sys.stderr, flush=True)
            print(json.dumps({"error": type(exc).__name__}), flush=True)
        except Exception as exc:
            print(f"mac speech worker: {type(exc).__name__}", file=sys.stderr, flush=True)
            print(json.dumps({"error": type(exc).__name__}), flush=True)


if __name__ == "__main__":
    main()
