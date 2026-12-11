"""Encode one complete, bounded native PCM phrase without an external codec."""
import base64
import io
import wave

MAX_WAV_RATE = 24_000
MAX_WAV_SECONDS = 10
MAX_WAV_BYTES = 44 + 2 * MAX_WAV_RATE * MAX_WAV_SECONDS


class PcmWavLimitError(ValueError):
    """Synthesized phrase cannot be delivered as a complete bounded clip."""


def wav_packet(raw: bytes) -> dict:
    if not 44 <= len(raw) <= MAX_WAV_BYTES:
        raise PcmWavLimitError("synthesized PCM is empty or larger than the LAN clip budget")
    with wave.open(io.BytesIO(raw), "rb") as clip:
        rate = clip.getframerate()
        frames = clip.getnframes()
        if (clip.getnchannels(), clip.getsampwidth()) != (1, 2) or not 1 <= rate <= MAX_WAV_RATE:
            raise PcmWavLimitError("expected Piper mono PCM16 at at most 24 kHz")
        if not 1 <= frames <= rate * MAX_WAV_SECONDS or len(clip.readframes(frames)) != frames * 2:
            raise PcmWavLimitError("synthesized clip exceeds 10 seconds or contains incomplete frames")
    return {"codec": "pcm-wav", "audio": base64.b64encode(raw).decode("ascii")}
