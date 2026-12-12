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

from settings_contract import configure_cpu_whisper, model_selection, settings

configure_cpu_whisper(sys.platform, os.environ)

import numpy as np
from piper_tts import PiperVoice
from pywhispercpp.model import Model

from worker import read_exact
from mac_assets import FILES, fetch_one
from mac_model_state import Coordinator, publish_to
from mac_translation import translate
from native_argos import ready_for_worker
from argos_overlay import activate
from wav_packet import PcmWavLimitError, wav_packet
from speech_gate import analyze, confidence_from_segments, reject_text

MODELS = ("base", "small", "small-q5_1", "medium-q5_0", "large-v3-q5_0")


def pcm(wav):
    with wave.open(io.BytesIO(wav)) as source:
        if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
            raise ValueError("expected WAV PCM16 mono at 16 kHz")
        return source.readframes(source.getnframes())


def trace_stage(enabled, frame, stage, **metrics):
    """Test diagnostics only: record states and counts, never speech or payload."""
    if enabled:
        fields = " ".join(f"{name}={value}" for name, value in metrics.items())
        print(f"speech-trace frame={frame} stage={stage} {fields}".rstrip(),
              file=sys.stderr, flush=True)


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
    trace = os.environ.get("OBS_LAN_PILOT_TRACE") == "1"
    frame = 0
    print("READY", flush=True)
    while raw := read_exact(sys.stdin.buffer, 4):
        n, = struct.unpack("<I", raw)
        if not 44 <= n <= 256000:
            raise ValueError("invalid WAV length")
        data = read_exact(sys.stdin.buffer, n)
        if data is None:
            raise EOFError("missing WAV")
        frame += 1
        trace_stage(trace, frame, "worker-input", wav_bytes=n)
        try:
            c = config()
            engine = c.get("translation_engine", "whisper")
            trace_stage(trace, frame, "engine", engine=engine)
            pcm_bytes = pcm(data)
            speech = analyze(pcm_bytes)
            if not speech.admitted:
                trace_stage(trace, frame, "acoustic-rejected", reason=speech.reason)
                print("{}", flush=True)
                continue
            audio = np.frombuffer(pcm_bytes, dtype="<i2").astype(np.float32) / 32768
            common = dict(language=c["source"], initial_prompt=c["hint"],
                          no_context=True, no_timestamps=True, suppress_nst=True, temperature_inc=0.)
            def decode(translate):
                segments = coordinator.model.transcribe(audio, translate=translate, extract_probability=True, **common)
                text = " ".join(seg.text for seg in segments).strip()
                trace_stage(trace, frame, "whisper-text", translated=int(translate), chars=len(text))
                return text, confidence_from_segments(segments)
            def traced_argos(text):
                trace_stage(trace, frame, "argos-start", chars=len(text))
                result = run_argos(text)
                trace_stage(trace, frame, "argos-text", chars=len(result))
                return result
            if engine == "whisper":
                argos = None  # Release Argos weights when returning to Whisper.
            if not coordinator.lock.acquire(blocking=False):
                trace_stage(trace, frame, "model-busy")
                print("{}", flush=True)
                continue
            try:
                if coordinator.model is None:
                    trace_stage(trace, frame, "model-missing")
                    print("{}", flush=True)
                    continue
                pair = translate(engine, c["source"], decode, traced_argos,
                                 lambda text, confidence: reject_text(text, speech, confidence))
            finally:
                coordinator.lock.release()
            if not pair:
                trace_stage(trace, frame, "text-rejected")
                print("{}", flush=True)
                continue
            original, translated = pair
            trace_stage(trace, frame, "piper-start", chars=len(translated))
            output = io.BytesIO()
            with wave.open(output, "wb") as dst:
                voice.synthesize_wav(translated, dst)
            raw_audio = output.getvalue()
            trace_stage(trace, frame, "piper-wav", wav_bytes=len(raw_audio))
            if wav_output:
                clip = wav_packet(raw_audio)
            else:
                mp3 = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", "pipe:0",
                                      "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"],
                                     input=raw_audio, capture_output=True, check=True, timeout=10).stdout
                if not mp3:
                    raise ValueError("empty synthesized audio")
                clip = {"mp3": base64.b64encode(mp3).decode("ascii")}
            trace_stage(trace, frame, "worker-output")
            print(json.dumps(dict(es=original, en=translated, source_lang=c["source"] if c["source"] != "auto" else "und",
                                  target_lang="en", translation_engine=engine, **clip)), flush=True)
        except PcmWavLimitError as exc:
            print(f"mac speech worker: skipped translated phrase: {exc}; "
                  f"engine={engine} ASR_chars={len(original)} translated_chars={len(translated)}",
                  file=sys.stderr, flush=True)
            print(json.dumps({"error": type(exc).__name__}), flush=True)
        except Exception as exc:
            print(f"mac speech worker: {type(exc).__name__}", file=sys.stderr, flush=True)
            print(json.dumps({"error": type(exc).__name__}), flush=True)


if __name__ == "__main__":
    main()
