"""Reject non-speech before sending a copy of OBS audio through Whisper."""
import re

import webrtcvad

RATE = 16000
FRAME_BYTES = 640  # 20 ms of mono PCM16 at 16 kHz.
CREDITS = re.compile(r"(?i)^(?:subtitles (?:by|provided by)|captions (?:by|provided by)|subtítulos (?:por|realizados por))\b")
AMBIGUOUS = {"thanks", "thank you", "gracias", "muchas gracias", "thanks for watching",
             "thank you for watching", "gracias por ver", "gracias por ver el video"}


def speech_fraction(samples):
    vad = webrtcvad.Vad(2)
    frames = len(samples) // FRAME_BYTES
    positives = sum(vad.is_speech(samples[i:i+FRAME_BYTES], RATE)
                    for i in range(0, frames * FRAME_BYTES, FRAME_BYTES))
    return positives, positives / max(frames, 1)


def has_speech(frames, fraction):
    return frames >= 8 and fraction >= .14


def boilerplate(text, fraction, confidence):
    text = " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())
    if CREDITS.match(text) or "amara org" in text:
        return True
    return text in AMBIGUOUS and fraction < .34 and confidence < .68
