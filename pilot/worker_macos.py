"""Speech worker for Apple Silicon: persistent whisper.cpp and local Piper."""
import argparse
import base64
import io
import json
import os
import platform
import re
import struct
import subprocess
import threading
import sys
import wave
from pathlib import Path

from settings_contract import (configure_cpu_whisper, metal_allowed, model_selection, settings,
                               whisper_catalog_compatible)

USE_METAL = metal_allowed(sys.platform, platform.machine(), os.environ)
if not USE_METAL:
    configure_cpu_whisper(sys.platform, os.environ)

CUDA_DEVICE = None
if (os.name == "nt" and os.environ.get("OBS_LAN_WHISPER_GPU", "").lower() != "cpu"):
    extension_root = Path(__file__).resolve().parents[1] / "bootstrap/cuda-extension"
    if extension_root.is_dir():
        from whisper_windows import select as select_cuda
        CUDA_DEVICE = select_cuda(extension_root, probe=True)

import numpy as np
from piper_tts import PiperVoice

from worker import read_exact
from mac_assets import FILES, WHISPER_CATALOG, fetch_one
from mac_model_state import Coordinator, publish_to, publish_worker_to
from mac_translation import translate
from native_argos import ready_for_worker
from argos_overlay import activate
from wav_packet import wav_packet
from speech_gate import analyze, confidence_from_segments, reject_text
from silero_gate import OptionalVeto
from transcript_recording import Recorder
from speech_output import EventWriter, VoiceQueue, piper_wavs

MODELS = tuple(WHISPER_CATALOG)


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


def whisper_model(weights, gpu):
    from pywhispercpp.model import Model
    return Model(str(weights), n_threads=min(6, os.cpu_count() or 4),
                 print_progress=False, print_realtime=False, print_timestamps=False,
                 no_context=True, context_params={"use_gpu": gpu})


def probe_metal(weights):
    from metal_qualification import qualify_metal
    return qualify_metal(Path(__file__).resolve(), weights)


def verified_metal_model(weights):
    from pywhispercpp.model import Model as _Model  # initialize binding before subscribing
    import _pywhispercpp as binding
    from metal_qualification import METAL_BACKEND
    observed = False

    def note(level, message):
        nonlocal observed
        text = str(message)
        observed = observed or bool(METAL_BACKEND.search(text.encode("utf-8")))
        print(text, file=sys.stderr, end="", flush=True)

    binding.whisper_log_set(note)
    try:
        model = whisper_model(weights, True)
    finally:
        binding.whisper_log_set(None)
    if not observed:
        raise RuntimeError("Whisper did not confirm the Metal backend")
    return model


def load_whisper(weights, *, allow, probe=probe_metal, factory=whisper_model,
                 gpu_factory=verified_metal_model, report=lambda value: None):
    if allow and probe(weights):
        try:
            model = gpu_factory(weights)
        except Exception:
            pass
        else:
            report("Metal")
            return model
    configure_cpu_whisper(sys.platform, os.environ)
    model = factory(weights, False)
    report("CPU")
    return model


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", required=True, type=Path)
    parser.add_argument("--voice", required=True, type=Path)
    parser.add_argument("--default-model", choices=MODELS, default="base")
    args = parser.parse_args()
    path = os.environ.get("OBS_LAN_PILOT_SETTINGS")
    argos_assets = os.environ.get("OBS_LAN_MAC_ARGOS")
    argos_marker = os.environ.get("OBS_LAN_MAC_ARGOS_READY")
    silero_asset = Path(__file__).resolve().parent.parent / "filters" / "silero-vad.onnx"
    silero_present = silero_asset.is_file()
    def config():
        return settings(path, "", models=MODELS, default_model=args.default_model,
                        allow_argos=ready_for_worker(argos_assets, argos_marker),
                        allow_silero=silero_asset.is_file())

    def selection():
        return model_selection(path, MODELS, args.default_model)

    state_path = os.environ.get("OBS_LAN_PILOT_MODEL_STATE")
    guard = None
    allow_metal = USE_METAL
    if allow_metal and state_path:
        from metal_qualification import MetalCrashGuard
        guard = MetalCrashGuard(state_path)
        allow_metal = guard.allowed()
        if not allow_metal:
            print("mac speech worker: previous Metal worker did not exit cleanly; using CPU", file=sys.stderr, flush=True)

    def guarded_metal_model(weights):
        if guard:
            guard.begin()  # once per model load; no disk write in the audio callback
        try:
            return verified_metal_model(weights)
        except Exception:
            if guard:
                guard.end()
            raise

    actual_backend = None
    def report_backend(label):
        nonlocal actual_backend
        actual_backend = label.lower()
        print(f"mac speech worker: Whisper backend {label}", file=sys.stderr, flush=True)

    def load(weights):
        if CUDA_DEVICE is not None:
            from pywhispercpp.model import Model
            from whisper_windows import create_model
            model = create_model(weights, Model, CUDA_DEVICE,
                                 n_threads=min(6, os.cpu_count() or 4),
                                 print_progress=False, print_realtime=False,
                                 print_timestamps=False, no_context=True)
            report_backend("CUDA" if getattr(model, "obs_active_backend", None) == "cuda" else "CPU")
            return model
        return load_whisper(weights, allow=allow_metal, gpu_factory=guarded_metal_model, report=report_backend)
    def fetch(name, progress, current):
        filename = f"ggml-{name}.bin"
        return fetch_one(args.models, filename, FILES[filename], progress=progress, current=current)
    coordinator = Coordinator(selection, fetch, load, publish_to(state_path, lambda: actual_backend))
    save_status = publish_worker_to(state_path)
    live_status = {"engine": "", "silero": "off" if silero_present else "unavailable"}
    def publish_worker(**changes):
        # Only the speech thread writes this snapshot; no file access here.
        nonlocal live_status
        live_status = {**live_status, **changes}

    last_engine = None
    last_incompatible = None
    voice = PiperVoice.load(args.voice)
    silero = None
    silero_target = None
    lab_override = os.environ.get("OBS_LAN_MAC_SILERO_MODEL")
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
    snapshot = config()
    def refresh_settings():
        nonlocal snapshot
        while not stop.is_set():
            try:
                snapshot = config()
                save_status(**live_status)
            except (OSError, ValueError):
                # A torn replacement must not interrupt live speech.
                pass
            stop.wait(.10)
    threading.Thread(target=refresh_settings, daemon=True, name="speech-settings").start()
    threading.Thread(target=coordinator.run, args=(stop,), daemon=True,
                     name="whisper-models").start()
    trace = os.environ.get("OBS_LAN_PILOT_TRACE") == "1"
    frame = 0
    recorder = Recorder(Path(path).parent) if path else None
    def write_event(payload):
        print(json.dumps(payload), flush=True)

    streaming = os.environ.get("OBS_LAN_WORKER_EVENTS") == "1"
    print("READY", flush=True)
    writer = EventWriter(write_event) if streaming else None
    def send(payload):
        if writer is None:
            write_event(payload)
        else:
            writer.submit(payload)

    def render(job):
        number, fields = job
        trace_stage(trace, number, "piper-start", chars=len(fields["en"]))
        # Piper, not the punctuation check, decides the native sentence
        # boundaries. One-sentence WAVs keep their previous playback path.
        if streaming and wav_output and re.search(r"[.!?]\s+\S", fields["en"]):
            for part, raw in enumerate(piper_wavs(voice.synthesize(fields["en"]))):
                trace_stage(trace, number, "piper-part", part=part, wav_bytes=len(raw))
                yield dict(fields, stream_phrase=number, stream_part=part, **wav_packet(raw))
            return
        output = io.BytesIO()
        with wave.open(output, "wb") as dst:
            voice.synthesize_wav(fields["en"], dst)
        raw_audio = output.getvalue()
        trace_stage(trace, number, "piper-wav", wav_bytes=len(raw_audio))
        if wav_output:
            clip = wav_packet(raw_audio)
        else:
            mp3 = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-i", "pipe:0",
                                  "-c:a", "libmp3lame", "-b:a", "64k", "-f", "mp3", "pipe:1"],
                                 input=raw_audio, capture_output=True, check=True, timeout=10).stdout
            if not mp3:
                raise ValueError("empty synthesized audio")
            clip = {"mp3": base64.b64encode(mp3).decode("ascii")}
        trace_stage(trace, number, "worker-output")
        yield {**fields, **clip}

    def voice_error(exc):
        print(f"speech worker: Piper skipped a clip: {type(exc).__name__}", file=sys.stderr, flush=True)

    def send_audio(event):
        if not writer.submit({"event": "audio", **event}, audio=True):
            trace_stage(trace, 0, "audio-output-queue-full")

    voice_queue = VoiceQueue(render, send_audio, voice_error) if streaming else None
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
            c = snapshot
            engine = c.get("translation_engine", "whisper")
            if engine != last_engine:
                publish_worker(engine="")
                last_engine = engine
            trace_stage(trace, frame, "engine", engine=engine)
            requested = (c["model"], c["source"], c["target"], engine)
            if not whisper_catalog_compatible(*requested):
                if last_incompatible != requested:
                    print("speech worker: incompatible Whisper selection; check source language and translation engine",
                          file=sys.stderr, flush=True)
                    last_incompatible = requested
                publish_worker(engine="")
                send({})
                continue
            last_incompatible = None
            pcm_bytes = pcm(data)
            speech = analyze(pcm_bytes)
            if not speech.admitted:
                trace_stage(trace, frame, "acoustic-rejected", reason=speech.reason)
                send({})
                continue
            desired = lab_override or (str(silero_asset) if c.get("experimental_silero") else None)
            if desired != silero_target:
                silero_target = desired
                silero = OptionalVeto(desired, lambda detail: print(detail, file=sys.stderr, flush=True)) if desired else None
            if silero is not None:
                keep = silero.passes(pcm_bytes)
                publish_worker(silero="active" if silero.detector is not None else "unavailable")
                if not keep:
                    trace_stage(trace, frame, "acoustic-rejected", reason="silero")
                    send({})
                    continue
            else:
                publish_worker(silero="off" if silero_present else "unavailable")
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
                send({})
                continue
            try:
                if coordinator.model is None:
                    trace_stage(trace, frame, "model-missing")
                    send({})
                    continue
                # Downloads may leave the previous context active. Recheck the
                # actual model inside the coordinator lock before decoding.
                if not whisper_catalog_compatible(coordinator.active, c["source"], c["target"], engine):
                    trace_stage(trace, frame, "active-model-incompatible")
                    send({})
                    continue
                pair = translate(engine, c["source"], decode, traced_argos,
                                 lambda text, confidence: reject_text(text, speech, confidence),
                                 on_original=(lambda text: send({"event": "original", "es": text})) if streaming else None)
            finally:
                coordinator.lock.release()
            if not pair:
                trace_stage(trace, frame, "text-rejected")
                send({})
                continue
            original, translated = pair
            if streaming:
                send({"event": "translated", "en": translated})
            if recorder is not None:
                recorder.submit(original, translated)
            packet = dict(es=original, en=translated, source_lang=c["source"] if c["source"] != "auto" else "und",
                          target_lang="en", translation_engine=engine)
            publish_worker(engine=engine)
            if voice_queue is not None:
                if not voice_queue.submit((frame, packet)):
                    trace_stage(trace, frame, "voice-queue-full")
                send({})
            else:
                send(next(render((frame, packet))))
        except BrokenPipeError:
            raise
        except Exception as exc:
            print(f"speech worker: {type(exc).__name__}", file=sys.stderr, flush=True)
            send({"error": type(exc).__name__})

    stop.set()
    if voice_queue is not None:
        voice_queue.close()
        writer.close()
    if recorder is not None:
        recorder.close()
    if allow_metal and guard:
        guard.end()


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--metal-probe":
        from metal_qualification import fixture_audio
        weights, backend = Path(sys.argv[2]), sys.argv[3]
        if backend not in {"cpu", "metal"}:
            raise SystemExit(2)
        if backend == "cpu":
            configure_cpu_whisper(sys.platform, os.environ)
        language = "en" if weights.name.endswith(".en.bin") else "es"
        fixture = Path(__file__).with_name(f"metal-probe-{language}.wav")
        if not fixture.is_file():
            name = "synthetic-metal-en.wav" if language == "en" else "synthetic-es.wav"
            fixture = Path(__file__).with_name("fixtures") / name
        result = whisper_model(weights, backend == "metal").transcribe(
            fixture_audio(fixture), language=language)
        print(json.dumps({"text": " ".join(x.text for x in result)}), flush=True)
    else:
        main()
