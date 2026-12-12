"""Deterministic offline fixture scorecard. See SPEECH-HEURISTICS.md."""
import hashlib
import io
import json
import re
import time
import wave

import numpy as np

from speech_gate import analyze
from test_speech_gate import pcm16

RATE = 16000
HASHES = {
    ".onnx": "6658b03b1a6c316ee4c265a9896abc1393353c2d9e1bca7d66c2c442e222a917",
    ".onnx.json": "99ea357b4a61cffc6605867ad2a01843717a577ac9e32d4d0576abdf8f9ff8f0",
}


def spanish_samples(path):
    from piper_tts import PiperVoice
    from piper_tts.config import SynthesisConfig
    for suffix, digest in HASHES.items():
        with path.with_suffix(suffix).open("rb") as asset:
            actual = hashlib.file_digest(asset, "sha256").hexdigest()
        if actual != digest:
            raise ValueError("Expected the verified local es_ES-davefx-medium " + suffix)
    voice = PiperVoice.load(path)
    config = SynthesisConfig(noise_scale=0, noise_w_scale=0)
    for text in ("Gracias.", "Muchas gracias por escuchar la radio.", "La familia escucha la radio local."):
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            voice.synthesize_wav(text, wav, syn_config=config)
        output.seek(0)
        with wave.open(output, "rb") as wav:
            sr = wav.getframerate()
            orig = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        yield np.interp(np.arange(len(orig)*RATE//sr)*sr/RATE, np.arange(len(orig)), orig)


def scale(x, rms):
    return x*rms/np.sqrt(np.mean(x*x))


def scenarios(voice):
    thanks, contextual_thanks, family = spanish_samples(voice)
    size = 4*RATE
    t = np.arange(size)/RATE
    rng = np.random.default_rng(961)
    speech = lambda x, rms: np.pad(scale(x, rms), (RATE//3, size-len(x)-RATE//3))
    beat = (t % .4)
    drum = np.sin(2*np.pi*(58*t+.5*np.sin(2*np.pi*beat)))*np.exp(-beat*18)
    instruments = np.zeros(size)
    singing = np.zeros(size)
    for index, freq in enumerate((220, 261.63, 196, 293.66, 246.94, 174.61, 220, 196)):
        span = slice(index*RATE//2, (index+1)*RATE//2)
        u = t[:RATE//2]
        envelope = np.sin(np.pi*u*2)**2
        ph = 2*np.pi*freq*u
        instruments[span] = (.5*np.sin(ph)+.3*np.sin(2*ph)+.12*np.sin(ph*1.5))*envelope
        # Formant-weighted voiced vowel proxy with vibrato, not real singing.
        vibrato = ph+.63*np.sin(2*np.pi*5.1*u)
        singing[span] = sum(np.exp(-((n*freq-780)/310)**2)*np.sin(n*vibrato)/np.sqrt(n)
                            for n in range(1, 10))*envelope
    music = scale(instruments+.35*drum, 1200)
    vocals = scale(singing, 1600)
    white = rng.normal(size=size)
    colored = np.convolve(white, np.exp(-np.arange(70)/9), mode="same")
    intermittent = white*(np.maximum(np.sin(2*np.pi*1.6*t), 0)**6)
    yield "silence", np.zeros(size), None
    yield "quiet-colored-noise", scale(colored, 45), None
    yield "modulated-noise", scale(intermittent, 320), None
    yield "moving-instrumental", music, None
    yield "vowel-song-proxy", vocals, None
    yield "vowel-song-plus-instruments", vocals+music, None
    for rms in (72, 145, 1200):
        yield f"gracias-rms-{rms}", speech(thanks, rms), "gracias"
    yield "gracias-in-context-rms-145", speech(contextual_thanks, 145), "gracias"
    yield "quiet-family-rms-145", speech(family, 145), "familia"
    yield "family-plus-instruments", speech(family, 1600)+music*.45, "familia"


def evaluate(reply_to, spanish_voice, have_argos):
    fixtures = tuple(scenarios(spanish_voice))
    for name, data, wanted in fixtures:
        gate = analyze(pcm16(data))
        row = {"case": name, "expected_keyword": wanted, "gate": gate.reason}
        for engine in (("whisper", "argos") if have_argos else ("whisper",)):
            began = time.perf_counter()
            result = reply_to(data, engine)
            if "error" in result:
                raise RuntimeError(f"{name}/{engine}: {result['error']}")
            original = result.get("es", "")
            translated = result.get("en", "")
            emitted = bool(original and translated and result.get("audio") and result.get("codec") == "pcm-wav")
            if not result:
                outcome = "miss" if wanted else "suppressed"
            elif not emitted:
                raise RuntimeError(f"{name}/{engine}: incomplete packet")
            elif wanted:
                matched_original = re.search(r"\b" + re.escape(wanted) + r"\b", original, re.I)
                target = {"gracias": "thank", "familia": "family"}[wanted]
                outcome = "preserved" if matched_original and target in translated.casefold() else "transcript-mismatch"
            else:
                outcome = "false-emission"
            row[engine] = {"outcome": outcome, "original": original, "english": translated,
                           "ms": round((time.perf_counter()-began)*1000)}
        print(json.dumps(row, ensure_ascii=True), flush=True)
