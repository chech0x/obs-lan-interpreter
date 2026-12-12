"""Benchmark-only independent holdout; never called by the OBS runtime."""
import hashlib
import json
import subprocess
import time

import numpy as np

from speech_gate import analyze, RATE
from test_speech_gate import pcm16

SOURCES = {
    "context.wav": "0a48ace82b9b6575db2b563fc74ca7989e3b949976c512ae8d7d4293dc429a14",
    "piano.ogg": "99382fa2cdef332e9ff5186e88a3a4a2e9f5f8b1e5de0ab7241fbe2dcef1048d",
    "solo.ogg": "d740d7622ae7c6922a798e33c2984373508f2bcff1129313e4f5eed74c8250d3",
}
SILERO = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read_audio(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Unverified holdout asset: {path.name}")
    raw = subprocess.run(
        ["ffmpeg", "-nostdin", "-v", "error", "-i", str(path), "-ac", "1",
         "-ar", str(RATE), "-f", "s16le", "pipe:1"],
        check=True, capture_output=True, timeout=20,
    ).stdout
    return np.frombuffer(raw, dtype="<i2").astype(np.float64)


def fixtures(folder):
    context, piano, solo = [read_audio(folder / name, sha) for name, sha in SOURCES.items()]
    size = 4*RATE
    def at_rms(x, rms):
        return x * (rms / np.sqrt(np.mean(x*x)))
    def spoken(x, rms):
        return np.pad(at_rms(x, rms), (RATE//2, size-len(x)-RATE//2))
    quiet, word = spoken(context, 145), spoken(solo, 145)
    melody = at_rms(piano[:size], 1200)
    other = at_rms(piano[size:2*size], 1200)
    # Reproducible unvoiced friction pulses, independent of the tuning set.
    rng = np.random.default_rng(2978)
    n = np.convolve(rng.normal(size=size), [1., -.7, -.1], mode="same")
    t = np.arange(size)/RATE
    friction = at_rms(n*(.1+.9*(np.sin(2*np.pi*.9*t)**8)), 500)
    yield "acoustic-piano-start", melody, False
    yield "acoustic-piano-end", other, False
    yield "friction-pulses-synthetic", friction, False
    yield "solo-gracias", spoken(solo, 1000), True
    yield "quiet-solo-gracias", word, True
    yield "quiet-muchas-gracias", quiet, True
    yield "gracias-over-piano", spoken(solo, 1300)+melody*.45, True
    yield "muchas-gracias-over-piano", spoken(context, 1300)+other*.45, True


class Candidate:
    """Silero v6.2.3; second check only, two consecutive frames >= .55."""
    def __init__(self, path):
        import onnxruntime as ort
        if digest(path) != SILERO:
            raise ValueError("Unexpected Silero ONNX model")
        options = ort.SessionOptions()
        options.intra_op_num_threads = options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(path), sess_options=options,
                                            providers=["CPUExecutionProvider"])

    def passes(self, data):
        state = np.zeros((2, 1, 128), np.float32)
        context = np.zeros((1, 64), np.float32)
        last = False
        sr = np.array(RATE, np.int64)
        data = np.frombuffer(pcm16(data), dtype="<i2").astype(np.float32)/32768.
        for offset in range(0, len(data)-511, 512):
            value = np.concatenate((context, data[offset:offset+512][None, :]), axis=1)
            p, state = self.session.run(None, {"input": value, "state": state, "sr": sr})
            hot = float(p.item()) >= .55
            if hot and last:
                return True
            last = hot
            context = value[:, -64:]
        return False


def evaluate(reply_to, folder, silero, have_argos):
    candidate = Candidate(silero)
    for name, data, expected in fixtures(folder):
        gate = analyze(pcm16(data))
        began = time.perf_counter()
        keep = gate.admitted and candidate.passes(data)
        elapsed = round((time.perf_counter()-began)*1000, 1)
        row = {"case": name, "expected_speech": expected, "baseline_gate": gate.reason,
               "candidate_gate": keep, "candidate_ms": elapsed}
        for engine in (("whisper", "argos") if have_argos else ("whisper",)):
            result = reply_to(data, engine)
            if result and (not result.get("audio") or result.get("codec") != "pcm-wav"):
                raise RuntimeError(f"{name}/{engine}: {result.get('error', 'incomplete PCM')}")
            raw, translation = result.get("es", ""), result.get("en", "")
            preserved = "gracias" in raw.casefold() and "thank" in translation.casefold()
            baseline = ("correct" if preserved else "incorrect" if result else "miss") if expected else (
                "false-emission" if result else "suppressed")
            candidate_result = baseline if keep else ("miss" if expected else "suppressed")
            row[engine] = {"baseline": baseline, "with_candidate": candidate_result,
                           "es": raw, "en": translation}
        print(json.dumps(row, ensure_ascii=True), flush=True)
