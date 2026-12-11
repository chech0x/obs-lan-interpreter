"""Exercise real WAV framing and both hard payload boundaries."""
import base64
import io
from pathlib import Path
import unittest
import wave

from wav_packet import PcmWavLimitError, wav_packet


def silence(seconds, rate=22_050, channels=1):
    result = io.BytesIO()
    with wave.open(result, "wb") as w:
        w.setparams((channels, 2, rate, 0, "NONE", "not compressed"))
        w.writeframes(bytes(int(seconds * rate) * channels * 2))
    return result.getvalue()


class NativeWav(unittest.TestCase):
    def test_preserves_repo_fixture_byte_for_byte(self):
        fixture = Path(__file__).with_name("fixtures") / "synthetic-es.wav"
        raw = fixture.read_bytes()
        value = wav_packet(raw)
        self.assertEqual(value["codec"], "pcm-wav")
        self.assertEqual(base64.b64decode(value["audio"], validate=True), raw)

    def test_exact_limit_and_no_truncation(self):
        raw = silence(10, 24_000)
        self.assertEqual(len(wav_packet(raw)["audio"]), 640060)
        for bad in (silence(10.1), silence(0.1, 25_000), silence(0.1, 22_050, 2),
                    silence(1)[:-2], silence(0), silence(10.1, 24_000)):
            with self.subTest(length=len(bad)), self.assertRaises(PcmWavLimitError):
                wav_packet(bad)


if __name__ == "__main__":
    unittest.main()
