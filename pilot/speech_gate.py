"""Conservative, bounded acoustic and contextual speech admission for the OBS copy."""
import array
from collections import Counter
from dataclasses import dataclass
import math
import re
import sys
import zlib

import numpy as np
import webrtcvad

RATE = 16000
FRAME_MS = 20
FRAME_SAMPLES = RATE * FRAME_MS // 1000
FRAME_BYTES = FRAME_SAMPLES * 2
RMS_FLOOR = 32768 * 10 ** (-55/20)
CREDITS = re.compile(r"^(?:subtitles (?:by|provided by)|captions (?:by|provided by)|"
                     r"subtítulos (?:por|realizados por|generados por))\b")
AMBIGUOUS = {"thanks", "thank you", "gracias", "muchas gracias", "thanks for watching",
             "thank you for watching", "gracias por ver", "gracias por ver el video",
             "suscríbete", "subscribe"}


@dataclass(frozen=True)
class AudioEvidence:
    reason: str
    speech_ms: int = 0
    local_support: float = 0.
    leading_ms: int = 0
    trailing_ms: int = 0

    @property
    def admitted(self):
        return self.reason == "speech"


@dataclass(frozen=True)
class EventEvidence:
    """Only populated by a real, optional multi-label event classifier."""
    speech: float
    music: float
    singing: float


@dataclass(frozen=True)
class AsrEvidence:
    token_probability: float | None = None
    no_speech_probability: float | None = None
    avg_logprob: float | None = None
    compression_ratio: float | None = None


def without_hum(samples):
    """High-pass detector input only; never change audio sent to OBS or Whisper."""
    pcm = array.array("h")
    pcm.frombytes(samples[:len(samples)//2*2])
    if sys.byteorder != "little":
        pcm.byteswap()
    alpha = math.exp(-2 * math.pi * 150 / RATE)
    previous = first = second = previous_first = 0.0
    for i, sample in enumerate(pcm):
        first = alpha * (first + sample - previous)
        second = alpha * (second + first - previous_first)
        previous, previous_first = sample, first
        pcm[i] = max(-32768, min(32767, int(second)))
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def stationary_tone(pcm):
    """Identify nearly invariant tones/chords, not music or singing in general."""
    width = FRAME_SAMPLES * 2
    count = len(pcm)//width
    if count < 13:
        return False
    windows = pcm[:count*width].reshape(count, width)
    windows = windows[np.mean(windows * windows, axis=1) >= RMS_FLOOR**2]
    if len(windows) < 13:
        return False
    spec = np.abs(np.fft.rfft(windows * np.hanning(width), axis=1))
    spec /= np.linalg.norm(spec, axis=1)[:, None]
    center = spec.mean(axis=0)
    center /= np.linalg.norm(center)
    # The spectrum must be almost invariant across nearly every active frame.
    # Even quiet real speech over a stationary chord usually breaks this rule.
    return bool(np.percentile(spec @ center, 10) >= .985)


def analyze(samples, events=None):
    count = len(samples)//FRAME_BYTES
    if count < 8:
        return AudioEvidence("too-short")
    raw = np.frombuffer(samples, dtype="<i2", count=count*FRAME_SAMPLES).astype(np.float64)
    power = np.mean(raw.reshape(count, FRAME_SAMPLES)**2, axis=1)
    if np.count_nonzero(power >= RMS_FLOOR**2) < 3:
        return AudioEvidence("quiet")
    filtered = without_hum(samples[:count*FRAME_BYTES])
    vad = webrtcvad.Vad(2)
    # Run VAD continuously so its internal state sees timing and silence.
    hits = [index for index in range(count)
            if vad.is_speech(filtered[index*FRAME_BYTES:(index+1)*FRAME_BYTES], RATE)
            and power[index] >= RMS_FLOOR**2]
    if len(hits) < 8:
        return AudioEvidence("no-speech")
    longest = streak = 1
    for left, right in zip(hits, hits[1:]):
        streak = streak+1 if right-left <= 3 else 1
        longest = max(longest, streak)
    if longest < 5:
        return AudioEvidence("scattered")
    width = min(count, 50)  # Support in the strongest local second, not the entire utterance.
    best = 0
    left = 0
    for right, frame in enumerate(hits):
        while frame - hits[left] >= width:
            left += 1
        best = max(best, right-left+1)
    support = best/width
    if support < .16:
        return AudioEvidence("weak")
    if events is not None:
        # Music and speech can coexist: never reject on music alone.
        if events.speech < .30 and events.singing >= .65:
            return AudioEvidence("singing-only")
        if events.speech <= .25 and events.music >= .75:
            return AudioEvidence("music-only")
    if (events is None or events.speech < .65) and stationary_tone(
            np.frombuffer(filtered, dtype="<i2").astype(np.float64)):
        return AudioEvidence("stationary-tone")
    return AudioEvidence("speech", len(hits)*FRAME_MS, support,
                         hits[0]*FRAME_MS, (count-1-hits[-1])*FRAME_MS)


def confidence_from_segments(segments):
    """This backend exposes probability, not per-segment no-speech/logprob values."""
    weighted = duration = 0.
    for segment in segments:
        probability = getattr(segment, "probability", None)
        if probability is None or not math.isfinite(probability) or not 0 <= probability <= 1:
            continue
        if not segment.text.strip():
            continue
        weight = max(1, segment.t1-segment.t0)
        weighted += probability*weight
        duration += weight
    return AsrEvidence(token_probability=weighted/duration if duration else None)


def repeated(words):
    if len(words) < 6:
        return False
    # Only flag a repeated loop covering most of the text, not occasional emphases.
    for length in range(1, min(5, len(words)//3)+1):
        counts = Counter(tuple(words[index:index+length])
                         for index in range(len(words)-length+1))
        candidate, count = counts.most_common(1)[0]
        if count < 3:
            continue
        exact = 0
        index = 0
        while index <= len(words)-length:
            if tuple(words[index:index+length]) == candidate:
                exact += 1
                index += length
            else:
                index += 1
        if exact >= 3 and exact*length/len(words) >= .70:
            return True
    return False


def reject_text(text, audio, confidence):
    if not audio.admitted:
        return True
    normalized = " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())
    if not normalized:
        return True
    weak_voice = (audio.local_support < .40 or audio.speech_ms < 360 or
                  (max(audio.leading_ms, audio.trailing_ms) >= 1500 and
                   audio.local_support < .65))
    token_low = confidence.token_probability is not None and confidence.token_probability < .60
    token_weak = confidence.token_probability is not None and confidence.token_probability < .68
    log_weak = confidence.avg_logprob is not None and confidence.avg_logprob < -.80
    log_low = confidence.avg_logprob is not None and confidence.avg_logprob < -1.
    high_no_speech = (confidence.no_speech_probability is not None and
                      confidence.no_speech_probability >= .70)
    if high_no_speech and log_low:
        return True
    if weak_voice and confidence.avg_logprob is not None and confidence.avg_logprob < -1.25:
        return True
    encoded = normalized.encode("utf-8")
    saturated = (confidence.compression_ratio is not None and confidence.compression_ratio > 2.4)
    compressible = len(encoded) >= 60 and len(encoded)/len(zlib.compress(encoded)) > 2.4
    if (repeated(normalized.split()) or saturated or compressible) and (
            token_low or log_weak or (weak_voice and token_weak) or high_no_speech):
        return True
    prior = (normalized in AMBIGUOUS or CREDITS.match(normalized) or
             "amara org" in normalized)
    return bool(prior and (weak_voice or high_no_speech) and (token_weak or log_low))
