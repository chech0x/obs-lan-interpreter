import io
import threading
import wave
from types import SimpleNamespace
import unittest

from speech_output import VoiceQueue, piper_wavs


class VoiceQueueTest(unittest.TestCase):
    def test_slow_synthesis_keeps_producer_free_bounds_backlog_and_preserves_order(self):
        entered = threading.Event()
        release = threading.Event()
        drained = threading.Event()
        results = []

        def slow(job):
            if job == "first":
                entered.set()
                if not release.wait(5):
                    raise TimeoutError("test did not release the synthesizer")
            yield job

        def send(result):
            results.append(result)
            if len(results) == 3:
                drained.set()

        worker = VoiceQueue(slow, send, lambda exc: self.fail(str(exc)), limit=2)
        try:
            self.assertTrue(worker.submit("first"))
            self.assertTrue(entered.wait(2))
            self.assertTrue(worker.submit("second"))
            self.assertTrue(worker.submit("third"))
            self.assertFalse(worker.submit("discard"))
            self.assertEqual(results, [])
        finally:
            release.set()
        self.assertTrue(drained.wait(2))
        self.assertEqual(results, ["first", "second", "third"])


    def test_first_wav_emits_before_next_native_piper_sentence_and_rest_preserves_samples(self):
        reached = []
        def chunks():
            for code in (1, 2, 3):
                reached.append(code)
                yield SimpleNamespace(sample_rate=22050, sample_width=2, sample_channels=1,
                                      audio_int16_bytes=bytes([code, 0])*10)

        packets = piper_wavs(chunks())
        first = next(packets)
        self.assertEqual(reached, [1])
        second = next(packets)
        self.assertEqual(reached, [1, 2, 3])
        for raw, expected in ((first, bytes([1, 0])*10), (second, bytes([2, 0])*10+bytes([3, 0])*10)):
            with wave.open(io.BytesIO(raw)) as clip:
                self.assertEqual(clip.getframerate(), 22050)
                self.assertEqual(clip.readframes(100), expected)
        self.assertEqual(list(packets), [])


if __name__ == "__main__":
    unittest.main()
