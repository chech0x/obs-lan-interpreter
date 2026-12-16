"""Qualify actual Whisper Metal decoding against an isolated CPU reference."""
from difflib import SequenceMatcher
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata

METAL_BACKEND = re.compile(rb"using MTL\d* backend", re.IGNORECASE)


def tokens(output):
    transcript = json.loads(output)["text"]
    return re.findall(r"\w+", unicodedata.normalize("NFKC", transcript).casefold())


def qualify_metal(worker, weights, *, launch=subprocess.run):
    args = [sys.executable, "-EsB", str(worker), "--metal-probe", str(weights)]
    try:
        gpu = launch(args+["metal"], capture_output=True, timeout=60, check=False)
        if gpu.returncode or not METAL_BACKEND.search(gpu.stderr):
            return False
        actual = tokens(gpu.stdout)
        if len(actual) < 3 or len(set(actual)) < 3:
            return False
        cpu = launch(args+["cpu"], capture_output=True, timeout=90, check=False)
        if cpu.returncode:
            return False
        expected = tokens(cpu.stdout)
        return len(expected) >= 3 and SequenceMatcher(None, expected, actual, autojunk=False).ratio() >= .85
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
        return False


def fixture_audio(path):
    import wave
    import numpy as np
    with wave.open(str(path), "rb") as source:
        if (source.getnchannels(), source.getsampwidth()) != (1, 2):
            raise ValueError("Metal probe expects mono PCM16")
        data = source.readframes(source.getnframes())
        rate = source.getframerate()
    samples = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
    if rate != 16000:
        samples = np.interp(np.arange(round(len(samples)*16000/rate))*rate/16000,
                            np.arange(len(samples)), samples).astype(np.float32)
    return samples


class MetalCrashGuard:
    """A GPU worker that dies before shutdown leaves a session-only CPU hint."""
    def __init__(self, state):
        self.marker = Path(state).with_name("metal-worker-in-flight")

    def allowed(self):
        return not self.marker.exists()

    def begin(self):
        self.marker.touch()

    def end(self):
        self.marker.unlink(missing_ok=True)
