"""Encode one complete, bounded native PCM phrase without an external codec."""
import base64
import io
import wave

MAX_WAV_RATE = 24_000
MAX_WAV_SECONDS = 10
MAX_WAV_BYTES = 44 + 2 * MAX_WAV_RATE * MAX_WAV_SECONDS


class PcmWavLimitError(ValueError):
    """Synthesized phrase cannot be delivered as a complete bounded clip."""


    def __init__(self, reason, size, frames=None, rate=None):
        self.reason, self.size, self.frames, self.rate = reason, size, frames, rate
        self.seconds = frames / rate if rate and frames is not None else None
        super().__init__(f"reason={reason} bytes={size} frames={frames} rate={rate} "
                         f"seconds={self.seconds}")


def wav_packet(raw: bytes) -> dict:
    size = len(raw)
    if size < 44:
        raise PcmWavLimitError("missing-header", size)
    with wave.open(io.BytesIO(raw), "rb") as clip:
        rate = clip.getframerate()
        frames = clip.getnframes()
        if (clip.getnchannels(), clip.getsampwidth()) != (1, 2) or not 1 <= rate <= MAX_WAV_RATE:
            raise PcmWavLimitError("format", size, frames, rate)
        if not frames:
            raise PcmWavLimitError("empty", size, frames, rate)
        if frames > rate * MAX_WAV_SECONDS:
            raise PcmWavLimitError("duration", size, frames, rate)
        if size > MAX_WAV_BYTES or len(clip.readframes(frames)) != frames * 2:
            raise PcmWavLimitError("byte-budget-or-incomplete", size, frames, rate)
    return {"codec": "pcm-wav", "audio": base64.b64encode(raw).decode("ascii")}
