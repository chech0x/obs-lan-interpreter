import math
import random
import struct
import unittest

from speech_gate import boilerplate, has_speech, speech_fraction


class SpeechTest(unittest.TestCase):
    def test_silence_and_fanlike_noise(self):
        noise = random.Random(42)
        tone = b"".join(struct.pack("<h", int(650*math.sin(2*math.pi*120*i/16000)+noise.randint(-120,120)))
                        for i in range(16000))
        for audio in (bytes(32000), tone):
            self.assertFalse(has_speech(*speech_fraction(audio)))

    def test_rejects_credits_but_not_spoken_thanks(self):
        self.assertTrue(boilerplate("Subtitles by Amara.org", .8, .9))
        self.assertTrue(boilerplate("Gracias", .18, .55))
        self.assertFalse(boilerplate("Gracias", .55, .8))
        self.assertFalse(boilerplate("Gracias, Señor, por tu palabra", .55, .8))


if __name__ == "__main__":
    unittest.main()
