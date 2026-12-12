"""A verified translated WAV, not the feed endpoint, releases OBS."""
import base64
import io
from pathlib import Path
import tempfile
import unittest
import wave

from check import packet_budget, validate_and_acknowledge


class Ack(unittest.TestCase):
    def test_only_valid_argos_wav_releases_fixture(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp)/"packet-2"
            sound = io.BytesIO()
            with wave.open(sound, "wb") as out:
                out.setparams((1, 2, 22050, 1, "NONE", "not compressed"))
                out.writeframes(bytes(2))
            packet = {"source_lang":"es", "target_lang":"en", "translation_engine":"argos",
                      "es":"Una prueba en familia", "en":"A family test", "codec":"pcm-wav",
                      "audio":base64.b64encode(sound.getvalue()).decode()}
            with self.assertRaises(AssertionError):
                validate_and_acknowledge(dict(packet, translation_engine="whisper"), "argos", marker)
            self.assertFalse(marker.exists())
            with self.assertRaises(wave.Error):
                validate_and_acknowledge(dict(packet, audio=base64.b64encode(bytes(64)).decode()), "argos", marker)
            self.assertFalse(marker.exists())
            self.assertEqual(validate_and_acknowledge(packet, "argos", marker), len(sound.getvalue()))
            self.assertTrue(marker.is_file())




class PacketBudget(unittest.TestCase):
    def test_only_initial_intel_whisper_budget_changes(self):
        self.assertEqual(packet_budget(intel=True,phase=1,engine="whisper"),45)
        self.assertEqual(packet_budget(intel=True,phase=2,engine="whisper"),20)
        self.assertEqual(packet_budget(intel=True,phase=2,engine="argos"),75)
        self.assertEqual(packet_budget(intel=False,phase=1,engine="whisper"),20)
        self.assertEqual(packet_budget(intel=False,phase=2,engine="argos"),20)

if __name__ == "__main__":
    unittest.main()
