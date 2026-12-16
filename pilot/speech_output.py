"""Bounded, ordered background delivery for the native worker's speech events."""
import io
import wave
from itertools import chain
from queue import SimpleQueue
from wav_packet import MAX_WAV_BYTES, PcmWavLimitError
from threading import BoundedSemaphore, Thread


def piper_wavs(chunks):
    """Yield Piper's first native sentence, then the remaining PCM without re-synthesis."""
    chunks = (chunk for chunk in chunks if chunk.audio_int16_bytes)
    first = next(chunks, None)
    if first is None:
        raise PcmWavLimitError("empty", 0)
    fmt = first.sample_channels, first.sample_width, first.sample_rate

    def encode(blocks):
        output = io.BytesIO()
        size = 44
        with wave.open(output, "wb") as wav:
            wav.setnchannels(fmt[0])
            wav.setsampwidth(fmt[1])
            wav.setframerate(fmt[2])
            for block in blocks:
                if (block.sample_channels, block.sample_width, block.sample_rate) != fmt:
                    raise PcmWavLimitError("format-change", size)
                samples = block.audio_int16_bytes
                size += len(samples)
                if size > MAX_WAV_BYTES:
                    raise PcmWavLimitError("byte-budget", size)
                wav.writeframesraw(samples)
        return output.getvalue()

    yield encode((first,))
    tail = next(chunks, None)
    if tail is not None:
        yield encode(chain((tail,), chunks))


class VoiceQueue:
    def __init__(self, synthesize, send, on_error, *, limit=2):
        self.synthesize, self.send, self.on_error = synthesize, send, on_error
        self.jobs = SimpleQueue()
        self.slots = BoundedSemaphore(limit)
        self.thread = Thread(target=self._run, name="piper-voice", daemon=True)
        self.thread.start()

    def submit(self, job):
        if not self.slots.acquire(blocking=False):
            return False
        self.jobs.put(job)
        return True

    def _run(self):
        while (job := self.jobs.get()) is not None:
            self.slots.release()
            try:
                for event in self.synthesize(job):
                    self.send(event)
            except Exception as exc:
                self.on_error(exc)

    def close(self):
        # Closing is performed only after the last input. The owner still has
        # a bounded process shutdown if the audio backend cannot be stopped.
        self.jobs.put(None)
        self.thread.join(timeout=.75)


class EventWriter:
    def __init__(self, send):
        self.send = send
        self.pending = SimpleQueue()
        # Audio frames may be dropped independently of replies and captions.
        self.audio_slots = BoundedSemaphore(4)
        self.control_slots = BoundedSemaphore(12)
        self.thread = Thread(target=self._run, name="speech-output", daemon=True)
        self.thread.start()

    def submit(self, event, *, audio=False):
        slots = self.audio_slots if audio else self.control_slots
        if not slots.acquire(blocking=False):
            if audio:
                return False
            raise BrokenPipeError("speech control output stalled")
        self.pending.put((event, slots))
        return True

    def _run(self):
        while (entry := self.pending.get()) is not None:
            event, slots = entry
            try:
                self.send(event)
            except OSError:
                return
            finally:
                slots.release()

    def close(self):
        self.pending.put(None)
        self.thread.join(timeout=.25)
