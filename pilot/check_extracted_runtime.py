"""Smoke the extracted package's private Python, Piper and bounded native WAV writer."""
import io
from pathlib import Path
import platform
import importlib.util
import sys
import wave

runtime = Path(sys.argv[1]).resolve(strict=True)
voice_cache = Path(sys.argv[2]).resolve(strict=True)
assert not voice_cache.is_relative_to(runtime)
assert platform.machine() == "arm64"
assert Path(sys.executable).resolve().is_relative_to(runtime)
assert Path(sys.prefix).resolve().is_relative_to(runtime / "python")
sys.path.insert(0, str(runtime / "scripts"))
import wav_packet
assert importlib.util.find_spec('imageio_ffmpeg') is None
import qrcode
import webrtcvad
import native_voice
import piper_tts
import pywhispercpp.model

for module in (wav_packet, qrcode, webrtcvad, native_voice, piper_tts, pywhispercpp.model):
    assert Path(module.__file__).resolve().is_relative_to(runtime), module.__name__

weights = native_voice.checked_voice(voice_cache)
assert weights is not None
buffer = io.BytesIO()
with wave.open(buffer, "wb") as audio:
    piper_tts.PiperVoice.load(weights).synthesize_wav("The extracted local interpreter works.", audio)
with wave.open(io.BytesIO(buffer.getvalue())) as audio:
    assert audio.getnframes() > 0 and audio.getnchannels() == 1
packet = wav_packet.wav_packet(buffer.getvalue())
assert packet["codec"] == "pcm-wav" and packet["audio"]
print("Extracted Python used verified external Piper weights and rendered a bounded complete WAV.")
