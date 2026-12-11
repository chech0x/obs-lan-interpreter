"""Smoke the extracted package's private Python, Piper and bundled FFmpeg."""
import io
from pathlib import Path
import platform
import subprocess
import sys
import wave

runtime = Path(sys.argv[1]).resolve(strict=True)
voice_cache = Path(sys.argv[2]).resolve(strict=True)
assert not voice_cache.is_relative_to(runtime)
assert platform.machine() == "arm64"
assert Path(sys.executable).resolve().is_relative_to(runtime)
assert Path(sys.prefix).resolve().is_relative_to(runtime / "python")
sys.path.insert(0, str(runtime / "scripts"))
import imageio_ffmpeg
import qrcode
import webrtcvad
import native_voice
import piper_tts
import pywhispercpp.model

for module in (imageio_ffmpeg, qrcode, webrtcvad, native_voice, piper_tts, pywhispercpp.model):
    assert Path(module.__file__).resolve().is_relative_to(runtime), module.__name__

weights = native_voice.checked_voice(voice_cache)
assert weights is not None
buffer = io.BytesIO()
with wave.open(buffer, "wb") as audio:
    piper_tts.PiperVoice.load(weights).synthesize_wav("The extracted local interpreter works.", audio)
with wave.open(io.BytesIO(buffer.getvalue())) as audio:
    assert audio.getnframes() > 0 and audio.getnchannels() == 1
ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
assert Path(ffmpeg).resolve().is_relative_to(runtime)
mp3 = subprocess.run([ffmpeg, "-nostdin", "-v", "error", "-f", "wav", "-i", "pipe:0",
                      "-c:a", "libmp3lame", "-f", "mp3", "pipe:1"],
                     input=buffer.getvalue(), capture_output=True, check=True, timeout=20).stdout
assert mp3
print("Extracted Python used verified external Piper weights and its own FFmpeg to produce MP3.")

