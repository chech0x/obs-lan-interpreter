"""Synthetic recordings and policy boundaries; no user media or weights."""
import math
from pathlib import Path
from types import SimpleNamespace
import unittest
import wave

import numpy as np

from speech_gate import (AsrEvidence, AudioEvidence, EventEvidence, analyze,
                         confidence_from_segments, reject_text)


def voiced_fixture():
    with wave.open(str(Path(__file__).with_name("fixtures") / "synthetic-es.wav")) as source:
        rate = source.getframerate()
        original = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
    return np.interp(np.arange(len(original)*16000//rate) * rate / 16000,
                     np.arange(len(original)), original)


def pcm16(samples):
    return np.clip(samples, -32768, 32767).astype("<i2").tobytes()


class AcousticTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.speech = voiced_fixture()
        time = np.arange(len(cls.speech)) / 16000
        cls.hum = 650*np.sin(2*math.pi*120*time)
        cls.chord = sum(v*np.sin(2*math.pi*f*time)
                        for f, v in ((262, 1900), (330, 1500), (392, 900)))

    def test_silence_subfloor_and_room_noise_do_not_reach_asr(self):
        noise = np.random.default_rng(33).normal(0, 125, len(self.speech))
        for audio in (np.zeros(len(self.speech)), np.ones(len(self.speech)),
                      noise, self.hum+noise/2):
            with self.subTest(rms=float(np.sqrt(np.mean(audio**2)))):
                self.assertFalse(analyze(pcm16(audio)).admitted)

    def test_strong_quiet_and_mixed_speech_are_preserved(self):
        for audio in (self.speech, self.speech*.04, self.speech*.12+self.chord*.35):
            with self.subTest(rms=float(np.sqrt(np.mean(audio**2)))):
                result = analyze(pcm16(audio))
                self.assertTrue(result.admitted, result)

    def test_narrow_stationary_instrumental_guard(self):
        result = analyze(pcm16(self.chord))
        self.assertFalse(result.admitted)
        self.assertEqual(result.reason, "stationary-tone")

    def test_uses_local_speech_support_after_long_silence_without_editing_pcm(self):
        sample = pcm16(np.r_[np.zeros(3*16000), self.speech*.07, np.zeros(16000)])
        original = bytes(sample)
        result = analyze(sample)
        self.assertTrue(result.admitted)
        self.assertGreaterEqual(result.leading_ms, 2900)
        self.assertGreaterEqual(result.trailing_ms, 800)
        self.assertEqual(sample, original)

    def test_sparse_clicks_do_not_count_as_contiguous_speech(self):
        burst = np.zeros(2*16000)
        burst[[100, 6200, 15000, 23000]] = 20000
        self.assertFalse(analyze(pcm16(burst)).admitted)

    def test_optional_event_evidence_multilabel_and_no_assumed_model(self):
        audio = pcm16(self.speech)
        self.assertTrue(analyze(audio).admitted)
        self.assertFalse(analyze(audio, EventEvidence(.1, .98, .1)).admitted)
        self.assertTrue(analyze(audio, EventEvidence(.51, .98, .15)).admitted)
        self.assertFalse(analyze(audio, EventEvidence(.15, .84, .89)).admitted)


class TextTests(unittest.TestCase):
    weak = AudioEvidence("speech", 220, .28, 2100, 1100)
    clear = AudioEvidence("speech", 920, .72, 140, 80)

    def test_thanks_and_real_credits_are_not_a_blacklist(self):
        for value in ("Gracias", "Subtítulos realizados por Ana",
                      "Subtitles by Amara.org", "Gracias, Señor, por tu palabra"):
            self.assertFalse(reject_text(value, self.clear, AsrEvidence(token_probability=.91)))
        self.assertTrue(reject_text("Gracias", self.weak, AsrEvidence(token_probability=.52)))
        self.assertTrue(reject_text("Subtítulos realizados por Ana", self.weak,
                                    AsrEvidence(token_probability=.52)))

    def test_repetition_requires_a_second_signal(self):
        loop = "vamos a ver "*7
        self.assertTrue(reject_text(loop, self.weak, AsrEvidence(token_probability=.60)))
        self.assertTrue(reject_text(loop, self.clear, AsrEvidence(token_probability=.12)))
        self.assertFalse(reject_text(loop, self.clear, AsrEvidence(token_probability=.91)))
        self.assertFalse(reject_text("Dijo gracias, gracias y se fue", self.clear,
                                     AsrEvidence(token_probability=.88)))

    def test_available_metrics_can_agree_but_missing_not_invented(self):
        self.assertTrue(reject_text("Cualquier texto", self.weak,
                                    AsrEvidence(avg_logprob=-1.2, no_speech_probability=.94)))
        self.assertFalse(reject_text("Cualquier texto", self.clear,
                                     AsrEvidence(no_speech_probability=.94)))
        self.assertFalse(reject_text("Gracias", self.clear, AsrEvidence()))
        self.assertFalse(reject_text("Subtitles by Amara.org", self.clear, AsrEvidence()))
        self.assertTrue(reject_text("Cualquier texto", self.weak,
                                    AsrEvidence(avg_logprob=-1.0, compression_ratio=3.1)))

    def test_a_strong_token_segment_does_not_mask_a_long_weak_segment(self):
        values = [SimpleNamespace(text="sí", t0=0, t1=10, probability=.99),
                  SimpleNamespace(text="una frase bastante más larga", t0=10, t1=100,
                                  probability=.24)]
        self.assertLess(confidence_from_segments(values).token_probability, .40)
        values = [SimpleNamespace(text="sí", t0=0, t1=0, probability=float("nan"))]
        self.assertIsNone(confidence_from_segments(values).token_probability)
        self.assertIsNone(confidence_from_segments([]).no_speech_probability)


if __name__ == "__main__":
    unittest.main()
